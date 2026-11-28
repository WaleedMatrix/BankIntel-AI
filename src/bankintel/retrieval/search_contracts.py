"""Immutable contracts for the internal, scoped retrieval baselines."""

from datetime import date
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator
from pydantic.types import FiniteFloat, NonNegativeInt, PositiveInt

from bankintel.documents.extraction import Table
from bankintel.documents.identity import Contract, Sha256
from bankintel.documents.manifest import AccessClassification, Label
from bankintel.retrieval.contracts import (
    EvidenceScope,
    SourceReference,
    Span,
    TextFragment,
    fingerprint,
)


class SearchMethod(StrEnum):
    LEXICAL = "lexical"
    SEMANTIC = "semantic"


class RetrievalIssue(StrEnum):
    INVALID_SCOPE = "invalid_scope"
    INVALID_CONFIGURATION = "invalid_configuration"
    QUERY_LIMIT = "query_limit"
    EMPTY_QUERY = "empty_query"
    NO_ELIGIBLE_EVIDENCE = "no_eligible_evidence"
    NO_SEARCH_TERMS = "no_search_terms"
    NO_MATCHES = "no_matches"
    GENERATION_MISSING = "generation_missing"
    INCOMPATIBLE_GENERATION = "incompatible_generation"
    EVIDENCE_MISMATCH = "evidence_mismatch"
    CONFLICT = "conflict"
    INVALID_QUERY_VECTOR = "invalid_query_vector"
    MODEL_UNAVAILABLE = "model_unavailable"
    DATABASE_FAILURE = "database_failure"
    TIMEOUT = "timeout"
    STALE_EVIDENCE = "stale_evidence"


class RetrievalError(ValueError):
    def __init__(self, issue: RetrievalIssue) -> None:
        self.issue = issue
        super().__init__(issue.value)


class SearchQuery(Contract):
    text: Annotated[str, StringConstraints(max_length=2048)]


class CandidateSelection(Contract):
    version_id: Sha256
    run_id: UUID
    review_confirmed: bool = False
    lexical_generation_id: Sha256 | None = None
    embedding_generation_id: Sha256 | None = None


class TrustedRetrievalScope(Contract):
    """The calling service resolves resource permission before setting this scope."""

    permitted_access: Annotated[frozenset[AccessClassification], Field(min_length=1, max_length=2)]
    targets: Annotated[tuple[CandidateSelection, ...], Field(max_length=128)]
    as_of: date | None = None
    published_on_or_before: date | None = None

    @model_validator(mode="after")
    def verify_scope(self) -> Self:
        if self.permitted_access - {AccessClassification.PUBLIC, AccessClassification.INTERNAL}:
            raise ValueError("Unsupported access scope")
        if len({target.version_id for target in self.targets}) != len(self.targets):
            raise ValueError("Select one extraction run per version")
        return self


class LexicalConfiguration(Contract):
    schema_version: Literal[1] = 1
    dictionary: Literal["english", "simple"] = "english"
    weighting: Literal["uniform", "field"] = "field"
    exact_references: bool = True

    @property
    def sha256(self) -> str:
        return fingerprint("bankintel:lexical-profile:v1", self)


class SearchConfiguration(Contract):
    method: SearchMethod
    limit: Annotated[int, Field(ge=1, le=50)] = 10
    lexical: LexicalConfiguration | None = None

    @model_validator(mode="after")
    def verify_method(self) -> Self:
        if (self.method is SearchMethod.LEXICAL) != (self.lexical is not None):
            raise ValueError("A lexical profile is required only for lexical retrieval")
        return self


class TableEvidence(Contract):
    source: SourceReference
    original: Table
    parent_rows: Span | None
    parent_notes: Span | None


class EvidenceReference(Contract):
    scope: EvidenceScope
    title: Label
    section_path: tuple[Label, ...]
    text: tuple[TextFragment, ...] = ()
    table: TableEvidence | None = None

    @model_validator(mode="after")
    def verify_evidence(self) -> Self:
        if bool(self.text) == (self.table is not None):
            raise ValueError("Evidence must contain exact text spans or original table data")
        return self


class RetrievalResult(Contract):
    rank: PositiveInt
    parent_chunk_id: Sha256
    generation_id: Sha256
    matching_segment_id: Sha256 | None = None
    model_id: Sha256 | None = None
    inference_sha256: Sha256 | None = None
    raw_score: FiniteFloat
    score_kind: Literal["ts_rank_cd", "cosine_distance"]
    configuration: SearchConfiguration
    evidence: EvidenceReference

    @model_validator(mode="after")
    def verify_score(self) -> Self:
        if self.configuration.method is SearchMethod.SEMANTIC:
            if (
                self.score_kind != "cosine_distance"
                or self.matching_segment_id is None
                or self.model_id is None
                or self.inference_sha256 is None
                or not -1e-6 <= self.raw_score <= 2.000001
            ):
                raise ValueError(
                    "Semantic results require a bounded cosine distance and model identity"
                )
        elif (
            self.score_kind != "ts_rank_cd"
            or self.matching_segment_id is not None
            or self.model_id is not None
            or self.inference_sha256 is not None
            or not 0 <= self.raw_score <= 1
        ):
            raise ValueError("Lexical results require a normalized native text rank")
        return self


class IndexedGeneration(Contract):
    generation_id: Sha256
    version_id: Sha256
    run_id: UUID
    chunk_set_id: Sha256


class RetrievalDiagnostics(Contract):
    selected_targets: NonNegativeInt
    eligible_generations: NonNegativeInt
    eligible_parents: NonNegativeInt
    excluded_targets: NonNegativeInt
    issue: RetrievalIssue | None = None
    generations: tuple[IndexedGeneration, ...] = ()


class RankedResults(Contract):
    configuration: SearchConfiguration
    results: tuple[RetrievalResult, ...]
    diagnostics: RetrievalDiagnostics

    @model_validator(mode="after")
    def verify_order(self) -> Self:
        if (
            len(self.results) > self.configuration.limit
            or tuple(result.rank for result in self.results)
            != tuple(range(1, len(self.results) + 1))
            or len({result.parent_chunk_id for result in self.results}) != len(self.results)
            or any(result.configuration != self.configuration for result in self.results)
            or bool(self.results) == (self.diagnostics.issue is not None)
        ):
            raise ValueError("Expected contiguous, distinct, consistently configured results")
        return self
