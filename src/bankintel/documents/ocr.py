"""Apply OCR to selected physical pages and preserve the native evidence."""

import re
import unicodedata
from collections import defaultdict
from threading import BoundedSemaphore
from time import monotonic

from bankintel.documents.extraction import (
    BoundingRegion,
    ContentBlock,
    ExtractionError,
    ExtractionErrorCode,
    ExtractionResult,
    ExtractionStatus,
    OcrEvidence,
    OcrStatus,
    PageAssessment,
    QualityFlag,
)
from bankintel.documents.ocr_engine import OcrConfig, OcrLimits, recognize_page
from bankintel.documents.pdf import DEFAULT_LIMITS, PdfLimits, extract_pdf
from bankintel.documents.validation import AcceptedInput

DEFAULT_OCR_LIMITS = OcrLimits()
_SLOTS = BoundedSemaphore(2)
_AMOUNT = re.compile(r"\d[\d,]*\.\d{2}\b")


def _canonical(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).lower().split())


def _overlap(candidate: BoundingRegion | None, existing: BoundingRegion | None) -> float:
    if candidate is None or existing is None:
        return 0
    width = max(0.0, min(candidate.right, existing.right) - max(candidate.left, existing.left))
    height = max(0.0, min(candidate.bottom, existing.bottom) - max(candidate.top, existing.top))
    return (
        width * height / ((candidate.right - candidate.left) * (candidate.bottom - candidate.top))
    )


def merge_page(
    native: list[ContentBlock], evidence: OcrEvidence
) -> tuple[list[ContentBlock], tuple[QualityFlag, ...]]:
    additions: list[ContentBlock] = []
    flags: list[QualityFlag] = []
    for candidate in evidence.observations:
        canonical = _canonical(candidate.text or "")
        overlaps = [
            block
            for block in native + additions
            if _overlap(candidate.source_page.region, block.source_page.region) >= 0.35
        ]
        if any(
            canonical in {_canonical(line) for line in (block.text or "").splitlines()}
            for block in overlaps
        ):
            continue
        if overlaps:
            if QualityFlag.OCR_CONFLICT not in flags:
                flags.append(QualityFlag.OCR_CONFLICT)
            continue
        additions.append(candidate)
    if native and additions:
        flags.append(QualityFlag.LAYOUT_UNCERTAIN)
    if sum(bool(_AMOUNT.search(block.text or "")) for block in evidence.observations) >= 2:
        flags.append(QualityFlag.TABLE_STRUCTURE_UNCERTAIN)
    return additions, tuple(flags)


def _apply(
    native: ExtractionResult,
    content: bytes,
    config: OcrConfig,
    limits: OcrLimits,
    unavailable: ExtractionErrorCode | None,
) -> ExtractionResult:
    deadline = monotonic() + limits.total_seconds
    by_page: dict[int, list[ContentBlock]] = defaultdict(list)
    for block in native.blocks:
        by_page[block.source_page.page_number].append(block)
    errors = [error for error in native.errors if error.code != ExtractionErrorCode.OCR_REQUIRED]
    pages: list[PageAssessment] = []
    selected = 0
    for page in native.pages:
        if not page.ocr_required:
            pages.append(page)
            continue
        selected += 1
        number = page.page_number
        outcome: OcrEvidence | ExtractionErrorCode
        if unavailable is not None:
            outcome = unavailable
        elif selected > limits.max_pages:
            outcome = ExtractionErrorCode.OCR_TASK_LIMIT
        else:
            outcome = recognize_page(
                content, number, config, limits, min(deadline, monotonic() + limits.page_seconds)
            )

        if isinstance(outcome, ExtractionErrorCode):
            errors.append(ExtractionError(code=outcome, page_number=number))
            pages.append(page.model_copy(update={"ocr": OcrEvidence(status=OcrStatus.FAILED)}))
            continue

        blocks = by_page[number]
        additional, flags = merge_page(blocks, outcome)
        blocks.extend(additional)
        if QualityFlag.OCR_CONFLICT in flags:
            errors.append(
                ExtractionError(code=ExtractionErrorCode.OCR_CONFLICT, page_number=number)
            )
        remaining = tuple(
            flag for flag in page.quality_flags if flag != QualityFlag.MISSING_CONTENT
        )
        pages.append(
            page.model_copy(
                update={
                    "ocr": outcome,
                    "quality_flags": tuple(dict.fromkeys((*remaining, *flags))),
                }
            )
        )

    result_blocks = tuple(block for page in pages for block in by_page[page.page_number])
    if not result_blocks and not errors:
        errors.append(ExtractionError(code=ExtractionErrorCode.NO_CONTENT))
    status = ExtractionStatus.FAILED
    if result_blocks:
        status = ExtractionStatus.PARTIAL if errors else ExtractionStatus.COMPLETE
    return ExtractionResult(
        version=native.version,
        page_count=native.page_count,
        status=status,
        blocks=result_blocks,
        pages=tuple(pages),
        errors=tuple(errors),
        quality_flags=native.quality_flags,
    )


def extract_with_ocr(
    intake: AcceptedInput,
    content: bytes,
    *,
    config: OcrConfig,
    pdf_limits: PdfLimits = DEFAULT_LIMITS,
    ocr_limits: OcrLimits = DEFAULT_OCR_LIMITS,
) -> ExtractionResult:
    """Verify the immutable PDF with the native boundary before starting OCR."""
    native = extract_pdf(intake, content, limits=pdf_limits)
    if not any(page.ocr_required for page in native.pages):
        return native
    issue = config.availability_issue()
    if issue is not None:
        return _apply(native, content, config, ocr_limits, issue)
    if not _SLOTS.acquire(blocking=False):
        return _apply(native, content, config, ocr_limits, ExtractionErrorCode.OCR_TASK_LIMIT)
    try:
        return _apply(native, content, config, ocr_limits, None)
    finally:
        _SLOTS.release()
