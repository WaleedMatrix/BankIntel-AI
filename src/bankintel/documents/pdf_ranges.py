"""Fixed limits and private subprocess protocol for the reviewed native PDF profile."""

from hashlib import sha256
from typing import Annotated, Literal

from pydantic import Field

from bankintel.documents.extraction import ExtractionErrorCode, PageAssessment, QualityFlag
from bankintel.documents.identity import Contract, Sha256
from bankintel.documents.pdf_layout import Layout

PROFILE: Literal["reviewed-native-ranges-v1"] = "reviewed-native-ranges-v1"
MAX_PAGES = 240
BATCH_PAGES = 5
PAGE_OBJECTS = 12_000
BATCH_OBJECTS = 55_000
DOCUMENT_OBJECTS = 1_400_000
BATCH_SECONDS = 15
DOCUMENT_SECONDS = 420
ASSEMBLY_RESERVE_SECONDS = 15
BATCH_OUTPUT = 4 * 1024 * 1024
DOCUMENT_OUTPUT = 24 * 1024 * 1024
MEMORY_BYTES = 768 * 1024 * 1024


class ReviewedPdf(Contract):
    """Trusted worker configuration supplied outside the job and document."""

    content_sha256: Sha256
    page_count: Annotated[int, Field(ge=1, le=MAX_PAGES)]


class PdfRange(Contract):
    identity: Sha256
    first: int
    last: int

    @property
    def numbers(self) -> range:
        return range(self.first, self.last + 1)


def plan_ranges(reviewed: ReviewedPdf) -> tuple[PdfRange, ...]:
    return tuple(
        PdfRange(
            identity=sha256(
                f"{PROFILE}:{reviewed.content_sha256}:{first}:{last}".encode()
            ).hexdigest(),
            first=first,
            last=last,
        )
        for first in range(1, reviewed.page_count + 1, BATCH_PAGES)
        for last in (min(reviewed.page_count, first + BATCH_PAGES - 1),)
    )


class RangeRequest(Contract):
    reviewed: ReviewedPdf
    batch: PdfRange
    object_budget: Annotated[int, Field(ge=1, le=BATCH_OBJECTS)]


class ParsedPage(Contract):
    assessment: PageAssessment
    layout: Layout
    objects: Annotated[int, Field(ge=0)] | None
    failure: ExtractionErrorCode | None = None


class RangeResult(Contract):
    identity: Sha256
    pages: tuple[ParsedPage, ...] = ()
    issue: ExtractionErrorCode | None = None
    flags: tuple[QualityFlag, ...] = ()
    initialization_seconds: float = 0
    layout_seconds: float = 0
    native_seconds: float = 0
    table_and_elements_seconds: float = 0
    peak_rss_bytes: int | None = None
    schema_version: Literal[1] = 1
