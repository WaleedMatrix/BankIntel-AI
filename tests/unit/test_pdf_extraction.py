import hashlib
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from bankintel.documents import pdf_worker
from bankintel.documents.extraction import ExtractionErrorCode, ExtractionResult, PageContent
from bankintel.documents.manifest import SourceEntry
from bankintel.documents.pdf import PdfLimits, extract_pdf
from bankintel.documents.validation import AcceptedInput, FailedInput, Issue, evaluate_manifest
from scripts.evaluate_native_pdfs import ROOT, Case, annotations, load_fixture
from scripts.generate_pdf_fixtures import fixtures


@pytest.mark.parametrize("case", annotations(), ids=lambda case: case.name)
def test_annotated_pdf_corpus(case: Case) -> None:
    intake, content = load_fixture(case)
    # A direct worker test keeps extraction branches visible to coverage.
    result = (
        extract_pdf(intake, content, limits=case.limits)
        if len(content) > case.limits.max_bytes
        else pdf_worker.parse_pdf(content, intake.manifest.version, case.limits)
    )
    assert result.version == intake.manifest.version
    assert result.status == case.status
    assert tuple((error.code.value, error.page_number) for error in result.errors) == case.errors
    assert tuple(page.content for page in result.pages) == case.pages
    assert tuple(page.page_number for page in result.pages if page.ocr_required) == case.ocr
    assert result.quality_flags == case.flags
    if case.printed_labels:
        assert tuple(page.printed_label for page in result.pages) == case.printed_labels
    assert len(result.blocks) == len(case.blocks)
    for block, expected in zip(result.blocks, case.blocks, strict=True):
        assert block.source_page.page_number == expected.page
        assert block.section_path == expected.section_path
        assert block.block_type == expected.type
        assert block.text == expected.text
        assert block.table == expected.table
        assert block.method == "native"
        assert block.quality_flags == expected.flags
        assert block.confidence is None
        region = block.source_page.region
        assert region is not None
        assert 0 <= region.left < region.right <= 1
        assert 0 <= region.top < region.bottom <= 1


@pytest.fixture
def native() -> tuple[AcceptedInput, bytes]:
    return load_fixture(next(case for case in annotations() if case.name == "circular"))


def test_fixtures_are_deterministic() -> None:
    assert {f"synthetic-{key}.pdf" for key in fixtures()} == {
        path.name for path in ROOT.glob("*.pdf")
    }
    for name, content in fixtures().items():
        assert (ROOT / f"synthetic-{name}.pdf").read_bytes() == content


def test_public_boundary_uses_only_snapshot_and_serializes_deterministically(
    native: tuple[AcceptedInput, bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    intake, content = native
    never_open = intake.manifest.model_copy(update={"relative_path": "../synthetic-result.pdf"})
    intake = AcceptedInput(outcome="duplicate", manifest=never_open)
    monkeypatch.setenv("BANKINTEL_SYNTHETIC_CANARY", "not for the worker")

    run = subprocess.run

    def check_environment(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        assert "BANKINTEL_SYNTHETIC_CANARY" not in kwargs["env"]
        assert "-I" in args[0]
        return run(*args, **kwargs)

    monkeypatch.setattr("bankintel.documents.pdf.subprocess.run", check_environment)
    one = extract_pdf(intake, content)
    two = extract_pdf(intake, content)
    assert one.status == "complete"
    assert one.pages[0].raw_text is not None
    assert "SYNTHETIC Regulatory Circular" in one.pages[0].raw_text
    assert one.model_dump_json() == two.model_dump_json()
    assert ExtractionResult.model_validate_json(one.model_dump_json()) == one


@pytest.mark.parametrize(
    ("mutation", "code"),
    [
        ("hash", ExtractionErrorCode.INTEGRITY_MISMATCH),
        ("media", ExtractionErrorCode.UNSUPPORTED_MEDIA),
        ("timeout", ExtractionErrorCode.TIME_LIMIT),
    ],
)
def test_preflight_failures(
    native: tuple[AcceptedInput, bytes], mutation: str, code: ExtractionErrorCode
) -> None:
    intake, content = native
    limits = PdfLimits()
    if mutation == "hash":
        content += b"SYNTHETIC mismatch"
    elif mutation == "media":
        intake = AcceptedInput(
            outcome="accepted",
            manifest=intake.manifest.model_copy(update={"media_type": "text/plain"}),
        )
    else:
        limits = PdfLimits(timeout_seconds=0.001)
    result = extract_pdf(intake, content, limits=limits)
    assert result.status == "failed"
    assert (result.errors[0].code, result.page_count) == (code, None)


def test_object_limit(native: tuple[AcceptedInput, bytes]) -> None:
    intake, content = native
    result = extract_pdf(intake, content, limits=PdfLimits(max_objects=2))
    assert result.errors[0].code == ExtractionErrorCode.OBJECT_LIMIT
    assert not result.blocks


@pytest.mark.parametrize("output", [None, b"not json: SYNTHETIC raw diagnostic"])
def test_worker_diagnostics_are_safe(
    native: tuple[AcceptedInput, bytes], output: bytes | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if output is None:
            raise subprocess.CalledProcessError(
                1, ["synthetic-worker"], stderr=b"SYNTHETIC raw diagnostic"
            )
        return subprocess.CompletedProcess(["synthetic-worker"], 0, stdout=output)

    monkeypatch.setattr("bankintel.documents.pdf.subprocess.run", unavailable)
    intake, content = native
    result = extract_pdf(intake, content)
    assert result.errors[0].code == ExtractionErrorCode.EXTRACTION_FAILED
    assert "raw diagnostic" not in result.model_dump_json()
    assert not result.pages


def test_partial_native_failure_preserves_other_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    case = next(case for case in annotations() if case.name == "policy")
    intake, content = load_fixture(case)
    original = pdf_worker.page_elements

    def extract_or_raise(page: Any) -> Any:
        if page.page_number == 2:
            raise ValueError("SYNTHETIC raw diagnostic")
        return original(page)

    monkeypatch.setattr(pdf_worker, "page_elements", extract_or_raise)
    result = pdf_worker.parse_pdf(content, intake.manifest.version, PdfLimits())
    assert result.status == "partial"
    assert result.pages[1].content == PageContent.NATIVE_FAILURE
    assert not result.pages[1].ocr_required
    assert result.errors[0].code == ExtractionErrorCode.UNREADABLE_PAGE
    assert {block.source_page.page_number for block in result.blocks} == {1}
    assert "raw diagnostic" not in result.model_dump_json()


def test_input_header_is_insufficient_to_parse(
    native: tuple[AcceptedInput, bytes],
) -> None:
    intake, _ = native
    content = b"%PDF-1.4\nstartxref\n10000\n%%EOF\n"
    intake = AcceptedInput(
        outcome="accepted",
        manifest=intake.manifest.model_copy(
            update={"content_sha256": hashlib.sha256(content).hexdigest()}
        ),
    )
    assert extract_pdf(intake, content).errors[0].code == ExtractionErrorCode.INVALID_PDF


def test_unreadable_intake_diagnostics_are_safe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    policy = (ROOT.parent / "documents" / "manifests" / "policy.json").read_bytes()
    source = SourceEntry.model_validate_json(
        '{"source_id":"synthetic-bankintel-lab","kind":"synthetic",'
        '"institution":"SYNTHETIC BankIntel Training Bank"}'
    )

    def inaccessible(*args: object, **kwargs: object) -> None:
        raise PermissionError("SYNTHETIC raw filesystem diagnostic")

    sources: Mapping[str, SourceEntry] = {source.source_id: source}
    with monkeypatch.context() as patch:
        patch.setattr(Path, "lstat", inaccessible)
        result = evaluate_manifest(policy, tmp_path, sources, {})
    assert result == FailedInput(outcome="rejected", issue=Issue.UNREADABLE_FILE)
    assert "raw filesystem diagnostic" not in result.model_dump_json()
