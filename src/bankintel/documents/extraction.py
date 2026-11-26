from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, model_validator

from bankintel.documents.identity import Contract, DocumentVersionIdentity
from bankintel.documents.manifest import Label

Fraction = Annotated[float, Field(ge=0, le=1)]
PageNumber = Annotated[int, Field(ge=1)]


class ExtractionMethod(StrEnum):
    NATIVE = "native"
    OCR = "ocr"
    MANUAL = "manual"


class QualityFlag(StrEnum):
    LOW_CONFIDENCE = "low_confidence"
    MISSING_CONTENT = "missing_content"
    TABLE_STRUCTURE_UNCERTAIN = "table_structure_uncertain"


class BlockType(StrEnum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    TABLE = "table"


class BoundingRegion(Contract):
    left: Fraction
    top: Fraction
    right: Fraction
    bottom: Fraction

    @model_validator(mode="after")
    def verify_area(self) -> Self:
        if self.left >= self.right or self.top >= self.bottom:
            raise ValueError("Bounding region must have positive area")
        return self


class SourcePage(Contract):
    page_number: PageNumber
    region: BoundingRegion | None = None


class Table(Contract):
    rows: Annotated[tuple[tuple[str, ...], ...], Field(min_length=1)]
    header_rows: Annotated[int, Field(ge=0)] = 0

    @model_validator(mode="after")
    def verify_shape(self) -> Self:
        width = len(self.rows[0])
        if not width or any(len(row) != width for row in self.rows):
            raise ValueError("Table must have a nonempty rectangular shape")
        if self.header_rows > len(self.rows):
            raise ValueError("Header row count cannot exceed total rows")
        return self


class ContentBlock(Contract):
    source_page: SourcePage
    section_path: tuple[Label, ...]
    block_type: BlockType
    method: ExtractionMethod
    text: str | None = None
    table: Table | None = None
    quality_flags: tuple[QualityFlag, ...] = ()
    # Producers supply calibrated confidence only. None means unknown.
    confidence: Fraction | None = None

    @model_validator(mode="after")
    def verify_payload(self) -> Self:
        if self.block_type == BlockType.TABLE:
            if self.table is None or self.text is not None:
                raise ValueError("Table blocks require a table payload")
        elif self.table is not None or not self.text or not self.text.strip():
            raise ValueError("Text blocks require a nonempty text payload")
        return self


class ExtractionStatus(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    FAILED = "failed"


class ExtractionErrorCode(StrEnum):
    UNREADABLE_PAGE = "unreadable_page"
    UNSUPPORTED_LAYOUT = "unsupported_layout"
    NO_CONTENT = "no_content"
    EXTRACTION_FAILED = "extraction_failed"


class ExtractionError(Contract):
    code: ExtractionErrorCode
    page_number: PageNumber | None = None


class ExtractionResult(Contract):
    version: DocumentVersionIdentity
    page_count: PageNumber | None
    status: ExtractionStatus
    blocks: tuple[ContentBlock, ...]
    errors: tuple[ExtractionError, ...]

    @model_validator(mode="after")
    def verify_result(self) -> Self:
        if self.status == ExtractionStatus.COMPLETE and (not self.blocks or self.errors):
            raise ValueError("Complete results require blocks and no errors")
        if self.status == ExtractionStatus.PARTIAL and (not self.blocks or not self.errors):
            raise ValueError("Partial results require both blocks and errors")
        if self.status == ExtractionStatus.FAILED and (self.blocks or not self.errors):
            raise ValueError("Failed results require errors and no blocks")
        if self.page_count is not None:
            pages = [block.source_page.page_number for block in self.blocks]
            pages.extend(error.page_number for error in self.errors if error.page_number)
            if any(page > self.page_count for page in pages):
                raise ValueError("Source page exceeds page count")
        return self
