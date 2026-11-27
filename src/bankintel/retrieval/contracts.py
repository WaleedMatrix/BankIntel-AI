"""Immutable contracts shared by chunking strategies and downstream consumers."""

import hashlib
import json
from datetime import date
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator
from pydantic.types import NonNegativeInt, PositiveInt

from bankintel.documents.extraction import (
    BlockType,
    ExtractionError,
    ExtractionMethod,
    ExtractionStatus,
    Fraction,
    QualityFlag,
    SourcePage,
)
from bankintel.documents.identity import Contract, DocumentVersionIdentity, Key, Sha256
from bankintel.documents.manifest import (
    AccessClassification,
    EffectiveDates,
    Label,
    Lifecycle,
    PublicProvenance,
    RightsReview,
    SyntheticProvenance,
)


def canonical_json(value: Contract) -> bytes:
    return json.dumps(
        value.model_dump(mode="json"),
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")


def fingerprint(domain: str, value: Contract) -> str:
    return hashlib.sha256(domain.encode("ascii") + b"\0" + canonical_json(value)).hexdigest()


class Strategy(StrEnum):
    FIXED = "fixed"
    RECURSIVE = "recursive"
    STRUCTURE = "structure"


class ChunkingConfiguration(Contract):
    strategy: Strategy = Strategy.STRUCTURE
    strategy_version: Literal[1] = 1
    counting_method: Key = "unicode-four-v1"
    target_tokens: PositiveInt = 384
    max_tokens: PositiveInt = 480
    overlap_tokens: NonNegativeInt = 48

    @model_validator(mode="after")
    def verify_limits(self) -> Self:
        if not self.overlap_tokens < self.target_tokens <= self.max_tokens:
            raise ValueError("Require overlap < target <= maximum")
        return self

    @property
    def sha256(self) -> str:
        return fingerprint("bankintel:chunk-configuration:v1", self)


class EvidenceScope(Contract):
    version: DocumentVersionIdentity
    extraction_run_id: UUID
    extraction_configuration_sha256: Sha256
    artifact_sha256: Sha256
    access: AccessClassification
    dates: EffectiveDates
    lifecycle: Lifecycle
    as_of: date | None
    provenance: Annotated[PublicProvenance | SyntheticProvenance, Field(discriminator="kind")]
    redistribution: RightsReview
    extraction_status: ExtractionStatus
    extraction_flags: tuple[QualityFlag, ...]
    extraction_errors: tuple[ExtractionError, ...]
    review_required: bool
    review_confirmed: bool


class Span(Contract):
    start: NonNegativeInt
    end: PositiveInt

    @model_validator(mode="after")
    def verify_order(self) -> Self:
        if self.start >= self.end:
            raise ValueError("Span must have positive length")
        return self


class SourceReference(Contract):
    block_index: NonNegativeInt
    page: SourcePage
    section_path: tuple[Label, ...]
    block_type: BlockType
    method: ExtractionMethod
    block_flags: tuple[QualityFlag, ...]
    page_flags: tuple[QualityFlag, ...]
    confidence: Fraction | None


class TextFragment(Contract):
    source: SourceReference
    span: Span
    text: str

    @model_validator(mode="after")
    def verify_size(self) -> Self:
        if len(self.text) != self.span.end - self.span.start:
            raise ValueError("Text must match the span length")
        return self


class TableFragment(Contract):
    source: SourceReference
    row_span: Span | None
    rows: tuple[tuple[str, ...], ...]
    header_rows: NonNegativeInt
    column_count: PositiveInt
    note_span: Span | None = None
    footnotes: tuple[Label, ...] = ()

    @model_validator(mode="after")
    def verify_shape(self) -> Self:
        if self.row_span is None:
            if self.rows or not self.footnotes:
                raise ValueError("A rowless table fragment requires original notes")
        elif len(self.rows) != self.row_span.end - self.row_span.start:
            raise ValueError("Rows must match the original row span")
        if (self.note_span is None and self.footnotes) or (
            self.note_span is not None
            and len(self.footnotes) != self.note_span.end - self.note_span.start
        ):
            raise ValueError("Footnotes must match the original note span")
        if any(len(row) != self.column_count for row in self.rows):
            raise ValueError("Each row must contain the original number of columns")
        return self


class ExcludedTable(Contract):
    source: SourceReference
    reason: Literal["ineligible_table_structure"] = "ineligible_table_structure"


class ChunkNotice(StrEnum):
    SECTION_CONTEXT_OMITTED = "section_context_omitted"
    REPEATED_HEADERS_OMITTED = "repeated_headers_omitted"
    OVERSIZED_TABLE_COMPONENT = "oversized_table_component"


class ChunkPayload(Contract):
    schema_version: Literal[1] = 1
    scope: EvidenceScope
    configuration: ChunkingConfiguration
    configuration_sha256: Sha256
    sequence: NonNegativeInt
    kind: Literal["text", "table"]
    section_path: tuple[Label, ...]
    text: tuple[TextFragment, ...] = ()
    table: TableFragment | None = None
    context_prefix: str = ""
    retrieval_text: str
    token_count: NonNegativeInt
    token_count_kind: Literal["estimated", "exact"]
    notices: tuple[ChunkNotice, ...] = ()

    @model_validator(mode="after")
    def verify_payload(self) -> Self:
        if self.kind == "text":
            if not self.text or self.table is not None:
                raise ValueError("Text chunks require original text fragments")
        elif self.table is None or self.text:
            raise ValueError("Table chunks require an original table fragment")
        return self


class Chunk(Contract):
    chunk_id: Sha256
    payload: ChunkPayload

    @classmethod
    def seal(cls, payload: ChunkPayload) -> Self:
        return cls(chunk_id=fingerprint("bankintel:chunk:v1", payload), payload=payload)


class ChunkSetPayload(Contract):
    schema_version: Literal[1] = 1
    scope: EvidenceScope
    configuration: ChunkingConfiguration
    configuration_sha256: Sha256
    evidence_sha256: Sha256
    chunks: tuple[Chunk, ...]
    excluded_tables: tuple[ExcludedTable, ...] = ()


class ChunkSet(Contract):
    chunk_set_id: Sha256
    payload: ChunkSetPayload

    @classmethod
    def seal(cls, payload: ChunkSetPayload) -> Self:
        return cls(chunk_set_id=fingerprint("bankintel:chunk-set:v1", payload), payload=payload)
