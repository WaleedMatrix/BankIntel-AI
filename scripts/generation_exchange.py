"""Portable inference wire schema without a local evidence or judgment dependency."""

import hashlib
from pathlib import Path
from typing import Annotated, Final, Literal, TypeVar

from pydantic import Field, NonNegativeInt, StringConstraints

from bankintel.documents.identity import Contract, Key, Sha256
from bankintel.generation.contracts import (
    PROMPT_VERSION,
    Abstention,
    ChatMessage,
    GenerationConfig,
    GenerationIssue,
    SourceId,
)
from bankintel.retrieval.contracts import Span, canonical_json

Mode = Literal["retrieved", "oracle"]
Packing = Literal["baseline", "requested-only"]
FACTORIAL: Final = "task306c-synthetic-inference-v2"
MAX_FILE = 12_000_000
T = TypeVar("T", bound=Contract)


class Anchor(Contract):
    document: Key
    version: Sha256
    block: NonNegativeInt
    page: Annotated[int, Field(ge=1)]
    span: Span | None
    row: NonNegativeInt | None
    column: NonNegativeInt | None


class InputCase(Contract):
    id: Key
    mode: Mode
    reason: Abstention | None
    messages: tuple[ChatMessage, ChatMessage] | None
    anchors: dict[SourceId, Anchor]


class Bundle(Contract):
    format: Literal["task306b-synthetic-inference-v1", "task306c-synthetic-inference-v2"] = (
        "task306b-synthetic-inference-v1"
    )
    corpus: Literal["task306-development"] = "task306-development"
    prompt: Literal["grounded-facts-v1"] = PROMPT_VERSION
    draft: Literal["closed-claim-v1"] = "closed-claim-v1"
    packing: Packing = "requested-only"
    packing_model_sha256: Sha256
    packing_template_sha256: Sha256
    authority_sha256: Sha256
    configuration: GenerationConfig
    cases: Annotated[tuple[InputCase, ...], Field(min_length=1, max_length=126)]


class ReturnedCase(Contract):
    id: Key
    mode: Mode
    failure: GenerationIssue | None = None
    raw: Annotated[str, StringConstraints(min_length=1, max_length=16_384)] | None = Field(
        default=None, repr=False
    )
    skipped: bool = False
    input_tokens: NonNegativeInt = 0
    output_tokens: NonNegativeInt = 0
    prompt_ms: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 0
    inference_ms: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 0
    elapsed_ms: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 0


class DraftExport(Contract):
    format: Literal["task306b-returned-drafts-v1", "task306c-returned-drafts-v2"] = (
        "task306b-returned-drafts-v1"
    )
    bundle_sha256: Sha256
    model: Key
    model_revision: str
    artifact_sha256: Sha256
    runtime: str
    template_sha256: Sha256
    cold_ms: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    peak_child_rss: NonNegativeInt | None
    device: dict[str, str | int]
    rows: Annotated[tuple[ReturnedCase, ...], Field(min_length=1, max_length=126)]


class BoundCase(ReturnedCase):
    context_sha256: Sha256
    status: Literal["skipped", "drafted", "failed"]


class BoundDraftExport(DraftExport):
    format: Literal["task306b-returned-drafts-v1", "task306c-returned-drafts-v2"] = (
        "task306c-returned-drafts-v2"
    )
    configuration_sha256: Sha256
    draft_schema: Literal["closed-claim-v1"] = "closed-claim-v1"
    rows: Annotated[tuple[BoundCase, ...], Field(min_length=1, max_length=126)]


def digest(value: Contract) -> str:
    return hashlib.sha256(canonical_json(value)).hexdigest()


def load(path: Path, schema: type[T]) -> T:
    with path.open("rb") as stream:
        data = stream.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise ValueError("Evaluation file exceeds its limit")
    value = schema.model_validate_json(data)
    if data != canonical_json(value):
        raise ValueError("Evaluation file is not in canonical form")
    return value


def write(path: Path, value: Contract) -> None:
    content = canonical_json(value)
    if len(content) > MAX_FILE:
        raise ValueError("Evaluation file exceeds its limit")
    with path.open("xb") as stream:
        stream.write(content)
