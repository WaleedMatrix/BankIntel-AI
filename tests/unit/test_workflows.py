"""Actual MCP calls and local checkpoint review controls."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from mcp import types

from bankintel.banking.compliance import obligation_key
from bankintel.banking.financial_risk import FinancialAnalysisRequest
from bankintel.mcp_tools.contracts import ComparisonInput, DocumentPage, QuestionInput, ToolOutput
from bankintel.orchestration.agents import ToolClient
from bankintel.orchestration.contracts import ExecutionBudget, ReviewSubmission, WorkflowRequest
from bankintel.orchestration.mcp import local_mcp
from bankintel.orchestration.routing import plan
from bankintel.orchestration.service import TrustedPrincipal, WorkflowError, WorkflowService
from bankintel.retrieval.search_contracts import RankedResults, RetrievalDiagnostics
from tests.unit.test_mcp_tools import profile, session
from tests.unit.test_rerank import candidate

pytestmark = pytest.mark.anyio
OWNER = TrustedPrincipal("analyst", "fixture-scope", human=True)
REVIEWER = TrustedPrincipal("reviewer", "fixture-scope", human=True)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def request_template() -> WorkflowRequest:
    selected = profile()
    return WorkflowRequest(
        objective="Evaluate governed synthetic records.",
        research=QuestionInput(question="What is the Cedar reserve floor?"),
        financial=FinancialAnalysisRequest(selection_id=selected.financial[0].key),
        compliance=ComparisonInput.model_validate_strings(
            {
                "obligation_id": obligation_key(selected.obligations[0]),
                "policy_id": selected.policies[0].requirement.version.version_id,
                "as_of": "2026-06-01",
                "category": "small_business",
            }
        ),
    )


async def test_banking_checkpoints(tmp_path: Path) -> None:
    @asynccontextmanager
    async def connect() -> AsyncIterator[ToolClient]:
        async with session(tmp_path, profile()) as client:
            yield client

    service = WorkflowService(connect, scope_ref=OWNER.scope_ref, reviewers=frozenset({"reviewer"}))
    template = request_template()
    for excluded, decision, status in (
        ("compliance", "approve", "approved"),
        ("financial", "reject", "rejected"),
    ):
        pending = await service.start(
            template.model_copy(update={"research": None, excluded: None}), OWNER
        )
        assert pending.stage == "review_required" and pending.tool_calls == 3
        assert pending.challenge is not None
        review = ReviewSubmission(**pending.challenge.model_dump(), decision=decision)
        draft = await service.get_draft(pending.run_id, REVIEWER)
        assert draft is not None and draft.digest == review.draft_digest
        assert draft.results == (await service.get_outcome(pending.run_id, OWNER)).results
        with pytest.raises(WorkflowError, match="run_unavailable"):
            await service.get_draft(pending.run_id, TrustedPrincipal("reviewer", "foreign", True))
        with pytest.raises(WorkflowError, match="review_not_authorized"):
            await service.submit_review(review, OWNER)
        with pytest.raises(WorkflowError, match="review_not_authorized"):
            await service.submit_review(review, TrustedPrincipal("analyst", OWNER.scope_ref))
        for change in ({"draft_digest": "f" * 64}, {"checkpoint_id": "stale"}):
            with pytest.raises(WorkflowError, match="review_stale_or_invalid"):
                await service.submit_review(review.model_copy(update=change), REVIEWER)
        final = await service.submit_review(review, REVIEWER)
        assert final.stage == status and final.tool_calls == 3
        assert final.review is not None and final.review.reviewer == "reviewer"
        assert final.challenge is None
        with pytest.raises(WorkflowError, match="review_stale_or_invalid"):
            await service.submit_review(review, REVIEWER)
        trace = await service.get_trace(final.run_id, OWNER)
        assert sum(event.tool is not None for event in trace) == 3
        assert trace[-1].action == "record_review"


@pytest.mark.parametrize("extra", ["", ',"arguments":{"scope":"self-grant"}'])
async def test_model_routing_validation(extra: str) -> None:
    async def select(_: str) -> str:
        return '{"priority":"financial"' + extra + "}"

    request = request_template().model_copy(update={"objective": "Start with compliance."})
    result = await plan(request, select)
    assert result.baseline == ("compliance", "research", "financial")
    if extra:
        assert result.method == "fallback" and result.specialists == result.baseline
    else:
        assert result.method == "model" and result.specialists[0] == "financial"


async def test_unsupported_and_genuine_tool_failures(tmp_path: Path) -> None:
    @asynccontextmanager
    async def connect() -> AsyncIterator[ToolClient]:
        async with session(tmp_path, profile()) as client:
            yield client

    request = request_template().model_copy(update={"research": None, "compliance": None})
    denied = request.model_copy(
        update={"financial": FinancialAnalysisRequest(selection_id="f" * 64)}
    )
    for budget, selected, fault, calls in (
        (ExecutionBudget(), WorkflowRequest(objective="Approve a loan"), "unsupported_request", 0),
        (ExecutionBudget(tool_calls=1), request, "tool_budget_exhausted", 1),
        (ExecutionBudget(routing_steps=1), request, "routing_budget_exhausted", 0),
        (ExecutionBudget(), denied, "evidence_unavailable", 1),
    ):
        service = WorkflowService(
            connect, scope_ref=OWNER.scope_ref, reviewers=frozenset(), budget=budget
        )
        outcome = await service.start(selected, OWNER)
        assert outcome.stage == "failed" and outcome.issue == fault and outcome.tool_calls == calls
        assert await service.get_draft(outcome.run_id, OWNER) is None


class InvalidReply:
    async def call_tool(self, name: str, *, arguments: dict[str, Any]) -> types.CallToolResult:
        return types.CallToolResult(
            content=[], is_error=True, structured_content={"code": "private sentinel"}
        )


async def test_workflow_deadline_and_safe_error() -> None:
    @asynccontextmanager
    async def connect() -> AsyncIterator[ToolClient]:
        yield InvalidReply()

    @asynccontextmanager
    async def slow() -> AsyncIterator[ToolClient]:
        await asyncio.sleep(1)
        yield InvalidReply()

    service = WorkflowService(connect, scope_ref=OWNER.scope_ref, reviewers=frozenset())
    failed = await service.start(request_template(), OWNER)
    assert failed.stage == "failed" and failed.issue == "tool_execution_failed"
    trace = await service.get_trace(failed.run_id, OWNER)
    assert "private sentinel" not in "".join(entry.model_dump_json() for entry in trace)
    timed = await WorkflowService(
        slow, scope_ref=OWNER.scope_ref, reviewers=frozenset(), budget=ExecutionBudget(seconds=0.05)
    ).start(request_template(), OWNER)
    assert timed.stage == "failed" and timed.issue == "workflow_deadline_exceeded"


@pytest.mark.parametrize("wrong_page", [False, True])
async def test_research_page_provenance_and_unavailable_model(wrong_page: bool) -> None:
    hit = candidate("The Cedar reserve floor is 2.50%.")
    scope = hit.evidence.scope
    physical_page = hit.evidence.text[0].source.page.page_number

    class ResearchClient:
        async def call_tool(self, name: str, *, arguments: dict[str, Any]) -> types.CallToolResult:
            if name == "search_evidence":
                ranked = RankedResults(
                    configuration=hit.configuration,
                    results=(hit,),
                    diagnostics=RetrievalDiagnostics(
                        selected_targets=1,
                        eligible_generations=1,
                        eligible_parents=1,
                        excluded_targets=0,
                    ),
                )
                output = ToolOutput[RankedResults](
                    execution_id=uuid4(), review_required=False, result=ranked
                )
                return types.CallToolResult(
                    content=[], structured_content=output.model_dump(mode="json")
                )
            if name == "get_document_page":
                assert arguments["version_id"] == scope.version.version_id
                assert arguments["run_id"] == str(scope.extraction_run_id)
                assert arguments["page_number"] == physical_page
                page = DocumentPage(
                    scope=scope,
                    page_number=physical_page + int(wrong_page),
                    printed_label=None,
                    content=None,
                    quality_flags=(),
                    omitted_untrusted_tables=0,
                    blocks=(),
                )
                result = ToolOutput[DocumentPage](
                    execution_id=uuid4(),
                    review_required=False,
                    result=page,
                )
                return types.CallToolResult(
                    content=[], structured_content=result.model_dump(mode="json")
                )
            assert name == "answer_banking_question"
            return types.CallToolResult(
                content=[],
                is_error=True,
                structured_content={"code": "model_unavailable"},
            )

    @asynccontextmanager
    async def connect() -> AsyncIterator[ToolClient]:
        yield ResearchClient()

    service = WorkflowService(connect, scope_ref=OWNER.scope_ref, reviewers=frozenset())
    request = request_template().model_copy(update={"financial": None, "compliance": None})
    summary = await service.start(request, OWNER)
    if wrong_page:
        assert summary.issue == "evidence_mismatch" and summary.tool_calls == 2
    else:
        assert summary.stage == "completed" and summary.tool_calls == 3
        assert summary.limitations == ("model_unavailable",)
        output = (await service.get_outcome(summary.run_id, OWNER)).results
        assert output.search is not None and output.search.result.results == (hit,)
        assert output.page is not None and output.page.result.scope == scope


async def test_fixed_stdio_launcher(tmp_path: Path) -> None:
    selected = tmp_path / "profile.json"
    selected.write_text(profile().model_dump_json(), encoding="utf-8")
    async with local_mcp(selected, tmp_path, checkout=tmp_path) as client:
        listed = await client.list_tools()
        assert len(listed.tools) == 8
