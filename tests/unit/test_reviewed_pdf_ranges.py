import hashlib
import logging
import subprocess
import sys
from io import BytesIO
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from bankintel.documents import large_pdf, pdf_range_worker, pdf_windows_limits
from bankintel.documents.extraction import (
    ExtractionErrorCode as Code,
)
from bankintel.documents.extraction import ExtractionStatus, QualityFlag
from bankintel.documents.extraction_history import ExtractionConfiguration
from bankintel.documents.ingestion_contracts import IngestionRequest
from bankintel.documents.pdf import PdfLimits
from bankintel.documents.pdf_range_worker import read_range
from bankintel.documents.pdf_ranges import (
    PROFILE,
    RangeRequest,
    RangeResult,
    ReviewedPdf,
    plan_ranges,
)
from bankintel.documents.pdf_worker import parse_pdf
from bankintel.documents.validation import AcceptedInput
from scripts.evaluate_native_pdfs import annotations, load_fixture
from scripts.generate_pdf_fixtures import _pdf, _text


def _fixture(
    count: int = 7, *, oversized: bool = False
) -> tuple[AcceptedInput, bytes, ReviewedPdf]:
    intake, _ = load_fixture(next(case for case in annotations() if case.name == "circular"))
    pages = [
        (_text(50, 700, f"Synthetic range page {page}."), False) for page in range(1, count + 1)
    ]
    if oversized:
        pages[0] = (_text(50, 700, "A" * 12_001), False)
    content = _pdf(pages, first_label=20)
    digest = hashlib.sha256(content).hexdigest()
    intake = AcceptedInput(
        outcome="accepted", manifest=intake.manifest.model_copy(update={"content_sha256": digest})
    )
    return intake, content, ReviewedPdf(content_sha256=digest, page_count=count)


def test_plan_is_deterministic_and_covers_original_once() -> None:
    _, _, review = _fixture(213)
    one = plan_ranges(review)
    assert plan_ranges(review) == one
    assert len({batch.identity for batch in one}) == len(one) == 43
    assert tuple(number for batch in one for number in batch.numbers) == tuple(range(1, 214))
    assert list(one[-1].numbers) == [211, 212, 213]
    _, _, other = _fixture(214)
    assert one[0].identity != plan_ranges(other)[0].identity


def test_genuine_worker_preserves_original_offsets_regions_and_printed_labels() -> None:
    intake, content, reviewed = _fixture()
    metrics: list[large_pdf.RangeMetrics] = []
    result = large_pdf.extract_reviewed_pdf(intake, content, reviewed, observe=metrics.append)
    original = parse_pdf(content, intake.manifest.version, PdfLimits())
    assert result == original
    assert result.blocks[5].source_page.page_number == 6
    assert result.blocks[5].source_page.region is not None
    assert result.pages[5].printed_label == "25"
    assert [item.request.batch.first for item in metrics] == [1, 6]
    assert all(item.peak_rss_bytes for item in metrics)


@pytest.mark.parametrize(
    "defect",
    ["missing", "duplicate", "wrong_layout", "wrong_identity", "unreported_budget", "issue"],
)
def test_reconciliation_invalidates_untrusted_batch_inventory(
    defect: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    intake, content, reviewed = _fixture()

    def corrupt(data: bytes, request: RangeRequest, timeout: float) -> tuple[RangeResult, int]:
        result = read_range(data, request)
        if request.batch.first == 6:
            pages = result.pages
            if defect == "missing":
                return result.model_copy(update={"pages": pages[:1]}), 100
            if defect == "duplicate":
                return result.model_copy(update={"pages": (pages[0], pages[0])}), 100
            if defect == "wrong_layout":
                pages[0].layout.number = 1
            if defect == "wrong_identity":
                return result.model_copy(update={"identity": "0" * 64}), 100
            if defect == "unreported_budget":
                first = pages[0].model_copy(update={"objects": 12_001})
                return result.model_copy(update={"pages": (first, pages[1])}), 100
            if defect == "issue":
                return result.model_copy(update={"issue": Code.UNREADABLE_PAGE}), 100
        return result, 100

    monkeypatch.setattr(large_pdf, "_run_range", corrupt)
    result = large_pdf.extract_reviewed_pdf(intake, content, reviewed)
    assert result.status is ExtractionStatus.PARTIAL
    assert {error.page_number for error in result.errors} == {6, 7}
    assert all(error.code is Code.EXTRACTION_FAILED for error in result.errors)
    assert [block.source_page.page_number for block in result.blocks] == list(range(1, 6))


def test_per_page_and_batch_budget_preserve_honest_failure_inventory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    intake, content, reviewed = _fixture(oversized=True)
    first = plan_ranges(reviewed)[0]
    result = read_range(content, RangeRequest(reviewed=reviewed, batch=first, object_budget=55_000))
    assert result.pages[0].failure is Code.OBJECT_LIMIT
    assert (result.pages[0].objects or 0) > 12_000
    assert result.pages[1].failure is None
    capped = read_range(content, RangeRequest(reviewed=reviewed, batch=first, object_budget=100))
    assert all(page.failure is Code.OBJECT_LIMIT for page in capped.pages)

    def in_process(data: bytes, request: RangeRequest, timeout: float) -> tuple[RangeResult, int]:
        return read_range(data, request), 100

    monkeypatch.setattr(large_pdf, "_run_range", in_process)
    monkeypatch.setattr(large_pdf, "DOCUMENT_OBJECTS", 100)
    limited = large_pdf.extract_reviewed_pdf(intake, content, reviewed)
    assert limited.status is ExtractionStatus.FAILED
    assert len(limited.pages) == 7
    assert all(error.code is Code.OBJECT_LIMIT for error in limited.errors)


def test_verified_digest_and_expected_page_count_fail_closed() -> None:
    intake, content, reviewed = _fixture()
    wrong_bytes = large_pdf.extract_reviewed_pdf(intake, content + b"x", reviewed)
    wrong_count = large_pdf.extract_reviewed_pdf(
        intake, content, ReviewedPdf(content_sha256=reviewed.content_sha256, page_count=6)
    )
    assert wrong_bytes.errors[0].code is Code.INTEGRITY_MISMATCH
    assert wrong_count.errors[0].code is Code.PAGE_LIMIT


def test_timeout_discards_batch_and_reserves_its_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    intake, content, reviewed = _fixture()

    def timeout(*args: object, **kwargs: object) -> None:
        raise subprocess.TimeoutExpired("native child", 1)

    monkeypatch.setattr(subprocess, "run", timeout)
    metrics: list[large_pdf.RangeMetrics] = []
    result = large_pdf.extract_reviewed_pdf(intake, content, reviewed, observe=metrics.append)
    assert result.status is ExtractionStatus.FAILED
    assert {error.code for error in result.errors} == {Code.TIME_LIMIT}
    assert [item.charged_objects for item in metrics] == [55_000, 55_000]


def test_page_local_tables_require_review() -> None:
    intake, content = load_fixture(next(case for case in annotations() if case.name == "statement"))
    reviewed = ReviewedPdf(content_sha256=intake.manifest.content_sha256, page_count=1)
    result = large_pdf.extract_reviewed_pdf(intake, content, reviewed)
    table = next(block for block in result.blocks if block.table is not None)
    assert result.status is ExtractionStatus.PARTIAL
    assert QualityFlag.TABLE_STRUCTURE_UNCERTAIN in table.quality_flags
    assert any(error.code is Code.UNSUPPORTED_LAYOUT for error in result.errors)


def test_profile_uses_fixed_limits_and_one_attempt() -> None:
    limits = ExtractionConfiguration(pdf=PdfLimits(), native_profile=PROFILE)
    assert "native_profile" not in ExtractionConfiguration(pdf=PdfLimits()).model_dump()
    with pytest.raises(ValidationError, match="fixed limits"):
        ExtractionConfiguration(pdf=PdfLimits(max_pages=1), native_profile=PROFILE)
    with pytest.raises(ValidationError, match="single durable attempt"):
        IngestionRequest(request_key="test", version_id="0" * 64, configuration=limits)


@pytest.mark.parametrize("case_name", ["encrypted", "truncated"])
def test_range_rejects_unreadable_originals(case_name: str) -> None:
    intake, content = load_fixture(next(case for case in annotations() if case.name == case_name))
    reviewed = ReviewedPdf(content_sha256=intake.manifest.content_sha256, page_count=1)
    request = RangeRequest(reviewed=reviewed, batch=plan_ranges(reviewed)[0], object_budget=55_000)
    expected = Code.ENCRYPTED_PDF if case_name == "encrypted" else Code.INVALID_PDF
    assert read_range(content, request).issue is expected
    assert read_range(content + b"changed", request).issue is Code.INTEGRITY_MISMATCH


@pytest.mark.parametrize("capacity", [1, 4 * 1024 * 1024])
def test_child_wire_protocol_bounds_emitted_output(
    capacity: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, content, reviewed = _fixture()
    request = RangeRequest(reviewed=reviewed, batch=plan_ranges(reviewed)[1], object_budget=55_000)
    output = BytesIO()
    monkeypatch.setattr(pdf_range_worker, "BATCH_OUTPUT", capacity)
    monkeypatch.setattr(sys, "argv", ["worker", request.model_dump_json()])
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=BytesIO(content)))
    monkeypatch.setattr(sys, "stdout", SimpleNamespace(buffer=output))
    if sys.platform == "win32":
        monkeypatch.setattr(pdf_windows_limits, "apply_process_memory_limit", lambda limit: None)
    else:
        import resource

        monkeypatch.setattr(resource, "setrlimit", lambda kind, limit: None)
    previous = logging.root.manager.disable
    try:
        pdf_range_worker.main()
    finally:
        logging.disable(previous)
    result = RangeResult.model_validate_json(output.getvalue())
    assert result.identity == request.batch.identity
    if capacity == 1:
        assert result.issue is Code.OUTPUT_LIMIT and result.pages == ()
    else:
        assert [page.assessment.page_number for page in result.pages] == [6, 7]


@pytest.mark.parametrize(
    ("kind", "expected"),
    [("oversized", Code.OUTPUT_LIMIT), ("invalid", Code.EXTRACTION_FAILED)],
)
def test_parent_rejects_out_of_protocol_response(
    kind: str, expected: Code, monkeypatch: pytest.MonkeyPatch
) -> None:
    intake, content, reviewed = _fixture()
    output = b"not JSON"
    if kind == "oversized":
        monkeypatch.setattr(large_pdf, "BATCH_OUTPUT", 1)
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=output))
    result = large_pdf.extract_reviewed_pdf(intake, content, reviewed)
    assert result.status is ExtractionStatus.FAILED
    assert {error.code for error in result.errors} == {expected}


def test_dispatch_reserves_time_and_reconciliation_checks_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    intake, content, reviewed = _fixture()
    monkeypatch.setattr(large_pdf, "DOCUMENT_SECONDS", 10)
    result = large_pdf.extract_reviewed_pdf(intake, content, reviewed)
    assert len(result.pages) == 7
    assert {error.code for error in result.errors} == {Code.TIME_LIMIT}

    monkeypatch.setattr(large_pdf, "DOCUMENT_SECONDS", 0)
    result = large_pdf.extract_reviewed_pdf(intake, content, reviewed)
    assert not result.pages
    assert {error.code for error in result.errors} == {Code.TIME_LIMIT}


def test_file_limit_and_parser_initialization_memory_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    intake, content, reviewed = _fixture()
    request = RangeRequest(reviewed=reviewed, batch=plan_ranges(reviewed)[0], object_budget=55_000)
    with monkeypatch.context() as scoped:
        scoped.setattr(pdf_range_worker, "DEFAULT_MAX_BYTES", len(content) - 1)
        assert read_range(content, request).issue is Code.FILE_LIMIT
        scoped.setattr(large_pdf, "DEFAULT_MAX_BYTES", len(content) - 1)
        assert (
            large_pdf.extract_reviewed_pdf(intake, content, reviewed).errors[0].code
            is Code.FILE_LIMIT
        )

    def exhaust(*args: object) -> None:
        raise MemoryError

    monkeypatch.setattr(pdf_range_worker, "open_pages", exhaust)
    assert read_range(content, request).issue is Code.OBJECT_LIMIT


@pytest.mark.parametrize(
    ("failure", "expected"), [(MemoryError, Code.OBJECT_LIMIT), (ValueError, Code.UNREADABLE_PAGE)]
)
def test_page_failures_mark_original_coordinates(
    failure: type[Exception], expected: Code, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, content, reviewed = _fixture()
    request = RangeRequest(reviewed=reviewed, batch=plan_ranges(reviewed)[0], object_budget=55_000)
    real = pdf_range_worker.assess_page

    def broken(page: object, layout: object, timings: object) -> object:
        raise failure

    monkeypatch.setattr(pdf_range_worker, "assess_page", broken)
    result = read_range(content, request)
    assert result.pages[0].assessment.page_number == 1
    assert result.pages[0].failure is expected
    assert not result.pages[0].layout.elements
    monkeypatch.setattr(pdf_range_worker, "assess_page", real)
    assert all(page.failure is None for page in read_range(content, request).pages)


def test_reconciled_wire_budget_withholds_crossing_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    intake, content, reviewed = _fixture(12)

    def in_process(data: bytes, request: RangeRequest, timeout: float) -> tuple[RangeResult, int]:
        return read_range(data, request), 100

    monkeypatch.setattr(large_pdf, "_run_range", in_process)
    monkeypatch.setattr(large_pdf, "DOCUMENT_OUTPUT", 150)
    result = large_pdf.extract_reviewed_pdf(intake, content, reviewed)
    assert result.status is ExtractionStatus.PARTIAL
    assert tuple((error.page_number, error.code) for error in result.errors) == tuple(
        (number, Code.OUTPUT_LIMIT) for number in range(6, 13)
    )
