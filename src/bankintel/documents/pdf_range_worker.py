"""Parse one bounded range directly from a verified original PDF."""

import hashlib
import logging
import sys
from io import BytesIO
from time import monotonic

from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfplumber.page import Page
from pdfplumber.utils.exceptions import PdfminerException

from bankintel.documents.extraction import (
    ExtractionErrorCode as Code,
)
from bankintel.documents.extraction import PageAssessment, PageContent, QualityFlag
from bankintel.documents.pdf_layout import Layout
from bankintel.documents.pdf_ranges import (
    BATCH_OUTPUT,
    MAX_PAGES,
    MEMORY_BYTES,
    PAGE_OBJECTS,
    ParsedPage,
    RangeRequest,
    RangeResult,
    plan_ranges,
)
from bankintel.documents.pdf_worker import _valid_envelope, assess_page, document_flags, open_pages
from bankintel.documents.validation import DEFAULT_MAX_BYTES


def failed_page(number: int, code: Code, count: int | None = None) -> ParsedPage:
    return ParsedPage(
        assessment=PageAssessment(
            page_number=number,
            content=PageContent.NATIVE_FAILURE,
            ocr_required=False,
            quality_flags=(QualityFlag.MISSING_CONTENT,),
        ),
        layout=Layout(number, (0, 0, 0, 0)),
        objects=count,
        failure=code,
    )


def read_range(content: bytes, request: RangeRequest) -> RangeResult:
    batch = request.batch
    identity = batch.identity
    if len(content) > DEFAULT_MAX_BYTES:
        return RangeResult(identity=identity, issue=Code.FILE_LIMIT)
    if hashlib.sha256(content).hexdigest() != request.reviewed.content_sha256:
        return RangeResult(identity=identity, issue=Code.INTEGRITY_MISMATCH)
    if batch not in plan_ranges(request.reviewed) or not _valid_envelope(content):
        return RangeResult(identity=identity, issue=Code.INVALID_PDF)
    with BytesIO(content) as stream:
        started = monotonic()
        try:
            pdf, pages = open_pages(stream, MAX_PAGES)
        except (PDFPasswordIncorrect, PdfminerException) as error:
            cause = error.args[0] if error.args else None
            code = (
                Code.ENCRYPTED_PDF
                if isinstance(error, PDFPasswordIncorrect)
                or isinstance(cause, PDFPasswordIncorrect)
                else Code.INVALID_PDF
            )
            return RangeResult(identity=identity, issue=code)
        except MemoryError:
            return RangeResult(identity=identity, issue=Code.OBJECT_LIMIT)
        except Exception:
            return RangeResult(identity=identity, issue=Code.INVALID_PDF)
        initialized = monotonic() - started
        if len(pages) != request.reviewed.page_count:
            return RangeResult(identity=identity, issue=Code.PAGE_LIMIT)

        spent = 0
        layout_seconds = 0.0
        timings = [0.0, 0.0]
        results: list[ParsedPage] = []
        for number in batch.numbers:
            if spent >= request.object_budget:
                results.append(failed_page(number, Code.OBJECT_LIMIT))
                continue
            count: int | None = None
            parsed: ParsedPage
            try:
                page = Page(pdf, pages[number - 1], page_number=number)
                try:
                    layout = Layout(number, page.bbox)
                    start_layout = monotonic()
                    count = sum(map(len, page.objects.values()))
                    layout_seconds += monotonic() - start_layout
                    spent += count
                    if count > PAGE_OBJECTS or spent > request.object_budget:
                        parsed = failed_page(number, Code.OBJECT_LIMIT, count)
                    else:
                        assessment = assess_page(page, layout, timings)
                        parsed = ParsedPage(assessment=assessment, layout=layout, objects=count)
                finally:
                    page.close()
            except MemoryError:
                spent = max(spent, request.object_budget)
                parsed = failed_page(number, Code.OBJECT_LIMIT, count)
            except Exception:
                if count is None:
                    spent = max(spent, request.object_budget)
                parsed = failed_page(number, Code.UNREADABLE_PAGE, count)
            results.append(parsed)
        return RangeResult(
            identity=identity,
            pages=tuple(results),
            flags=document_flags(pdf),
            initialization_seconds=initialized,
            layout_seconds=layout_seconds,
            native_seconds=timings[0],
            table_and_elements_seconds=timings[1],
            peak_rss_bytes=_peak_rss(),
        )


def _peak_rss() -> int | None:
    if sys.platform.startswith("linux"):
        import resource

        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024)
    if sys.platform == "win32":
        from bankintel.documents.pdf_windows_limits import peak_working_set

        return peak_working_set()
    return None


def main() -> None:
    logging.disable(logging.CRITICAL)
    request = RangeRequest.model_validate_json(sys.argv[1])
    if sys.platform.startswith("linux"):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
    elif sys.platform == "win32":
        from bankintel.documents.pdf_windows_limits import apply_process_memory_limit

        apply_process_memory_limit(MEMORY_BYTES)
    else:
        raise RuntimeError("unsupported memory limit platform")
    result = read_range(sys.stdin.buffer.read(DEFAULT_MAX_BYTES + 1), request)
    wire = result.model_dump_json().encode()
    if len(wire) > BATCH_OUTPUT:
        wire = (
            RangeResult(identity=request.batch.identity, issue=Code.OUTPUT_LIMIT)
            .model_dump_json()
            .encode()
        )
    sys.stdout.buffer.write(wire)


if __name__ == "__main__":
    main()
