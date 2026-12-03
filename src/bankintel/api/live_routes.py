"""Versioned, same-origin live API for the local synthetic workbench."""

from collections.abc import Callable, Coroutine
from datetime import date
from typing import Annotated, Any, Self
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import Field, StringConstraints, model_validator

from bankintel.api.live_auth import COOKIE, SESSION_SECONDS, Identity, SignIn, principal
from bankintel.api.live_runs import RunKind
from bankintel.api.live_workspace import LiveWorkspace
from bankintel.banking.compliance import obligation_key
from bankintel.banking.financial_risk import FinancialAnalysisRequest
from bankintel.banking.parties import CustomerType
from bankintel.documents.identity import Contract, Key, Sha256
from bankintel.mcp_tools.contracts import ComparisonInput, DocumentPage, PageInput, QuestionInput
from bankintel.orchestration.contracts import ReviewSubmission, WorkflowRequest
from bankintel.orchestration.service import WorkflowError


class SafeRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def safe(request: Request) -> Response:
            try:
                response = await handle(request)
            except RequestValidationError:
                response = JSONResponse({"detail": "invalid_request"}, status_code=422)
            except HTTPException as error:
                response = JSONResponse({"detail": error.detail}, status_code=error.status_code)
            response.headers["Cache-Control"] = "no-store"
            return response

        return safe


router = APIRouter(prefix="/api/v1/live", route_class=SafeRoute)


class StartRun(Contract):
    key: Annotated[UUID, Field(strict=False)]
    mode: RunKind
    objective: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)
    ]
    customer: Key | None = None
    scenario: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_-]{1,162}$")] | None = None


class Review(ReviewSubmission):
    run_id: Annotated[UUID, Field(strict=False)]

    @model_validator(mode="after")
    def rejection_reason(self) -> Self:
        if self.decision == "reject" and self.reason is None:
            raise ValueError("rejection_requires_reason")
        return self


def workspace(request: Request) -> LiveWorkspace:
    live: LiveWorkspace = request.app.state.live_workspace
    return live


@router.post("/session")
async def sign_in(form: SignIn, request: Request, response: Response) -> Identity:
    auth = workspace(request).auth
    auth.require_origin(request)
    token = auth.sign_in(form)
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        samesite="strict",
        path="/api/v1/live",
    )
    return Identity(username=form.username, reviewer=form.username == "reviewer")


@router.get("/session")
async def session(request: Request) -> Identity:
    return workspace(request).auth.identity(request)


@router.delete("/session", status_code=204)
async def sign_out(request: Request, response: Response) -> None:
    auth = workspace(request).auth
    auth.require_origin(request)
    auth.sign_out(request)
    response.delete_cookie(COOKIE, path="/api/v1/live", httponly=True, samesite="strict")


@router.get("/workspace")
async def inventory(request: Request) -> dict[str, Any]:
    live = workspace(request)
    result = await live.snapshot(principal(live.auth.identity(request)))
    result["modelConfigured"] = live.model_configured
    return result


@router.get("/documents/{version_id}/{run_id}/pages/{page_number}")
async def page(
    request: Request, version_id: Sha256, run_id: UUID, page_number: Annotated[int, Field(ge=1)]
) -> DocumentPage:
    live = workspace(request)
    live.auth.identity(request)
    return await live.page(PageInput(version_id=version_id, run_id=run_id, page_number=page_number))


def authorized_request(
    form: StartRun, live: LiveWorkspace
) -> tuple[WorkflowRequest, str | None, str | None]:
    profile = live.profile
    research = None
    financial = None
    compliance = None
    customer = None
    scenario = None
    if form.mode in {"grounded", "research", "integrated"}:
        research = QuestionInput(question=form.objective)
    if form.mode in {"financial", "integrated"}:
        selected = [
            item
            for item in profile.financial
            if (form.customer is None or item.customer.identity.key == form.customer)
        ]
        if len(selected) != 1:
            raise HTTPException(404, "financial_selection_unavailable")
        customer = selected[0].customer.identity.key
        financial = FinancialAnalysisRequest(
            selection_id=selected[0].key, include_deterioration=True
        )
    if form.mode in {"compliance", "integrated"}:
        matches = [
            (item, policy.requirement)
            for item in profile.obligations
            for policy in profile.policies
            if form.scenario is None
            or form.scenario
            == (f"{item.version.logical.key}--{policy.requirement.version.logical.key}")
        ]
        if len(matches) != 1:
            raise HTTPException(404, "policy_selection_unavailable")
        obligation, policy = matches[0]
        scenario = f"{obligation.version.logical.key}--{policy.version.logical.key}"
        compliance = ComparisonInput(
            obligation_id=obligation_key(obligation),
            policy_id=policy.version.version_id,
            as_of=date(2026, 6, 1),
            category=CustomerType.SMALL_BUSINESS,
        )
    return (
        WorkflowRequest(
            objective=form.objective, research=research, financial=financial, compliance=compliance
        ),
        customer,
        scenario,
    )


@router.post("/workflows", status_code=202)
async def start(form: StartRun, request: Request) -> dict[str, Any]:
    live = workspace(request)
    live.auth.require_origin(request)
    actor = principal(live.auth.identity(request))
    if form.mode == "grounded" and not live.model_configured:
        raise HTTPException(503, "model_unavailable")
    typed, customer, scenario = authorized_request(form, live)
    run = live.runs.submit(actor, form.key, typed, form.mode, customer, scenario)
    return await live.workflow(run, actor)


@router.get("/workflows/{run_id}")
async def status(run_id: UUID, request: Request) -> dict[str, Any]:
    live = workspace(request)
    actor = principal(live.auth.identity(request))
    return await live.workflow(live.runs.get(run_id, actor), actor)


@router.post("/workflows/{run_id}/review")
async def review(run_id: UUID, submission: Review, request: Request) -> dict[str, Any]:
    live = workspace(request)
    live.auth.require_origin(request)
    actor = principal(live.auth.identity(request))
    if not actor.human:
        raise HTTPException(403, "review_not_authorized")
    run = live.runs.get(run_id, actor)
    if submission.run_id != run_id or run.phase != "finished":
        raise HTTPException(409, "review_stale_or_invalid")
    try:
        await live.runs.service.submit_review(
            ReviewSubmission.model_validate(submission.model_dump()), actor
        )
    except WorkflowError as error:
        raise HTTPException(409, str(error)) from None
    return await live.workflow(run, actor)
