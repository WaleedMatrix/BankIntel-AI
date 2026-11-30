"""Apply trusted physical-page table expectations to assembled evidence."""

from bankintel.documents.extraction import (
    ContentBlock,
    ExtractionError,
    ExtractionErrorCode,
    ExtractionMethod,
    ExtractionResult,
    ExtractionStatus,
    QualityFlag,
)

TABLE_REVIEW_FLAGS = frozenset(
    {QualityFlag.TABLE_STRUCTURE_UNCERTAIN, QualityFlag.LAYOUT_UNCERTAIN, QualityFlag.OCR_CONFLICT}
)


def supported_table(block: ContentBlock) -> bool:
    return (
        block.table is not None
        and block.method in {ExtractionMethod.NATIVE, ExtractionMethod.MANUAL}
        and TABLE_REVIEW_FLAGS.isdisjoint(block.quality_flags)
    )


def enforce_table_expectations(
    result: ExtractionResult, required_pages: tuple[int, ...]
) -> ExtractionResult:
    if not required_pages or result.status is ExtractionStatus.FAILED:
        return result
    unsafe_pages = {
        page.page_number
        for page in result.pages
        if not TABLE_REVIEW_FLAGS.isdisjoint(page.quality_flags)
    }
    covered = {
        block.source_page.page_number
        for block in result.blocks
        if supported_table(block) and block.source_page.page_number not in unsafe_pages
    }
    missing = set(required_pages) - covered
    if not missing:
        return result
    errors = [
        ExtractionError(
            code=ExtractionErrorCode.TABLE_REQUIRED,
            page_number=number,
        )
        for number in sorted(missing)
        if result.page_count is not None and number <= result.page_count
    ]
    if len(errors) != len(missing):
        errors.append(ExtractionError(code=ExtractionErrorCode.TABLE_REQUIRED))
    uncertainty = QualityFlag.TABLE_STRUCTURE_UNCERTAIN
    pages = tuple(
        page.model_copy(
            update={"quality_flags": tuple(dict.fromkeys((*page.quality_flags, uncertainty)))}
        )
        if page.page_number in missing
        else page
        for page in result.pages
    )
    return ExtractionResult(
        version=result.version,
        page_count=result.page_count,
        status=ExtractionStatus.PARTIAL,
        blocks=result.blocks,
        pages=pages,
        errors=(*result.errors, *errors),
        quality_flags=tuple(dict.fromkeys((*result.quality_flags, uncertainty))),
    )
