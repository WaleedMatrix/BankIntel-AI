"""Official SDK stdio server with bounded, metadata-only dispatch."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from time import monotonic
from typing import Any, TypeVar
from uuid import UUID, uuid4

from mcp import types
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel.server import Server
from pydantic import ValidationError

from bankintel.banking.compliance import ComparisonRequest, PolicyComparison
from bankintel.banking.evidence import AnalysisEvidenceUnavailable
from bankintel.banking.financial_risk import FinancialAnalysisRequest, FinancialRiskAssessment
from bankintel.banking.ratio_contracts import CalculationResult
from bankintel.banking.reporting import AnalyticalReport
from bankintel.documents.artifact_store import ArtifactError
from bankintel.documents.identity import Contract
from bankintel.generation.contracts import GenerationError, GroundedAnswer
from bankintel.retrieval.evidence import EvidenceRejected
from bankintel.retrieval.search_contracts import RankedResults, RetrievalError

from .contracts import (
    ComparisonInput,
    DocumentPage,
    PageInput,
    QuestionInput,
    ReportInput,
    SearchInput,
    ToolOutput,
)
from .services import BankingTools, GenerationUnavailable

MAX_ARGUMENT_BYTES = 12_288
MAX_RESULT_BYTES = 98_304
_Input = TypeVar("_Input", bound=Contract)
_Result = TypeVar("_Result")
TraceSink = Callable[[str], None]


@dataclass(frozen=True)
class BoundTool:
    descriptor: types.Tool
    execute: Callable[[str, UUID], Awaitable[tuple[dict[str, Any], bool]]]
    timeout_seconds: int


class RejectedCall(ValueError):
    """A dispatch failure whose fixed code is safe to emit."""


def bind(
    name: str,
    description: str,
    input_type: type[_Input],
    output_type: type[ToolOutput[_Result]],
    operation: Callable[[_Input, UUID], Awaitable[tuple[_Result, bool]]],
    timeout_seconds: int = 10,
) -> BoundTool:
    async def execute(raw: str, execution: UUID) -> tuple[dict[str, Any], bool]:
        try:
            request = input_type.model_validate_json(raw)
        except ValidationError:
            raise RejectedCall("invalid_arguments") from None
        result, review = await operation(request, execution)
        output = output_type(execution_id=execution, result=result, review_required=review)
        return output.model_dump(mode="json"), review

    return BoundTool(
        descriptor=types.Tool(
            name=name,
            description=description,
            input_schema=input_type.model_json_schema(),
            output_schema=output_type.model_json_schema(),
            annotations=types.ToolAnnotations(
                read_only_hint=True,
                destructive_hint=False,
                idempotent_hint=True,
                open_world_hint=False,
            ),
        ),
        execute=execute,
        timeout_seconds=timeout_seconds,
    )


def bindings(services: BankingTools) -> tuple[BoundTool, ...]:
    return (
        bind(
            "search_evidence",
            "Rank authorized synthetic evidence and return verified source spans.",
            SearchInput,
            ToolOutput[RankedResults],
            services.search,
        ),
        bind(
            "get_document_page",
            "Read an exact selected version, extraction run and physical page.",
            PageInput,
            ToolOutput[DocumentPage],
            services.page,
        ),
        bind(
            "answer_banking_question",
            "Answer with verified citations using the operator-selected local model.",
            QuestionInput,
            ToolOutput[GroundedAnswer],
            services.answer,
            55,
        ),
        bind(
            "compare_policy_requirements",
            "Compare one approved written policy with a selected synthetic obligation.",
            ComparisonInput,
            ToolOutput[PolicyComparison],
            services.compare,
        ),
        bind(
            "assess_compliance_gaps",
            "Assess an authorized written policy inventory for reviewable synthetic gaps.",
            ComparisonRequest,
            ToolOutput[PolicyComparison],
            services.gaps,
        ),
        bind(
            "calculate_financial_ratios",
            "Calculate eight supported ratios for an authorized synthetic statement selection.",
            FinancialAnalysisRequest,
            ToolOutput[tuple[CalculationResult, ...]],
            services.ratios,
        ),
        bind(
            "assess_financial_risk",
            "Evaluate synthetic risk rules and optionally compare compatible reporting periods.",
            FinancialAnalysisRequest,
            ToolOutput[FinancialRiskAssessment],
            services.risk,
        ),
        bind(
            "create_analytical_report",
            "Produce an immutable compliance or financial report draft that requires human review.",
            ReportInput,
            ToolOutput[AnalyticalReport],
            services.report,
        ),
    )


def _encode(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def _arguments(value: dict[str, Any] | None) -> str:
    try:
        payload = _encode(value if value is not None else {})
    except (TypeError, ValueError, RecursionError):
        raise RejectedCall("invalid_arguments") from None
    if len(payload) > MAX_ARGUMENT_BYTES:
        raise RejectedCall("invalid_arguments")
    return payload


def create_server(services: BankingTools, emit_trace: TraceSink) -> Server[None]:
    tools = {item.descriptor.name: item for item in bindings(services)}
    slot = asyncio.Lock()

    async def list_tools(
        _: ServerRequestContext[None], __: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[item.descriptor for item in tools.values()])

    async def call_tool(
        _: ServerRequestContext[None], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        tool = tools.get(params.name)
        execution = uuid4()
        started_at, started = datetime.now(UTC), monotonic()
        status, error, review = "failed", None, False
        try:
            if tool is None:
                raise RejectedCall("unknown_tool")
            arguments = _arguments(params.arguments)
            async with asyncio.timeout(tool.timeout_seconds), slot:
                structured, review = await tool.execute(arguments, execution)
                payload = _encode(structured)
                if len(payload) > MAX_RESULT_BYTES:
                    raise RejectedCall("output_limit")
            status = "succeeded"
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=payload)],
                structured_content=structured,
            )
        except RejectedCall as rejected:
            error = str(rejected)
        except (AnalysisEvidenceUnavailable, EvidenceRejected, ArtifactError):
            error = "evidence_unavailable"
        except GenerationUnavailable:
            error = "model_unavailable"
        except TimeoutError:
            error = "deadline_exceeded"
        except asyncio.CancelledError:
            status, error = "cancelled", "cancelled"
            raise
        except (RetrievalError, GenerationError):
            error = "service_unavailable"
        except Exception:
            error = "execution_failed"
        finally:
            emit_trace(
                _encode(
                    {
                        "execution_id": str(execution),
                        "tool": tool.descriptor.name if tool is not None else "unknown_tool",
                        "started_at": started_at.isoformat(),
                        "completed_at": datetime.now(UTC).isoformat(),
                        "duration_ms": round((monotonic() - started) * 1000, 3),
                        "status": status,
                        "failure_code": error,
                        "review_required": review,
                    }
                )
            )
        assert error is not None
        return types.CallToolResult(
            is_error=True,
            content=[types.TextContent(type="text", text=error)],
            structured_content={"execution_id": str(execution), "code": error},
        )

    server: Server[None] = Server(
        "bankintel-ai",
        version=version("bankintel-ai"),
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )
    server.middleware.clear()
    return server
