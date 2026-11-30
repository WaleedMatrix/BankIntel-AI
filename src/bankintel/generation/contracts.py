"""Immutable request, model and answer boundaries for internal grounded generation."""

from enum import StrEnum
from typing import Annotated, Literal, Protocol, Self
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator
from pydantic.types import FiniteFloat, NonNegativeInt

from bankintel.documents.identity import Contract, Key, Sha256
from bankintel.embeddings.contracts import Repo, Revision
from bankintel.retrieval.contracts import EvidenceScope, SourceReference, Span
from bankintel.retrieval.fusion import HybridDiagnostics
from bankintel.retrieval.rerank_contracts import CandidateStrategy
from bankintel.retrieval.search_contracts import RetrievalDiagnostics, SearchQuery

MAX_CONTEXT = 4096
MAX_MODEL_BYTES = 1_250_000_000
PROMPT_VERSION: Literal["grounded-facts-v1"] = "grounded-facts-v1"
AnswerStatus = Literal[
    "answered",
    "insufficient_evidence",
    "conflicting_evidence",
    "review_required",
    "generation_failed",
]
SourceId = Annotated[str, StringConstraints(pattern=r"^S[1-9][0-9]?$")]
Value = Annotated[str, StringConstraints(min_length=1, max_length=160)]


class GenerationIssue(StrEnum):
    ARTIFACT_MISSING = "artifact_missing"
    ARTIFACT_INTEGRITY = "artifact_integrity"
    RUNTIME_START = "runtime_start"
    RUNTIME_FAILURE = "runtime_failure"
    INVALID_CONFIGURATION = "invalid_configuration"
    CONTEXT_LIMIT = "context_limit"
    TIMEOUT = "timeout"
    BUSY = "busy"
    OUTPUT_LIMIT = "output_limit"
    OUTPUT_INVALID = "output_invalid"


class GenerationError(ValueError):
    def __init__(self, issue: GenerationIssue) -> None:
        self.issue = issue
        super().__init__(issue.value)


class ModelIdentity(Contract):
    key: Key
    repository: Repo
    revision: Revision
    artifact_sha256: Sha256
    artifact_bytes: Annotated[int, Field(gt=0, le=MAX_MODEL_BYTES)]
    upstream_context: Annotated[int, Field(ge=MAX_CONTEXT)]
    license: Literal["Apache-2.0"] = "Apache-2.0"
    quantization: Literal["Q4_K_M"] = "Q4_K_M"


class GenerationConfig(Contract):
    context_window: Annotated[int, Field(ge=512, le=MAX_CONTEXT)] = MAX_CONTEXT
    input_tokens: Annotated[int, Field(ge=256, le=MAX_CONTEXT)] = 2048
    output_tokens: Annotated[int, Field(ge=32, le=256)] = 96
    timeout_seconds: Annotated[FiniteFloat, Field(ge=0.05, le=120)] = 45.0
    temperature: Annotated[FiniteFloat, Field(ge=0, le=1)] = 0.0
    seed: Annotated[int, Field(ge=0, le=2**31 - 1)] = 42

    @model_validator(mode="after")
    def verify_budget(self) -> Self:
        if self.input_tokens + self.output_tokens > self.context_window:
            raise ValueError("Input and reserved output must fit the configured context")
        return self


class RagRequest(Contract):
    question: SearchQuery
    correlation_id: UUID
    strategy: CandidateStrategy = CandidateStrategy.SEMANTIC
    rerank: bool = False
    max_candidates: Annotated[int, Field(ge=1, le=10)] = 5
    max_sources: Annotated[int, Field(ge=1, le=20)] = 10
    context_mode: Literal["baseline", "requested-only"] = "baseline"
    generation: GenerationConfig = Field(default_factory=GenerationConfig)
    evidence_use: Literal["local_information_only"] = "local_information_only"


class ChatMessage(Contract):
    role: Literal["system", "user"]
    content: Annotated[str, StringConstraints(min_length=1, max_length=180_000)] = Field(repr=False)


class PreparedPrompt(Contract):
    template_sha256: Sha256
    tokens: Annotated[tuple[NonNegativeInt, ...], Field(min_length=1, max_length=MAX_CONTEXT)] = (
        Field(repr=False)
    )
    version: Literal["grounded-facts-v1"] = PROMPT_VERSION


class DraftClaim(Contract):
    source: SourceId
    value: Value
    quote: Annotated[str, StringConstraints(min_length=1, max_length=320)] | None = None


class ModelDraft(Contract):
    status: Literal["answer", "abstain"]
    claims: Annotated[tuple[DraftClaim, ...], Field(max_length=4)]

    @model_validator(mode="after")
    def verify_status(self) -> Self:
        if bool(self.claims) != (self.status == "answer"):
            raise ValueError("Answers require claims and abstentions require an empty list")
        return self


class Completion(Contract):
    raw: Annotated[str, StringConstraints(max_length=16_384)] = Field(repr=False)
    input_tokens: NonNegativeInt
    output_tokens: NonNegativeInt
    inference_ms: Annotated[FiniteFloat, Field(ge=0)]
    prompt_ms: Annotated[FiniteFloat, Field(ge=0)]
    truncated: bool = False


class LocalGenerator(Protocol):
    @property
    def model(self) -> ModelIdentity: ...

    def prepare(self, messages: tuple[ChatMessage, ...], timeout: float) -> PreparedPrompt: ...

    def complete(self, prompt: PreparedPrompt, config: GenerationConfig) -> Completion: ...


class Citation(Contract):
    source_id: SourceId
    parent_id: Sha256
    version_id: Sha256
    run_id: UUID
    scope: EvidenceScope
    reference: SourceReference
    span: Span | None = None
    row: NonNegativeInt | None = None
    column: NonNegativeInt | None = None
    quote: str


class VerifiedClaim(Contract):
    claim_id: Key
    subject: Value
    field: Value
    value: Value
    citation: Citation
    support: Literal["exact_governed_record"] = "exact_governed_record"


class Abstention(StrEnum):
    NONE_ELIGIBLE = "no_eligible_evidence"
    MISSING_VERSION = "missing_version_or_generation"
    UNSUPPORTED_QUESTION = "unsupported_question"
    MISSING_SUPPORT = "missing_support"
    UNKNOWN_EFFECTIVE_DATE = "unknown_effective_date"
    AMBIGUOUS_TABLE = "ambiguous_table"
    CONFLICT = "conflicting_records"
    CONTEXT_LIMIT = "insufficient_context_budget"
    MODEL_ABSTAINED = "model_abstained"
    BAD_CITATION = "invalid_citation"
    BAD_QUOTE = "invalid_quote"
    UNSUPPORTED_CLAIM = "unsupported_claim"
    EVIDENCE_CHANGED = "evidence_changed"
    GENERATION_FAILURE = "generation_failure"


class Omission(Contract):
    parent_id: Sha256
    reason: Literal[
        "duplicate", "source_limit", "token_limit", "mapping_limit", "unrequested_field"
    ]


class AnswerDiagnostics(Contract):
    retrieval: RetrievalDiagnostics | HybridDiagnostics | None = None
    model: ModelIdentity | None = None
    prompt_version: Literal["grounded-facts-v1"] = PROMPT_VERSION
    template_sha256: Sha256 | None = None
    input_tokens: NonNegativeInt = 0
    output_tokens: NonNegativeInt = 0
    sources: NonNegativeInt = 0
    omitted: tuple[Omission, ...] = ()
    failure: GenerationIssue | None = None
    retrieval_ms: FiniteFloat = 0
    planning_ms: FiniteFloat = 0
    context_ms: FiniteFloat = 0
    verification_ms: FiniteFloat = 0
    inference_ms: FiniteFloat = 0
    prompt_ms: FiniteFloat = 0
    total_ms: FiniteFloat = 0


class GroundedAnswer(Contract):
    correlation_id: UUID
    status: AnswerStatus
    claims: tuple[VerifiedClaim, ...] = ()
    reason: Abstention | None = None
    diagnostics: AnswerDiagnostics

    @model_validator(mode="after")
    def verify_status(self) -> Self:
        if (self.status == "answered") != bool(self.claims) or bool(self.claims) == (
            self.reason is not None
        ):
            raise ValueError("Only successful verified answers carry claims")
        return self
