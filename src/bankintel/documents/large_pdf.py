"""Orchestrate reviewed native ranges and reconcile before returning any evidence."""

import hashlib
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic

from pydantic import ValidationError

from bankintel.documents.extraction import ExtractionError, ExtractionResult, QualityFlag
from bankintel.documents.extraction import ExtractionErrorCode as Code
from bankintel.documents.manifest import MediaType
from bankintel.documents.pdf import pdf_failure, worker_environment
from bankintel.documents.pdf_range_worker import failed_page
from bankintel.documents.pdf_ranges import (
    ASSEMBLY_RESERVE_SECONDS,
    BATCH_OBJECTS,
    BATCH_OUTPUT,
    BATCH_SECONDS,
    DOCUMENT_OBJECTS,
    DOCUMENT_OUTPUT,
    DOCUMENT_SECONDS,
    PAGE_OBJECTS,
    ParsedPage,
    RangeRequest,
    RangeResult,
    ReviewedPdf,
    plan_ranges,
)
from bankintel.documents.pdf_worker import assemble, page_issue
from bankintel.documents.validation import DEFAULT_MAX_BYTES, AcceptedInput


@dataclass(frozen=True)
class RangeMetrics:
    request: RangeRequest
    elapsed_seconds: float
    output_bytes: int
    object_counts: tuple[int | None, ...]
    charged_objects: int
    failure: Code | None
    initialization_seconds: float = 0
    layout_seconds: float = 0
    native_seconds: float = 0
    table_and_elements_seconds: float = 0
    peak_rss_bytes: int | None = None


def _run_range(content: bytes, request: RangeRequest, timeout: float) -> tuple[RangeResult, int]:
    identity = request.batch.identity
    try:
        process = subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "bankintel.documents.pdf_range_worker",
                request.model_dump_json(),
            ],
            input=content,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=worker_environment(),
            timeout=timeout,
            check=True,
        )
        size = len(process.stdout)
        if size > BATCH_OUTPUT:
            return RangeResult(identity=identity, issue=Code.OUTPUT_LIMIT), size
        result = RangeResult.model_validate_json(process.stdout)
    except subprocess.TimeoutExpired:
        return RangeResult(identity=identity, issue=Code.TIME_LIMIT), 0
    except (subprocess.CalledProcessError, OSError, ValidationError):
        return RangeResult(identity=identity, issue=Code.EXTRACTION_FAILED), 0
    return result, size


def _reconcile(request: RangeRequest, result: RangeResult) -> tuple[ParsedPage, ...]:
    numbers = tuple(request.batch.numbers)
    if (
        result.identity != request.batch.identity
        or (
            result.issue is None
            and tuple(page.assessment.page_number for page in result.pages) != numbers
        )
        or any(page.layout.number != page.assessment.page_number for page in result.pages)
        or any(
            (page.failure is None and (page.objects is None or page.objects > PAGE_OBJECTS))
            or (page.failure is not None and page.layout.elements)
            for page in result.pages
        )
        or (result.issue is not None and result.pages)
    ):
        return tuple(failed_page(number, Code.EXTRACTION_FAILED) for number in numbers)
    if result.issue is not None:
        return tuple(failed_page(number, result.issue) for number in numbers)
    return result.pages


def extract_reviewed_pdf(
    intake: AcceptedInput,
    content: bytes,
    reviewed: ReviewedPdf,
    *,
    observe: Callable[[RangeMetrics], None] | None = None,
) -> ExtractionResult:
    version = intake.manifest.version
    if intake.manifest.media_type != MediaType.PDF:
        return pdf_failure(version, Code.UNSUPPORTED_MEDIA)
    if len(content) > DEFAULT_MAX_BYTES:
        return pdf_failure(version, Code.FILE_LIMIT)
    if (
        intake.manifest.content_sha256 != reviewed.content_sha256
        or hashlib.sha256(content).hexdigest() != reviewed.content_sha256
    ):
        return pdf_failure(version, Code.INTEGRITY_MISMATCH)

    deadline = monotonic() + DOCUMENT_SECONDS
    spent = 0
    wire_bytes = 0
    pages: list[ParsedPage] = []
    flags: set[QualityFlag] = set()
    for batch in plan_ranges(reviewed):
        started = monotonic()
        budget = min(DOCUMENT_OBJECTS - spent, BATCH_OBJECTS)
        timeout = min(BATCH_SECONDS, deadline - started - ASSEMBLY_RESERVE_SECONDS)
        if budget <= 0 or timeout <= 0 or wire_bytes >= DOCUMENT_OUTPUT:
            code = (
                Code.OBJECT_LIMIT
                if budget <= 0
                else Code.TIME_LIMIT
                if timeout <= 0
                else Code.OUTPUT_LIMIT
            )
            pages.extend(failed_page(number, code) for number in batch.numbers)
            continue
        request = RangeRequest(reviewed=reviewed, batch=batch, object_budget=budget)
        result, size = _run_range(content, request, timeout)
        wire_bytes += size
        if result.identity == batch.identity and result.issue in {
            Code.INTEGRITY_MISMATCH,
            Code.FILE_LIMIT,
            Code.PAGE_LIMIT,
            Code.INVALID_PDF,
            Code.ENCRYPTED_PDF,
        }:
            return pdf_failure(version, result.issue)
        reconciled = _reconcile(request, result)
        known = tuple(page.objects for page in reconciled)
        observed = sum(count for count in known if count is not None)
        charged = max(observed, budget if any(count is None for count in known) else 0)
        spent += charged
        if wire_bytes > DOCUMENT_OUTPUT:
            reconciled = tuple(failed_page(number, Code.OUTPUT_LIMIT) for number in batch.numbers)
        pages.extend(reconciled)
        if reconciled is result.pages:
            flags.update(result.flags)
        if observe is not None:
            observe(
                RangeMetrics(
                    request,
                    monotonic() - started,
                    size,
                    known,
                    charged,
                    next((page.failure for page in reconciled if page.failure), None),
                    result.initialization_seconds,
                    result.layout_seconds,
                    result.native_seconds,
                    result.table_and_elements_seconds,
                    result.peak_rss_bytes,
                )
            )
    errors = [
        ExtractionError(code=issue, page_number=page.assessment.page_number)
        for page in pages
        if (issue := page.failure or page_issue(page.assessment)) is not None
    ]
    try:
        return assemble(
            version,
            [page.layout for page in pages],
            [page.assessment for page in pages],
            errors,
            tuple(sorted(flags)),
            page_local_tables=True,
            deadline=deadline,
        )
    except TimeoutError:
        return pdf_failure(version, Code.TIME_LIMIT)
