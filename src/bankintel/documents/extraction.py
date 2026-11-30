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
    LAYOUT_UNCERTAIN = "layout_uncertain"
    RUNNING_HEADER = "running_header"
    RUNNING_FOOTER = "running_footer"
    UNSUPPORTED_FEATURE = "unsupported_feature"
    OCR_CONFLICT = "ocr_conflict"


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
    footnotes: tuple[Label, ...] = ()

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
    UNSUPPORTED_MEDIA = "unsupported_media"
    INTEGRITY_MISMATCH = "integrity_mismatch"
    INVALID_PDF = "invalid_pdf"
    ENCRYPTED_PDF = "encrypted_pdf"
    FILE_LIMIT = "file_limit"
    PAGE_LIMIT = "page_limit"
    OBJECT_LIMIT = "object_limit"
    TIME_LIMIT = "time_limit"
    OUTPUT_LIMIT = "output_limit"
    PROFILE_NOT_AUTHORIZED = "profile_not_authorized"
    OCR_REQUIRED = "ocr_required"
    PAGE_REVIEW_REQUIRED = "page_review_required"
    OCR_ENGINE_UNAVAILABLE = "ocr_engine_unavailable"
    OCR_LANGUAGE_UNAVAILABLE = "ocr_language_unavailable"
    OCR_RASTER_LIMIT = "ocr_raster_limit"
    OCR_RENDER_FAILED = "ocr_render_failed"
    OCR_TIMEOUT = "ocr_timeout"
    OCR_ENGINE_FAILED = "ocr_engine_failed"
    OCR_NO_TEXT = "ocr_no_text"
    # Retain compatibility with sealed runs that used one code for both conditions.
    OCR_TASK_LIMIT = "ocr_task_limit"
    OCR_PAGE_LIMIT = "ocr_page_limit"
    OCR_SLOT_BUSY = "ocr_slot_busy"
    OCR_CONFLICT = "ocr_conflict"
    TABLE_REQUIRED = "table_required"


class ExtractionError(Contract):
    code: ExtractionErrorCode
    page_number: PageNumber | None = None


class PageContent(StrEnum):
    NATIVE_TEXT = "native_text"
    BLANK = "blank"
    IMAGE_ONLY = "image_only"
    MIXED_CONTENT = "mixed_content"
    NATIVE_FAILURE = "native_failure"
    REVIEW_REQUIRED = "review_required"


class OcrStatus(StrEnum):
    RECOGNIZED = "recognized"
    BLANK = "blank"
    FAILED = "failed"


class OcrEvidence(Contract):
    status: OcrStatus
    observations: tuple[ContentBlock, ...] = ()

    @model_validator(mode="after")
    def verify_observations(self) -> Self:
        if (self.status == OcrStatus.RECOGNIZED) != bool(self.observations):
            raise ValueError("Only recognized OCR evidence has observations")
        if any(block.method != ExtractionMethod.OCR for block in self.observations):
            raise ValueError("OCR evidence requires OCR method attribution")
        return self


class PageAssessment(Contract):
    page_number: PageNumber
    content: PageContent
    ocr_required: bool
    printed_label: str | None = None
    raw_text: str | None = None
    ocr: OcrEvidence | None = None
    quality_flags: tuple[QualityFlag, ...] = ()

    @model_validator(mode="after")
    def verify_ocr_required(self) -> Self:
        if self.ocr_required != (
            self.content in {PageContent.IMAGE_ONLY, PageContent.MIXED_CONTENT}
        ):
            raise ValueError("OCR routing is inconsistent with the page assessment")
        if self.ocr is not None and (
            not self.ocr_required
            or any(
                block.source_page.page_number != self.page_number for block in self.ocr.observations
            )
        ):
            raise ValueError("OCR evidence must belong to the selected physical page")
        return self


class ExtractionResult(Contract):
    version: DocumentVersionIdentity
    page_count: PageNumber | None
    status: ExtractionStatus
    blocks: tuple[ContentBlock, ...]
    errors: tuple[ExtractionError, ...]
    pages: tuple[PageAssessment, ...] = ()
    quality_flags: tuple[QualityFlag, ...] = ()

    @model_validator(mode="after")
    def verify_result(self) -> Self:
        if self.status == ExtractionStatus.COMPLETE and (not self.blocks or self.errors):
            raise ValueError("Complete results require blocks and no errors")
        if self.status == ExtractionStatus.PARTIAL and (not self.blocks or not self.errors):
            raise ValueError("Partial results require both blocks and errors")
        if self.status == ExtractionStatus.FAILED and (self.blocks or not self.errors):
            raise ValueError("Failed results require errors and no blocks")
        if self.pages and (
            self.page_count != len(self.pages)
            or any(page.page_number != number for number, page in enumerate(self.pages, 1))
        ):
            raise ValueError("Page assessments must cover the physical pages in order")
        if self.page_count is not None:
            pages = [block.source_page.page_number for block in self.blocks]
            pages.extend(error.page_number for error in self.errors if error.page_number)
            if any(page > self.page_count for page in pages):
                raise ValueError("Source page exceeds page count")
        return self
