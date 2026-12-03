"""Internal API for protected workflow inspection and human checkpoint resume."""

import asyncio
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from typing import cast
from uuid import UUID, uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.types import Command, StateSnapshot
from langsmith import tracing_context
from pydantic import ValidationError

from .agents import ToolClient
from .contracts import (
    Draft,
    ExecutionBudget,
    ReviewChallenge,
    ReviewReceipt,
    ReviewSubmission,
    RoutePlan,
    RunOutcome,
    RunSummary,
    TraceEvent,
    WorkflowRequest,
    WorkflowResults,
)
from .graph import GraphContext, WorkflowState, build_graph
from .routing import RouteSelector, plan


@dataclass(frozen=True)
class TrustedPrincipal:
    """The embedding service supplies authenticated identity and scoped human role."""

    actor: str
    scope_ref: str
    human: bool = False


class WorkflowError(ValueError):
    """A fixed safe code for the trusted embedding service."""


def _config(run_id: UUID) -> RunnableConfig:
    return {"configurable": {"thread_id": str(run_id)}, "recursion_limit": 10}


class WorkflowService:
    """One process and operator-selected MCP profile, with a bounded in-memory checkpoint store."""

    def __init__(
        self,
        connect: Callable[[], AbstractAsyncContextManager[ToolClient]],
        *,
        scope_ref: str,
        reviewers: frozenset[str],
        budget: ExecutionBudget | None = None,
        selector: RouteSelector | None = None,
    ) -> None:
        self._connect = connect
        self._scope_ref = scope_ref
        self._reviewers = reviewers
        self._budget = budget or ExecutionBudget()
        self._selector = selector
        self._graph = build_graph()
        self._owners: dict[UUID, str] = {}
        self._failures: dict[UUID, TraceEvent] = {}
        self._operation = asyncio.Lock()

    def _allowed(self, run_id: UUID, principal: TrustedPrincipal) -> None:
        owner = self._owners.get(run_id)
        if (
            not principal.actor
            or principal.scope_ref != self._scope_ref
            or owner is None
            or (owner != principal.actor and not self._reviewer(principal))
        ):
            raise WorkflowError("run_unavailable")

    def _reviewer(self, principal: TrustedPrincipal) -> bool:
        return principal.human and principal.actor in self._reviewers

    async def _snapshot(self, run_id: UUID) -> StateSnapshot:
        with tracing_context(enabled=False):
            return await self._graph.aget_state(_config(run_id))

    def _record_failure(
        self, run_id: UUID, started_at: datetime, started: float, code: str
    ) -> None:
        self._failures[run_id] = TraceEvent(
            run_id=run_id,
            agent="supervisor",
            step=0,
            action="run_failed",
            started_at=started_at,
            completed_at=datetime.now(UTC),
            duration_ms=(perf_counter() - started) * 1000,
            status="failed",
            code=code,
        )

    async def start(
        self, request: WorkflowRequest, principal: TrustedPrincipal, *, run_id: UUID | None = None
    ) -> RunSummary:
        if principal.scope_ref != self._scope_ref or not principal.actor:
            raise WorkflowError("run_unavailable")
        request = WorkflowRequest.model_validate_json(request.model_dump_json())
        if self._operation.locked():
            raise WorkflowError("workflow_busy")
        async with self._operation:
            if len(self._owners) >= 16:
                raise WorkflowError("retention_limit")
            run_id = run_id or uuid4()
            if run_id in self._owners:
                raise WorkflowError("run_already_exists")
            self._owners[run_id] = principal.actor
            started_at, started = datetime.now(UTC), perf_counter()
            try:
                with tracing_context(enabled=False):
                    async with asyncio.timeout(self._budget.seconds):
                        routing = await plan(request, self._selector)
                        state: WorkflowState = {
                            "run_id": str(run_id),
                            "scope_ref": self._scope_ref,
                            "request": request.model_dump_json(),
                            "budget": self._budget.model_dump_json(),
                            "routing": routing.model_dump_json(),
                            "cursor": 0,
                            "routing_steps": 0,
                            "tool_calls": 0,
                            "stage": "running",
                            "results": WorkflowResults().model_dump_json(),
                            "trace": (),
                            "limitations": (routing.issue,) if routing.issue else (),
                        }
                        if routing.specialists:
                            async with self._connect() as client:
                                await self._graph.ainvoke(
                                    state, _config(run_id), context=GraphContext(client)
                                )
                        else:
                            await self._graph.ainvoke(
                                state, _config(run_id), context=GraphContext()
                            )
            except TimeoutError:
                self._record_failure(run_id, started_at, started, "workflow_deadline_exceeded")
            except asyncio.CancelledError:
                self._record_failure(run_id, started_at, started, "workflow_cancelled")
                raise
            except Exception:
                self._record_failure(run_id, started_at, started, "workflow_execution_failed")
            return await self.get_status(run_id, principal)

    def _summary(self, run_id: UUID, snapshot: StateSnapshot) -> RunSummary:
        state = cast(WorkflowState, snapshot.values)
        failure = self._failures.get(run_id)
        issue = failure.code if failure is not None else state.get("issue")
        stage = "failed" if failure is not None else state.get("stage", "running")
        challenge = None
        if stage == "review_required" and snapshot.interrupts and snapshot.config:
            draft = Draft.model_validate_json(state["draft"])
            challenge = ReviewChallenge(
                run_id=run_id,
                draft_digest=draft.digest,
                checkpoint_id=snapshot.config["configurable"]["checkpoint_id"],
                interrupt_id=snapshot.interrupts[0].id,
            )
        return RunSummary(
            run_id=run_id,
            stage=stage,
            issue=issue,
            routing=RoutePlan.model_validate_json(state["routing"]) if "routing" in state else None,
            tool_calls=state.get("tool_calls", 0),
            routing_steps=state.get("routing_steps", 0),
            limitations=tuple(state.get("limitations", ())),
            challenge=challenge,
            review=ReviewReceipt.model_validate_json(state["receipt"])
            if "receipt" in state
            else None,
        )

    async def get_status(self, run_id: UUID, principal: TrustedPrincipal) -> RunSummary:
        self._allowed(run_id, principal)
        return self._summary(run_id, await self._snapshot(run_id))

    async def get_trace(self, run_id: UUID, principal: TrustedPrincipal) -> tuple[TraceEvent, ...]:
        self._allowed(run_id, principal)
        state = cast(WorkflowState, (await self._snapshot(run_id)).values)
        events = tuple(TraceEvent.model_validate_json(entry) for entry in state.get("trace", ()))
        return (*events, self._failures[run_id]) if run_id in self._failures else events

    async def get_draft(self, run_id: UUID, principal: TrustedPrincipal) -> Draft | None:
        self._allowed(run_id, principal)
        state = cast(WorkflowState, (await self._snapshot(run_id)).values)
        return Draft.model_validate_json(state["draft"]) if "draft" in state else None

    async def get_outcome(self, run_id: UUID, principal: TrustedPrincipal) -> RunOutcome:
        self._allowed(run_id, principal)
        snapshot = await self._snapshot(run_id)
        state = cast(WorkflowState, snapshot.values)
        return RunOutcome(
            summary=self._summary(run_id, snapshot),
            results=WorkflowResults.model_validate_json(state.get("results", "{}")),
        )

    async def submit_review(
        self, submission: ReviewSubmission, principal: TrustedPrincipal
    ) -> RunSummary:
        """Validate the current challenge and resume exactly once with an authorized decision."""
        run_id = submission.run_id
        self._allowed(run_id, principal)
        if not self._reviewer(principal):
            raise WorkflowError("review_not_authorized")
        if self._operation.locked():
            raise WorkflowError("workflow_busy")
        try:
            submission = ReviewSubmission.model_validate_json(submission.model_dump_json())
        except ValidationError:
            raise WorkflowError("review_stale_or_invalid") from None
        async with self._operation:
            snapshot = await self._snapshot(run_id)
            challenge = self._summary(run_id, snapshot).challenge
            if challenge is None or (
                submission.model_dump(exclude={"decision", "reason"}) != challenge.model_dump()
            ):
                raise WorkflowError("review_stale_or_invalid")
            receipt = ReviewReceipt(
                **submission.model_dump(), reviewer=principal.actor, decided_at=datetime.now(UTC)
            )
            with tracing_context(enabled=False):
                await self._graph.ainvoke(
                    Command(resume={challenge.interrupt_id: receipt.model_dump_json()}),
                    _config(run_id),
                    context=GraphContext(),
                )
            return await self.get_status(run_id, principal)
