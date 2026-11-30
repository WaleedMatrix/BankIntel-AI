"""Native parser subprocess. The parent owns the public extraction boundary."""

import logging
import re
import sys
from io import BytesIO
from itertools import islice
from time import monotonic

from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfminer.pdfpage import PDFPage
from pdfplumber.page import Page
from pdfplumber.pdf import PDF
from pdfplumber.utils.exceptions import PdfminerException

from bankintel.documents.extraction import (
    ContentBlock,
    ExtractionError,
    ExtractionErrorCode,
    ExtractionResult,
    ExtractionStatus,
    PageAssessment,
    PageContent,
    QualityFlag,
)
from bankintel.documents.identity import DocumentVersionIdentity
from bankintel.documents.pdf import PdfLimits, pdf_failure
from bankintel.documents.pdf_layout import (
    Layout,
    mark_running_text,
    page_elements,
    region,
    to_blocks,
)

_XREF = re.compile(rb"startxref\s+([0-9]{1,12})\s+%%EOF[\t\n\r\f ]*$")
_XREF_TARGET = re.compile(rb"(?:xref\s|[0-9]+[ \t]+[0-9]+[ \t]+obj\b)")
_IGNORED_FEATURES = {"OpenAction", "AA", "Names", "AcroForm", "OCProperties", "Collection"}


def _valid_envelope(content: bytes) -> bool:
    if not re.match(rb"%PDF-[12]\.[0-9](?:\r|\n)", content[:12]):
        return False
    marker = _XREF.search(content[-4096:])
    if marker is None:
        return False
    offset = int(marker[1])
    return _XREF_TARGET.match(content, offset, offset + 48) is not None


def _classification(page: Page, raw_text: str) -> PageContent:
    has_text = bool(raw_text.strip())
    for image in page.images:
        area = region((image["x0"], image["top"], image["x1"], image["bottom"]), page.bbox)
        if area is not None and (area.right - area.left) * (area.bottom - area.top) >= 0.25:
            return PageContent.MIXED_CONTENT if has_text else PageContent.IMAGE_ONLY
    if has_text:
        return PageContent.NATIVE_TEXT
    if page.objects:
        return PageContent.REVIEW_REQUIRED
    return PageContent.BLANK


def assess_page(page: Page, layout: Layout, timings: list[float] | None = None) -> PageAssessment:
    started = monotonic()
    raw = page.extract_text()
    content = _classification(page, raw)
    after_text = monotonic()
    ocr = content in {PageContent.IMAGE_ONLY, PageContent.MIXED_CONTENT}
    flags: tuple[QualityFlag, ...] = ()
    if page.rotation:
        flags += (QualityFlag.LAYOUT_UNCERTAIN,)
    if page.page_obj.annots is not None or "AA" in page.page_obj.attrs:
        flags += (QualityFlag.UNSUPPORTED_FEATURE,)
    if content in {PageContent.NATIVE_TEXT, PageContent.MIXED_CONTENT}:
        layout.elements, table_flags = page_elements(page)
        flags += table_flags
        if not layout.elements:
            content = PageContent.REVIEW_REQUIRED
            ocr = False
    if ocr or content == PageContent.REVIEW_REQUIRED:
        flags += (QualityFlag.MISSING_CONTENT,)
    if timings is not None:
        timings[0] += after_text - started
        timings[1] += monotonic() - after_text
    return PageAssessment(
        page_number=layout.number,
        printed_label=page.page_obj.label,
        content=content,
        ocr_required=ocr,
        raw_text=raw,
        quality_flags=flags,
    )


def open_pages(stream: BytesIO, maximum: int) -> tuple[PDF, list[PDFPage]]:
    pdf = PDF(stream)
    if pdf.doc.encryption is not None:
        raise PDFPasswordIncorrect
    if "Pages" not in pdf.doc.catalog:
        raise ValueError("missing page tree")
    return pdf, list(islice(PDFPage.create_pages(pdf.doc), maximum + 1))


def parse_pdf(
    content: bytes, version: DocumentVersionIdentity, limits: PdfLimits
) -> ExtractionResult:
    if not _valid_envelope(content):
        return pdf_failure(version, ExtractionErrorCode.INVALID_PDF)

    with BytesIO(content) as stream:
        try:
            pdf, source_pages = open_pages(stream, limits.max_pages)
        except (PDFPasswordIncorrect, PdfminerException) as error:
            cause = error.args[0] if error.args else None
            code = (
                ExtractionErrorCode.ENCRYPTED_PDF
                if isinstance(error, PDFPasswordIncorrect)
                or isinstance(cause, PDFPasswordIncorrect)
                else ExtractionErrorCode.INVALID_PDF
            )
            return pdf_failure(version, code)
        except Exception:
            # The third-party parser can raise several document-specific exception types.
            return pdf_failure(version, ExtractionErrorCode.INVALID_PDF)

        if not source_pages:
            return pdf_failure(version, ExtractionErrorCode.INVALID_PDF)
        if len(source_pages) > limits.max_pages:
            return pdf_failure(version, ExtractionErrorCode.PAGE_LIMIT)

        total_objects = 0
        layouts: list[Layout] = []
        assessments: list[PageAssessment] = []
        errors: list[ExtractionError] = []
        for number, source in enumerate(source_pages, 1):
            layout = Layout(number, (0, 0, 0, 0))
            try:
                page = Page(pdf, source, page_number=number)
                try:
                    layout.bounds = page.bbox
                    count = sum(len(objects) for objects in page.objects.values())
                    if count > 12_000:
                        raise OverflowError
                    assessment = assess_page(page, layout)
                finally:
                    page.close()
                total_objects += count
                if total_objects > limits.max_objects:
                    return pdf_failure(version, ExtractionErrorCode.OBJECT_LIMIT)
            except (OverflowError, MemoryError):
                return pdf_failure(version, ExtractionErrorCode.OBJECT_LIMIT)
            except Exception:
                # Preserve other pages if one page cannot be interpreted.
                layout.elements.clear()
                assessment = PageAssessment(
                    page_number=number,
                    content=PageContent.NATIVE_FAILURE,
                    ocr_required=False,
                    quality_flags=(QualityFlag.MISSING_CONTENT,),
                )
            issue = page_issue(assessment)
            if issue is not None:
                errors.append(ExtractionError(code=issue, page_number=number))
            layouts.append(layout)
            assessments.append(assessment)

        return assemble(version, layouts, assessments, errors, document_flags(pdf))


def page_issue(assessment: PageAssessment) -> ExtractionErrorCode | None:
    if assessment.ocr_required:
        return ExtractionErrorCode.OCR_REQUIRED
    return {
        PageContent.REVIEW_REQUIRED: ExtractionErrorCode.PAGE_REVIEW_REQUIRED,
        PageContent.NATIVE_FAILURE: ExtractionErrorCode.UNREADABLE_PAGE,
    }.get(assessment.content)


def document_flags(pdf: PDF) -> tuple[QualityFlag, ...]:
    return (
        (QualityFlag.UNSUPPORTED_FEATURE,)
        if _IGNORED_FEATURES.intersection(pdf.doc.catalog)
        else ()
    )


def assemble(
    version: DocumentVersionIdentity,
    layouts: list[Layout],
    assessments: list[PageAssessment],
    errors: list[ExtractionError],
    quality_flags: tuple[QualityFlag, ...],
    *,
    page_local_tables: bool = False,
    deadline: float | None = None,
) -> ExtractionResult:
    mark_running_text(layouts)
    sections: list[tuple[int, str]] = []
    blocks: list[ContentBlock] = []
    for layout in layouts:
        if deadline is not None and monotonic() >= deadline:
            raise TimeoutError
        if page_local_tables and assessments[layout.number - 1].content in {
            PageContent.NATIVE_FAILURE,
            PageContent.REVIEW_REQUIRED,
        }:
            sections.clear()
        if page_local_tables:
            for element in layout.elements:
                if element.table is not None:
                    element.flags = tuple(
                        dict.fromkeys((*element.flags, QualityFlag.TABLE_STRUCTURE_UNCERTAIN))
                    )
        page_blocks, uncertain = to_blocks(layout, sections)
        blocks.extend(page_blocks)
        flags = assessments[layout.number - 1].quality_flags
        if uncertain:
            flags += (QualityFlag.LAYOUT_UNCERTAIN,)
        if QualityFlag.TABLE_STRUCTURE_UNCERTAIN in flags or any(
            QualityFlag.TABLE_STRUCTURE_UNCERTAIN in block.quality_flags for block in page_blocks
        ):
            errors.append(
                ExtractionError(
                    code=ExtractionErrorCode.UNSUPPORTED_LAYOUT, page_number=layout.number
                )
            )
        assessments[layout.number - 1] = assessments[layout.number - 1].model_copy(
            update={"quality_flags": flags}
        )

    if not blocks and not errors:
        errors.append(ExtractionError(code=ExtractionErrorCode.NO_CONTENT))
    status = (
        ExtractionStatus.PARTIAL
        if blocks and errors
        else ExtractionStatus.COMPLETE
        if blocks
        else ExtractionStatus.FAILED
    )
    result = ExtractionResult(
        version=version,
        page_count=len(assessments),
        status=status,
        blocks=tuple(blocks),
        errors=tuple(errors),
        pages=tuple(assessments),
        quality_flags=quality_flags,
    )
    if deadline is not None and monotonic() >= deadline:
        raise TimeoutError
    return result


def main() -> None:
    # Keep parser diagnostics and document contents out of worker logs.
    logging.disable(logging.CRITICAL)
    if sys.platform.startswith("linux"):
        import resource

        limit = 768 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))

    version = DocumentVersionIdentity.model_validate_json(sys.argv[1])
    limits = PdfLimits.model_validate_json(sys.argv[2])
    content = sys.stdin.buffer.read(limits.max_bytes + 1)
    result = (
        pdf_failure(version, ExtractionErrorCode.FILE_LIMIT)
        if len(content) > limits.max_bytes
        else parse_pdf(content, version, limits)
    )
    sys.stdout.buffer.write(result.model_dump_json().encode("utf-8"))


if __name__ == "__main__":
    main()
