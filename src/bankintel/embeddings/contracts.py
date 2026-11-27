"""Immutable model, input and vector contracts for the offline worker."""

import hashlib
import math
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator
from pydantic.types import NonNegativeInt, PositiveInt

from bankintel.documents.identity import Contract, Key, Sha256
from bankintel.retrieval.contracts import Span, fingerprint

Revision = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
Repo = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")]
ArtifactPath = Annotated[
    str,
    StringConstraints(
        pattern=r"^(?:onnx/model\.onnx|model\.onnx|tokenizer\.json|README\.md|LICENSE|NOTICE)$"
    ),
]
NORM_TOLERANCE = 1e-4


class Pooling(StrEnum):
    CLS = "cls"
    MEAN = "masked_mean"


class Artifact(Contract):
    path: ArtifactPath
    sha256: Sha256
    size: Annotated[int, Field(gt=0, le=180_000_000)]


class ModelSpec(Contract):
    key: Key
    repository: Repo
    revision: Revision
    license: Literal["MIT", "Apache-2.0"]
    dimensions: Annotated[int, Field(ge=1, le=1536)]
    input_limit: Annotated[int, Field(ge=8, le=512)]
    pooling: Pooling
    normalization: Literal["l2"] = "l2"
    query_prefix: Annotated[str, StringConstraints(max_length=200)] = ""
    passage_prefix: Annotated[str, StringConstraints(max_length=200)] = ""
    artifacts: tuple[Artifact, ...]

    @model_validator(mode="after")
    def validate_bundle(self) -> Self:
        paths = tuple(item.path for item in self.artifacts)
        if (
            len(paths) != len(set(paths))
            or sum(path.endswith(".onnx") for path in paths) != 1
            or not {"tokenizer.json", "README.md"}.issubset(paths)
        ):
            raise ValueError("Expected one graph, a tokenizer and the pinned upstream card")
        return self

    @property
    def artifact_manifest_sha256(self) -> str:
        return fingerprint(
            "bankintel:embedding-artifacts:v1", ArtifactManifest(files=self.artifacts)
        )

    @property
    def model_id(self) -> str:
        return fingerprint("bankintel:embedding-model:v1", self)

    @property
    def tokenizer_id(self) -> str:
        return next(item.sha256 for item in self.artifacts if item.path == "tokenizer.json")


class ArtifactManifest(Contract):
    files: tuple[Artifact, ...]


PackageVersion = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9.+_-]{0,79}$")]


class InferenceConfig(Contract):
    runtime_version: PackageVersion
    tokenizer_version: PackageVersion
    numeric_version: PackageVersion
    threads: Annotated[int, Field(ge=1, le=8)] = 2
    batch_size: Annotated[int, Field(ge=1, le=32)] = 8
    representation_version: Literal[1] = 1

    @property
    def sha256(self) -> str:
        return fingerprint("bankintel:embedding-inference:v1", self)


class EmbeddingIssue(StrEnum):
    MODEL_NOT_REGISTERED = "model_not_registered"
    ARTIFACT_MISSING = "artifact_missing"
    ARTIFACT_INTEGRITY = "artifact_integrity"
    RUNTIME_UNAVAILABLE = "runtime_unavailable"
    MODEL_LOAD = "model_load"
    INPUT_LIMIT = "input_limit"
    INVALID_INPUT = "invalid_input"
    INFERENCE_FAILED = "inference_failed"
    INVALID_VECTOR = "invalid_vector"
    GENERATION_CONFLICT = "generation_conflict"
    GENERATION_NOT_FOUND = "generation_not_found"


class EmbeddingError(ValueError):
    def __init__(self, issue: EmbeddingIssue) -> None:
        self.issue = issue
        super().__init__(issue.value)


class Location(Contract):
    fragment_index: NonNegativeInt
    span: Span


class TableLocation(Contract):
    block_index: NonNegativeInt
    row: NonNegativeInt | None = None
    column: NonNegativeInt | None = None
    note: NonNegativeInt | None = None
    cell_span: Span | None = None

    @model_validator(mode="after")
    def validate_position(self) -> Self:
        if (self.row is None) == (self.note is None) or (
            self.column is not None and self.row is None
        ):
            raise ValueError("A table mapping needs a row or note position")
        if self.cell_span is not None and self.column is None and self.note is None:
            raise ValueError("A subspan requires a cell or note")
        return self


class ModelInput(Contract):
    model_id: Sha256
    parent_chunk_id: Sha256 | None
    sequence: NonNegativeInt
    kind: Literal["query", "passage"]
    text: Annotated[str, StringConstraints(min_length=1)]
    tokens: PositiveInt
    original_text: tuple[Location, ...] = ()
    table: tuple[TableLocation, ...] = ()
    context_omitted: bool = False

    @model_validator(mode="after")
    def validate_provenance(self) -> Self:
        if self.kind == "query":
            if self.parent_chunk_id is not None or self.original_text or self.table:
                raise ValueError("Query inputs carry no passage provenance")
        elif self.parent_chunk_id is None or bool(self.original_text) == bool(self.table):
            raise ValueError("Passage inputs require parent identity and one source mapping")
        return self

    @property
    def input_sha256(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()

    @property
    def segment_id(self) -> str:
        return fingerprint("bankintel:embedding-segment:v1", self)


class EmbeddingVector(Contract):
    model_id: Sha256
    segment_id: Sha256
    dimensions: PositiveInt
    values: tuple[float, ...]
    status: Literal["generated"] = "generated"

    @model_validator(mode="after")
    def validate_vector(self) -> Self:
        if (
            len(self.values) != self.dimensions
            or any(not math.isfinite(value) for value in self.values)
            or not math.isclose(math.hypot(*self.values), 1.0, abs_tol=NORM_TOLERANCE)
        ):
            raise ValueError("Expected a finite unit vector of the declared size")
        return self


class GenerationKey(Contract):
    chunk_set_id: Sha256
    model_id: Sha256
    inference_sha256: Sha256
    version_id: Sha256
    run_id: UUID

    @property
    def generation_id(self) -> str:
        return fingerprint("bankintel:embedding-generation:v1", self)
