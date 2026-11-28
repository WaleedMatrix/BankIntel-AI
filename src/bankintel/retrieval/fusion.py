"""Typed hybrid results and deterministic reciprocal rank fusion."""

from collections.abc import Sequence
from enum import StrEnum
from math import fsum, isfinite
from typing import Annotated, Literal, Self

from pydantic import Field, ValidationError, model_validator
from pydantic.types import FiniteFloat, NonNegativeInt, PositiveInt

from bankintel.documents.identity import Contract, Sha256
from bankintel.retrieval.search_contracts import (
    EvidenceReference,
    LexicalConfiguration,
    RetrievalDiagnostics,
    RetrievalError,
    RetrievalIssue,
    RetrievalResult,
    SearchMethod,
)

_Depth = Annotated[int, Field(ge=1, le=50)]
_Weight = Annotated[FiniteFloat, Field(ge=0, le=100)]


class HybridConfiguration(Contract):
    schema_version: Literal[1] = 1
    lexical: LexicalConfiguration = Field(default_factory=LexicalConfiguration)
    lexical_depth: _Depth = 20
    semantic_depth: _Depth = 20
    limit: _Depth = 10
    smoothing: Annotated[int, Field(ge=1, le=1000)] = 60
    lexical_weight: _Weight = 1.0
    semantic_weight: _Weight = 1.0
    execution: Literal["sequential", "concurrent"] = "sequential"
    fallback: Literal["strict", "lexical_if_model_unavailable"] = "strict"
    timeout_seconds: Annotated[FiniteFloat, Field(ge=0.05, le=120)] = 30.0
    exact_reference_guard: bool = False

    @model_validator(mode="after")
    def verify_enabled(self) -> Self:
        weights = self.lexical_weight, self.semantic_weight
        if not any(weights) or any(0 < weight < 1e-6 for weight in weights):
            raise ValueError("At least one weight must be enabled with a minimum of 0.000001")
        if self.exact_reference_guard and (
            not self.lexical_weight or not self.lexical.exact_references
        ):
            raise ValueError("The exact reference guard requires exact lexical retrieval")
        return self


class Contribution(Contract):
    method: SearchMethod
    rank: PositiveInt
    raw_score: FiniteFloat
    score_kind: Literal["ts_rank_cd", "cosine_distance"]
    generation_id: Sha256
    matching_segment_id: Sha256 | None = None
    model_id: Sha256 | None = None
    inference_sha256: Sha256 | None = None
    reciprocal_score: FiniteFloat


class HybridHit(Contract):
    rank: PositiveInt
    parent_chunk_id: Sha256
    evidence: EvidenceReference
    contributions: tuple[Contribution, ...]
    fused_score: FiniteFloat


class BranchStatus(StrEnum):
    DISABLED = "disabled"
    EMPTY = "empty"
    COMPLETE = "complete"
    FAILED = "failed"


class BranchReport(Contract):
    method: SearchMethod
    status: BranchStatus
    selected_targets: NonNegativeInt
    candidate_count: NonNegativeInt = 0
    retrieval: RetrievalDiagnostics | None = None
    failure: RetrievalIssue | None = None


class HybridDiagnostics(Contract):
    lexical: BranchReport
    semantic: BranchReport
    candidate_union: NonNegativeInt
    degraded: bool
    issue: RetrievalIssue | None
    exact_reference_applied: bool = False


class HybridResults(Contract):
    configuration: HybridConfiguration
    results: tuple[HybridHit, ...]
    diagnostics: HybridDiagnostics

    @model_validator(mode="after")
    def verify_order(self) -> Self:
        size = len(self.results)
        if (
            size > self.configuration.limit
            or size > self.diagnostics.candidate_union
            or tuple(item.rank for item in self.results) != tuple(range(1, size + 1))
            or len({item.parent_chunk_id for item in self.results}) != size
            or bool(size) == (self.diagnostics.issue is not None)
        ):
            raise ValueError("Expected contiguous, distinct hybrid results")
        return self


def fuse_rankings(
    lexical: Sequence[RetrievalResult],
    semantic: Sequence[RetrievalResult],
    configuration: HybridConfiguration,
) -> tuple[HybridHit, ...]:
    """Fuse without truncation so the caller can inspect the candidate union."""
    try:
        configuration = HybridConfiguration.model_validate(configuration.model_dump())
    except ValidationError:
        raise RetrievalError(RetrievalIssue.INVALID_CONFIGURATION) from None
    parents: dict[str, tuple[EvidenceReference, list[Contribution]]] = {}
    for rows, method, weight, depth in (
        (lexical, SearchMethod.LEXICAL, configuration.lexical_weight, configuration.lexical_depth),
        (
            semantic,
            SearchMethod.SEMANTIC,
            configuration.semantic_weight,
            configuration.semantic_depth,
        ),
    ):
        if rows and (not weight or len(rows) > depth):
            raise RetrievalError(RetrievalIssue.INVALID_CONFIGURATION)
        seen: set[str] = set()
        for rank, row in enumerate(rows, start=1):
            parent = row.parent_chunk_id
            if (
                row.rank != rank
                or parent in seen
                or row.configuration.method is not method
                or not isfinite(row.raw_score)
            ):
                raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH)
            seen.add(parent)
            evidence, contributions = parents.setdefault(parent, (row.evidence, []))
            if evidence != row.evidence:
                raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH)
            contributions.append(
                Contribution(
                    method=method,
                    rank=rank,
                    generation_id=row.generation_id,
                    matching_segment_id=row.matching_segment_id,
                    model_id=row.model_id,
                    inference_sha256=row.inference_sha256,
                    raw_score=row.raw_score,
                    score_kind=row.score_kind,
                    reciprocal_score=weight / (configuration.smoothing + rank),
                )
            )
    scores = [
        (parent, evidence, tuple(parts), fsum(part.reciprocal_score for part in parts))
        for parent, (evidence, parts) in parents.items()
    ]
    scores.sort(key=lambda item: (-item[3], min(part.rank for part in item[2]), item[0]))
    return tuple(
        HybridHit(
            rank=rank,
            parent_chunk_id=parent,
            evidence=evidence,
            contributions=parts,
            fused_score=score,
        )
        for rank, (parent, evidence, parts, score) in enumerate(scores, start=1)
    )
