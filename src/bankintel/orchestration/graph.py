"""Bounded sequential LangGraph topology and protected review interrupt."""

from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from typing import Literal, TypedDict
from uuid import UUID

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import interrupt

from bankintel.banking.identity import digest
from bankintel.documents.manifest import AccessClassification

from .agents import SpecialistRun, StepFailure, ToolClient
from .contracts import (
    Draft,
    DraftContent,
    ExecutionBudget,
    ReviewReceipt,
    RoutePlan,
    Stage,
    TraceEvent,
    WorkflowRequest,
    WorkflowResults,
)


class WorkflowState(TypedDict, total=False):
    run_id: str
    scope_ref: str
    request: str
    budget: str
    routing: str
    cursor: int
    routing_steps: int
    tool_calls: int
    stage: Stage
    results: str
    trace: tuple[str, ...]
    limitations: tuple[str, ...]
    issue: str
    draft: str
    receipt: str


@dataclass(frozen=True)
class GraphContext:
    client: ToolClient | None = None


def _trace(
    state: WorkflowState,
    action: Literal["plan_workflow", "request_review", "record_review"],
    status: Literal["succeeded", "failed", "paused", "approved", "rejected"],
    *,
    issue: str | None = None,
) -> tuple[str, ...]:
    instant = datetime.now(UTC)
    event = TraceEvent(
        run_id=UUID(state["run_id"]),
        agent="human" if action == "record_review" else "supervisor",
        action=action,
        step=state["routing_steps"],
        started_at=instant,
        completed_at=instant,
        duration_ms=0.0,
        status=status,
        code=issue,
        review_required=action == "request_review",
    )
    return (*state["trace"], event.model_dump_json())


def supervise(state: WorkflowState) -> WorkflowState:
    routing = RoutePlan.model_validate_json(state["routing"])
    issue = None if routing.specialists else "unsupported_request"
    trace = _trace(
        state,
        "plan_workflow",
        "failed" if issue else "succeeded",
        issue=issue or routing.issue,
    )
    if issue is not None:
        return {"stage": "failed", "issue": issue, "trace": trace}
    return {"routing_steps": 1, "trace": trace}


def dispatch(state: WorkflowState) -> str:
    if state["stage"] == "failed":
        return END
    specialists = RoutePlan.model_validate_json(state["routing"]).specialists
    return specialists[state["cursor"]] if state["cursor"] < len(specialists) else "prepare"


async def specialist(state: WorkflowState, runtime: Runtime[GraphContext]) -> WorkflowState:
    budget = ExecutionBudget.model_validate_json(state["budget"])
    if state["routing_steps"] >= budget.routing_steps:
        return {"stage": "failed", "issue": "routing_budget_exhausted"}
    request = WorkflowRequest.model_validate_json(state["request"])
    routing = RoutePlan.model_validate_json(state["routing"])
    results = WorkflowResults.model_validate_json(state["results"])
    cursor = state["cursor"]
    agent = routing.specialists[cursor]
    client = runtime.context.client
    if client is None:
        return {"stage": "failed", "issue": "mcp_unavailable"}
    step = state["routing_steps"] + 1
    execution = SpecialistRun(
        client, UUID(state["run_id"]), agent, step, budget.tool_calls - state["tool_calls"]
    )
    outcome: WorkflowState = {"cursor": cursor + 1, "routing_steps": step}
    started = perf_counter()
    started_at = datetime.now(UTC)
    try:
        if agent == "research":
            results = await execution.research(request, results)
        elif agent == "financial":
            results = await execution.financial(request, results)
        else:
            results = await execution.compliance(request, results)
        outcome["results"] = results.model_dump_json()
    except StepFailure as failure:
        outcome["stage"], outcome["issue"] = "failed", failure.code
    outcome["tool_calls"] = state["tool_calls"] + len(execution.traces)
    outcome["limitations"] = (*state["limitations"], *execution.limitations)
    event = TraceEvent(
        run_id=UUID(state["run_id"]),
        agent=agent,
        step=step,
        action="complete_specialty",
        started_at=started_at,
        completed_at=datetime.now(UTC),
        duration_ms=(perf_counter() - started) * 1000,
        status="failed" if "issue" in outcome else "succeeded",
        code=outcome.get("issue"),
    )
    outcome["trace"] = (
        *state["trace"],
        *(item.model_dump_json() for item in execution.traces),
        event.model_dump_json(),
    )
    return outcome


def _classification(results: WorkflowResults) -> AccessClassification:
    classes = [
        item.result.access
        for item in (results.financial_report, results.compliance_report, results.comparison)
        if item is not None
    ]
    if results.search is not None:
        classes.extend(hit.evidence.scope.access for hit in results.search.result.results)
    if results.answer is not None:
        classes.extend(claim.citation.scope.access for claim in results.answer.result.claims)
    order = tuple(AccessClassification)
    return max(classes, key=order.index, default=AccessClassification.PUBLIC)


def prepare_review(state: WorkflowState) -> WorkflowState:
    results = WorkflowResults.model_validate_json(state["results"])
    if results.financial_report is None and results.compliance_report is None:
        return {"stage": "completed"}
    content = DraftContent(
        run_id=UUID(state["run_id"]),
        access=_classification(results),
        results=results,
        limitations=tuple(state["limitations"]),
    )
    payload = content.model_dump(mode="json")
    draft = Draft(
        run_id=content.run_id,
        access=content.access,
        results=content.results,
        limitations=content.limitations,
        digest=digest(payload),
    )
    return {
        "draft": draft.model_dump_json(),
        "stage": "review_required",
        "trace": _trace(state, "request_review", "paused"),
    }


def review(state: WorkflowState) -> WorkflowState:
    draft = Draft.model_validate_json(state["draft"])
    decision = interrupt(
        {
            "run_id": str(draft.run_id),
            "version": draft.version,
            "draft_digest": draft.digest,
        }
    )
    receipt = ReviewReceipt.model_validate_json(decision)
    if (receipt.run_id, receipt.version, receipt.draft_digest) != (
        draft.run_id,
        draft.version,
        draft.digest,
    ):
        return {"stage": "failed", "issue": "review_integrity"}
    status: Literal["approved", "rejected"] = (
        "approved" if receipt.decision == "approve" else "rejected"
    )
    return {
        "stage": status,
        "receipt": receipt.model_dump_json(),
        "trace": _trace(state, "record_review", status),
    }


def build_graph() -> CompiledStateGraph[WorkflowState, GraphContext, WorkflowState, WorkflowState]:
    graph = StateGraph(WorkflowState, context_schema=GraphContext)
    graph.add_node("supervisor", supervise)
    graph.add_node("prepare", prepare_review)
    graph.add_node("human_review", review)
    routes = ["research", "financial", "compliance", "prepare", END]
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges("supervisor", dispatch, routes)
    for name in ("research", "financial", "compliance"):
        graph.add_node(name, specialist)
        graph.add_conditional_edges(name, dispatch, routes)
    graph.add_conditional_edges(
        "prepare",
        lambda state: "human_review" if state["stage"] == "review_required" else END,
        ["human_review", END],
    )
    graph.add_edge("human_review", END)
    return graph.compile(checkpointer=InMemorySaver())
