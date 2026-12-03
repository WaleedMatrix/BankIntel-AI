"""Public workflow inputs, protected outputs and approval identities."""

from datetime import datetime
from typing import Annotated, Literal, Self, TypeVar
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from bankintel.banking.compliance import PolicyComparison
from bankintel.banking.financial_risk import FinancialAnalysisRequest, FinancialRiskAssessment
from bankintel.banking.identity import digest
from bankintel.banking.ratio_contracts import CalculationResult
from bankintel.banking.reporting import AnalyticalReport
from bankintel.documents.identity import Contract, Key, Sha256
from bankintel.documents.manifest import AccessClassification
from bankintel.generation.contracts import GroundedAnswer
from bankintel.mcp_tools.contracts import ComparisonInput, DocumentPage, QuestionInput, ToolOutput
from bankintel.retrieval.search_contracts import RankedResults

Specialist = Literal["research", "financial", "compliance"]
Stage = Literal["running", "completed", "review_required", "approved", "rejected", "failed"]
_T = TypeVar("_T", bound=Contract)


class WorkflowRequest(Contract):
    objective: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)
    ]
    research: QuestionInput | None = None
    financial: FinancialAnalysisRequest | None = None
    compliance: ComparisonInput | None = None


class ExecutionBudget(Contract):
    tool_calls: Annotated[int, Field(ge=1, le=9)] = 9
    routing_steps: Annotated[int, Field(ge=1, le=4)] = 4
    seconds: Annotated[float, Field(ge=0.05, le=180)] = 150.0


class RouteChoice(Contract):
    priority: Specialist


class RoutePlan(Contract):
    specialists: tuple[Specialist, ...]
    baseline: tuple[Specialist, ...]
    method: Literal["deterministic", "model", "fallback"]
    issue: Key | None = None


class TraceEvent(Contract):
    run_id: UUID
    agent: Literal["supervisor", "research", "financial", "compliance", "human"]
    step: Annotated[int, Field(ge=0)]
    action: Key
    tool: str | None = None
    started_at: datetime
    completed_at: datetime
    duration_ms: Annotated[float, Field(ge=0)]
    status: Literal["succeeded", "failed", "paused", "approved", "rejected"]
    code: Key | None = None
    execution_id: UUID | None = None
    review_required: bool = False


class WorkflowResults(Contract):
    search: ToolOutput[RankedResults] | None = Field(default=None, repr=False)
    page: ToolOutput[DocumentPage] | None = Field(default=None, repr=False)
    answer: ToolOutput[GroundedAnswer] | None = Field(default=None, repr=False)
    ratios: ToolOutput[tuple[CalculationResult, ...]] | None = Field(default=None, repr=False)
    risk: ToolOutput[FinancialRiskAssessment] | None = Field(default=None, repr=False)
    comparison: ToolOutput[PolicyComparison] | None = Field(default=None, repr=False)
    gaps: ToolOutput[PolicyComparison] | None = Field(default=None, repr=False)
    financial_report: ToolOutput[AnalyticalReport] | None = Field(default=None, repr=False)
    compliance_report: ToolOutput[AnalyticalReport] | None = Field(default=None, repr=False)


class DraftContent(Contract):
    run_id: UUID
    version: Literal[1] = 1
    access: AccessClassification
    results: WorkflowResults = Field(repr=False)
    limitations: tuple[Key, ...]
    review_required: Literal[True] = True


class Draft(DraftContent):
    digest: Sha256

    @model_validator(mode="after")
    def verify_digest(self) -> Self:
        if self.digest != digest(self.model_dump(mode="json", exclude={"digest"})):
            raise ValueError("draft_integrity")
        return self


class ReviewChallenge(Contract):
    run_id: UUID
    version: Literal[1] = 1
    draft_digest: Sha256
    checkpoint_id: str
    interrupt_id: str


class ReviewSubmission(ReviewChallenge):
    decision: Literal["approve", "reject"]
    reason: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
        | None
    ) = None


class ReviewReceipt(ReviewSubmission):
    reviewer: Key
    decided_at: datetime


class RunSummary(Contract):
    run_id: UUID
    stage: Stage
    routing: RoutePlan | None = None
    tool_calls: int = 0
    routing_steps: int = 0
    issue: Key | None = None
    limitations: tuple[Key, ...] = ()
    challenge: ReviewChallenge | None = None
    review: ReviewReceipt | None = None


class RunOutcome(Contract):
    summary: RunSummary
    results: WorkflowResults = Field(repr=False)
