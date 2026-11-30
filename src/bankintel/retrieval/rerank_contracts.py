"""Bounded cross-encoder configuration, evidence pairs and ranking results."""

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator
from pydantic.types import FiniteFloat, NonNegativeInt, PositiveInt

from bankintel.documents.identity import Contract, Key, Sha256
from bankintel.embeddings.contracts import (
    Artifact,
    ArtifactManifest,
    Location,
    Repo,
    Revision,
    TableLocation,
)
from bankintel.retrieval.contracts import fingerprint
from bankintel.retrieval.fusion import HybridDiagnostics, HybridHit
from bankintel.retrieval.search_contracts import RetrievalDiagnostics, RetrievalResult


class RerankIssue(StrEnum):
    MODEL_UNAVAILABLE = "model_unavailable"
    ARTIFACT_MISSING = "artifact_missing"
    ARTIFACT_INTEGRITY = "artifact_integrity"
    MODEL_LOAD = "model_load"
    INVALID_CONFIGURATION = "invalid_configuration"
    PAIR_LIMIT = "pair_limit"
    UNSUPPORTED_EVIDENCE = "unsupported_evidence"
    INFERENCE_FAILED = "inference_failed"
    INVALID_SCORE = "invalid_score"
    TIMEOUT = "timeout"


class RerankError(ValueError):
    def __init__(self, issue: RerankIssue) -> None:
        self.issue = issue
        super().__init__(issue.value)


class CrossEncoderSpec(Contract):
    key: Key
    repository: Repo
    revision: Revision
    license: Literal["Apache-2.0"]
    architecture: Literal["bert"]
    layers: Literal[6, 12]
    pair_limit: Annotated[int, Field(ge=8, le=512)]
    score_kind: Literal["relevance_logit"] = "relevance_logit"
    artifacts: tuple[Artifact, ...]

    @model_validator(mode="after")
    def verify_bundle(self) -> Self:
        paths = [item.path for item in self.artifacts]
        if sorted(paths) != ["README.md", "onnx/model.onnx", "tokenizer.json"]:
            raise ValueError("Expected one pinned graph, tokenizer and upstream card")
        return self

    @property
    def model_id(self) -> str:
        return fingerprint("bankintel:cross-encoder:v1", self)

    @property
    def artifact_manifest_sha256(self) -> str:
        return fingerprint("bankintel:rerank-artifacts:v1", ArtifactManifest(files=self.artifacts))

    @property
    def tokenizer_id(self) -> str:
        return next(item.sha256 for item in self.artifacts if item.path == "tokenizer.json")


class CandidateStrategy(StrEnum):
    SEMANTIC = "semantic"
    LEXICAL = "lexical"
    EQUAL_RRF = "equal_rrf"
    WEIGHTED_RRF = "weighted_rrf"


class RerankConfiguration(Contract):
    strategy: CandidateStrategy = CandidateStrategy.SEMANTIC
    depth: Annotated[int, Field(ge=1, le=50)] = 10
    limit: Annotated[int, Field(ge=1, le=50)] = 10
    pair_budget: Annotated[int, Field(ge=1, le=256)] = 128
    timeout_seconds: Annotated[FiniteFloat, Field(ge=0.05, le=120)] = 30.0
    fallback_if_unavailable: bool = False
    exact_reference_guard: bool = False
    expected_model_id: Sha256 | None = None

    @model_validator(mode="after")
    def verify_depth(self) -> Self:
        if self.limit > self.depth or self.depth > self.pair_budget:
            raise ValueError("Require final depth <= candidate depth <= pair budget")
        if self.exact_reference_guard and self.strategy not in {
            CandidateStrategy.WEIGHTED_RRF,
            CandidateStrategy.EQUAL_RRF,
        }:
            raise ValueError("The exact reference guard requires hybrid retrieval")
        return self


class PairReference(Contract):
    parent_chunk_id: Sha256
    sequence: NonNegativeInt
    model_id: Sha256
    input_sha256: Sha256
    query_tokens: PositiveInt
    evidence_tokens: PositiveInt
    special_tokens: PositiveInt
    token_count: PositiveInt
    original_text: tuple[Location, ...] = ()
    table: tuple[TableLocation, ...] = ()
    contextual_headers: tuple[TableLocation, ...] = ()
    section_context: bool = False

    @model_validator(mode="after")
    def verify_mapping(self) -> Self:
        if (
            bool(self.original_text) == bool(self.table)
            or self.query_tokens + self.evidence_tokens + self.special_tokens != self.token_count
        ):
            raise ValueError("Expected actual token counts and one source mapping")
        return self

    @property
    def segment_id(self) -> str:
        return fingerprint("bankintel:rerank-segment:v1", self)


class PairInput(Contract):
    query: str = Field(repr=False, min_length=1)
    evidence: str = Field(repr=False, min_length=1)
    reference: PairReference


Candidate = RetrievalResult | HybridHit


class QueryFeatures(Contract):
    standalone_reference: bool = False
    exact_guard_applied: bool = False
    transformations: tuple[Literal["exact_reference_guard"], ...] = ()


class RerankedHit(Contract):
    rank: PositiveInt
    original: Candidate
    score: FiniteFloat | None = None
    best_pair: PairReference | None = None


class RerankResults(Contract):
    configuration: RerankConfiguration
    model_id: Sha256 | None
    status: Literal["reranked", "empty", "fallback"]
    first_stage: RetrievalDiagnostics | HybridDiagnostics
    candidates: NonNegativeInt
    scored_pairs: NonNegativeInt = 0
    split_parents: NonNegativeInt = 0
    fallback_reason: RerankIssue | None = None
    features: QueryFeatures
    results: tuple[RerankedHit, ...]

    @model_validator(mode="after")
    def verify_ranking(self) -> Self:
        size = len(self.results)
        if (
            size > min(self.configuration.limit, self.candidates)
            or tuple(hit.rank for hit in self.results) != tuple(range(1, size + 1))
            or len({hit.original.parent_chunk_id for hit in self.results}) != size
            or (self.status == "empty") != (self.candidates == 0)
            or (self.status == "fallback") != (self.fallback_reason is not None)
        ):
            raise ValueError("Invalid reranking status or ranking order")
        if self.status == "reranked":
            if self.scored_pairs < self.candidates or any(
                hit.score is None
                or hit.best_pair is None
                or hit.best_pair.model_id != self.model_id
                or hit.best_pair.parent_chunk_id != hit.original.parent_chunk_id
                for hit in self.results
            ):
                raise ValueError("Reranked results require matching model and pair scores")
        elif self.scored_pairs or any(
            hit.score is not None or hit.best_pair is not None for hit in self.results
        ):
            raise ValueError("Unscored outcomes cannot carry neural scores")
        return self
