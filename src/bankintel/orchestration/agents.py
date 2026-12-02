"""Sequential specialties invoking only their approved MCP tools."""

import asyncio
import json
from datetime import UTC, datetime
from time import perf_counter
from typing import Any, Protocol, TypeVar
from uuid import UUID

from mcp import types
from pydantic import ValidationError

from bankintel.banking.compliance import ComparisonRequest, PolicyComparison
from bankintel.banking.financial_risk import FinancialRiskAssessment
from bankintel.banking.ratio_contracts import CalculationResult
from bankintel.banking.reporting import AnalyticalReport
from bankintel.documents.identity import Contract
from bankintel.generation.contracts import GroundedAnswer
from bankintel.mcp_tools.contracts import (
    ComplianceReportInput,
    DocumentPage,
    FinancialReportInput,
    PageInput,
    ReportInput,
    SearchInput,
    ToolOutput,
)
from bankintel.mcp_tools.server import MAX_RESULT_BYTES
from bankintel.retrieval.search_contracts import RankedResults

from .contracts import Specialist, TraceEvent, WorkflowRequest, WorkflowResults

_T = TypeVar("_T")
_TOOL_ALLOWLIST: dict[Specialist, frozenset[str]] = {
    "research": frozenset({"search_evidence", "get_document_page", "answer_banking_question"}),
    "financial": frozenset(
        {
            "calculate_financial_ratios",
            "assess_financial_risk",
            "create_analytical_report",
        }
    ),
    "compliance": frozenset(
        {
            "compare_policy_requirements",
            "assess_compliance_gaps",
            "create_analytical_report",
        }
    ),
}
_SAFE_ERRORS = frozenset(
    {
        "evidence_unavailable",
        "invalid_arguments",
        "output_limit",
        "deadline_exceeded",
        "model_unavailable",
        "service_unavailable",
    }
)


class ToolClient(Protocol):
    async def call_tool(self, name: str, *, arguments: dict[str, Any]) -> types.CallToolResult: ...


class StepFailure(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class SpecialistRun:
    def __init__(
        self,
        client: ToolClient,
        run_id: UUID,
        agent: Specialist,
        step: int,
        remaining: int,
    ) -> None:
        self._client = client
        self._run_id = run_id
        self._agent = agent
        self._step = step
        self._remaining = remaining
        self.traces: list[TraceEvent] = []
        self.limitations: list[str] = []

    async def _call(
        self, tool: str, arguments: Contract, response: type[ToolOutput[_T]]
    ) -> ToolOutput[_T]:
        if tool not in _TOOL_ALLOWLIST[self._agent]:
            raise StepFailure("tool_not_allowed")
        if len(self.traces) >= self._remaining:
            raise StepFailure("tool_budget_exhausted")
        started_at, start = datetime.now(UTC), perf_counter()
        error: str | None = "tool_cancelled"
        execution: UUID | None = None
        review = False
        try:
            payload = type(arguments).model_validate_json(arguments.model_dump_json())
            async with asyncio.timeout(60 if tool == "answer_banking_question" else 12):
                reply = await self._client.call_tool(
                    tool, arguments=payload.model_dump(mode="json")
                )
            structured = reply.structured_content
            if not isinstance(structured, dict):
                raise StepFailure("invalid_tool_response")
            if reply.is_error:
                execution = (
                    UUID(str(structured["execution_id"])) if "execution_id" in structured else None
                )
                code = structured.get("code")
                raise StepFailure(
                    code
                    if isinstance(code, str) and code in _SAFE_ERRORS
                    else "tool_execution_failed"
                )
            raw = json.dumps(structured, allow_nan=False, ensure_ascii=True, separators=(",", ":"))
            if len(raw) > MAX_RESULT_BYTES:
                raise StepFailure("output_limit")
            result = response.model_validate_json(raw)
            execution, review = result.execution_id, result.review_required
            error = None
            return result
        except StepFailure as failure:
            error = failure.code
            raise
        except (ValidationError, ValueError, TypeError, RecursionError):
            error = "invalid_tool_response"
            raise StepFailure(error) from None
        except TimeoutError:
            error = "deadline_exceeded"
            raise StepFailure(error) from None
        except Exception:
            error = "tool_execution_failed"
            raise StepFailure(error) from None
        finally:
            self.traces.append(
                TraceEvent(
                    run_id=self._run_id,
                    agent=self._agent,
                    step=self._step,
                    action="invoke_tool",
                    tool=tool,
                    started_at=started_at,
                    completed_at=datetime.now(UTC),
                    duration_ms=(perf_counter() - start) * 1000,
                    status="failed" if error else "succeeded",
                    code=error,
                    execution_id=execution,
                    review_required=review,
                )
            )

    async def research(self, request: WorkflowRequest, results: WorkflowResults) -> WorkflowResults:
        assert request.research is not None
        search = await self._call(
            "search_evidence",
            SearchInput(query=request.research.question),
            ToolOutput[RankedResults],
        )
        if not search.result.results:
            raise StepFailure("evidence_unavailable")
        hit = search.result.results[0].evidence
        source = hit.text[0].source if hit.text else hit.table.source if hit.table else None
        if source is None:
            raise StepFailure("invalid_tool_response")
        page = await self._call(
            "get_document_page",
            PageInput(
                version_id=hit.scope.version.version_id,
                run_id=hit.scope.extraction_run_id,
                page_number=source.page.page_number,
            ),
            ToolOutput[DocumentPage],
        )
        if page.result.scope != hit.scope or page.result.page_number != source.page.page_number:
            raise StepFailure("evidence_mismatch")
        try:
            answer = await self._call(
                "answer_banking_question", request.research, ToolOutput[GroundedAnswer]
            )
        except StepFailure as failure:
            if failure.code != "model_unavailable":
                raise
            self.limitations.append("model_unavailable")
            answer = None
        if answer is not None and answer.result.reason is not None:
            self.limitations.append("grounded_abstention")
        return results.model_copy(update={"search": search, "page": page, "answer": answer})

    async def financial(
        self, request: WorkflowRequest, results: WorkflowResults
    ) -> WorkflowResults:
        selected = request.financial
        assert selected is not None
        ratios = await self._call(
            "calculate_financial_ratios", selected, ToolOutput[tuple[CalculationResult, ...]]
        )
        risk = await self._call(
            "assess_financial_risk", selected, ToolOutput[FinancialRiskAssessment]
        )
        report = await self._call(
            "create_analytical_report",
            ReportInput(analysis=FinancialReportInput(kind="financial", **selected.model_dump())),
            ToolOutput[AnalyticalReport],
        )
        if (
            len(ratios.result) != 8
            or ratios.result != risk.result.calculations[:8]
            or report.result.calculations != risk.result.calculations
            or report.result.findings != (risk.result,)
            or not report.review_required
        ):
            raise StepFailure("calculation_mismatch")
        return results.model_copy(
            update={"ratios": ratios, "risk": risk, "financial_report": report}
        )

    async def compliance(
        self, request: WorkflowRequest, results: WorkflowResults
    ) -> WorkflowResults:
        selected = request.compliance
        assert selected is not None
        args = selected.model_dump(exclude={"policy_id"})
        comparison = await self._call(
            "compare_policy_requirements", selected, ToolOutput[PolicyComparison]
        )
        gaps = await self._call(
            "assess_compliance_gaps",
            ComparisonRequest.model_validate(args),
            ToolOutput[PolicyComparison],
        )
        report = await self._call(
            "create_analytical_report",
            ReportInput(analysis=ComplianceReportInput(kind="compliance", **args)),
            ToolOutput[AnalyticalReport],
        )
        if report.result.findings != (gaps.result,) or not report.review_required:
            raise StepFailure("compliance_mismatch")
        return results.model_copy(
            update={
                "comparison": comparison,
                "gaps": gaps,
                "compliance_report": report,
            }
        )
