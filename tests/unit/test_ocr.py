import os
import struct
import subprocess
import sys
from contextlib import closing
from io import BytesIO, TextIOWrapper
from pathlib import Path
from typing import Any

import pypdfium2
import pytest
from PIL import Image, ImageChops
from pydantic import ValidationError

from bankintel.documents import ocr, ocr_engine, ocr_render
from bankintel.documents.extraction import (
    BlockType,
    BoundingRegion,
    ContentBlock,
    ExtractionErrorCode,
    ExtractionMethod,
    ExtractionResult,
    OcrEvidence,
    OcrStatus,
    QualityFlag,
    SourcePage,
    Table,
)
from bankintel.documents.ingestion_processor import classify
from bankintel.documents.ocr import extract_with_ocr, merge_page
from bankintel.documents.ocr_engine import OcrConfig, OcrLimits, recognize_page
from bankintel.documents.pdf import PdfLimits
from bankintel.documents.pdf_worker import parse_pdf
from scripts.evaluate_ocr import ROOT, gold, load_fixture
from scripts.generate_ocr_fixtures import fixtures


def line(
    text: str,
    *,
    page: int = 1,
    top: float = 0.10,
    method: ExtractionMethod = ExtractionMethod.OCR,
) -> ContentBlock:
    return ContentBlock(
        source_page=SourcePage(
            page_number=page,
            region=BoundingRegion(left=0.10, right=0.60, top=top, bottom=top + 0.05),
        ),
        section_path=(),
        block_type=BlockType.PARAGRAPH,
        method=method,
        text=text,
    )


def evidence(*lines: ContentBlock) -> OcrEvidence:
    return OcrEvidence(status=OcrStatus.RECOGNIZED, observations=lines)


@pytest.fixture
def config(tmp_path: Path) -> OcrConfig:
    program = tmp_path / ("tesseract.exe" if os.name == "nt" else "tesseract")
    program.touch(mode=0o700)
    data = tmp_path / "tessdata"
    data.mkdir()
    (data / "eng.traineddata").write_text("SYNTHETIC test marker", encoding="utf-8")
    return OcrConfig(program, data)


def test_configuration_is_explicit_and_safe(
    config: OcrConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert OcrConfig().availability_issue() == ExtractionErrorCode.OCR_ENGINE_UNAVAILABLE
    assert OcrConfig(Path("tesseract"), config.tessdata).availability_issue() == (
        ExtractionErrorCode.OCR_ENGINE_UNAVAILABLE
    )
    assert (
        OcrConfig(config.executable).availability_issue()
        == ExtractionErrorCode.OCR_LANGUAGE_UNAVAILABLE
    )
    assert OcrConfig(config.executable, config.tessdata, "urd").availability_issue() == (
        ExtractionErrorCode.OCR_LANGUAGE_UNAVAILABLE
    )
    monkeypatch.setenv("BANKINTEL_TESSERACT", str(config.executable))
    monkeypatch.setenv("BANKINTEL_TESSDATA", str(config.tessdata))
    assert OcrConfig.from_environment() == config
    assert config.availability_issue() is None


@pytest.mark.parametrize(
    "name", ["clean", "low-resolution", "skew", "rotation", "noise", "financial"]
)
def test_render_selected_physical_page(name: str) -> None:
    _, pdf = load_fixture(name)
    rendered = ocr_render.render_page(pdf, 1, 180, 4_000_000)
    assert rendered.startswith(b"P" + ocr_engine._PNG)
    width, height = struct.unpack_from(">II", rendered, 17)
    assert width * height <= 4_000_000
    assert (width > height) == (name == "rotation")
    assert ocr_render.render_page(pdf, 1, 180, 50) == b"L"


def test_blank_and_generator_determinism() -> None:
    generated = fixtures()
    assert set(generated) == set(gold())
    assert generated == fixtures()
    for name, data in generated.items():
        checked_in = (ROOT / f"synthetic-{name}.pdf").read_bytes()
        # zlib versions can encode identical scan pixels differently.
        with pypdfium2.PdfDocument(checked_in) as original, pypdfium2.PdfDocument(data) as rebuilt:
            assert len(original) == len(rebuilt)
            for index in range(len(original)):
                with closing(original[index]) as old, closing(rebuilt[index]) as new:
                    assert (
                        old.get_textpage().get_text_range() == new.get_textpage().get_text_range()
                    )
                expected = ocr_render.render_page(checked_in, index + 1, 72, 1_000_000)
                actual = ocr_render.render_page(data, index + 1, 72, 1_000_000)
                if name == "unicode" and expected != actual:
                    # Rasterization of the bundled TrueType face varies across platforms.
                    assert expected.startswith(b"P") and actual.startswith(b"P")
                    with Image.open(BytesIO(expected[1:])) as before:
                        with Image.open(BytesIO(actual[1:])) as after:
                            assert before.size == after.size
                            histogram = ImageChops.difference(before, after).histogram()
                    assert sum(value * count for value, count in enumerate(histogram)) <= (
                        0.004 * 255 * sum(histogram)
                    )
                else:
                    assert expected == actual
    _, pdf = load_fixture("blank")
    assert ocr_render.render_page(pdf, 1, 180, 4_000_000) == b"B"


@pytest.mark.parametrize(
    ("args", "data", "expected"),
    [
        (["1", "72", "4000000"], b"SYNTHETIC invalid PDF", b"E"),
        (["0", "72", "4000000"], b"SYNTHETIC invalid page", b"L"),
    ],
)
def test_renderer_protocol_does_not_leak(
    args: list[str], data: bytes, expected: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    input_stream = TextIOWrapper(BytesIO(data))
    raw = BytesIO()
    output_stream = TextIOWrapper(raw)
    monkeypatch.setattr(sys, "stdin", input_stream)
    monkeypatch.setattr(sys, "stdout", output_stream)
    monkeypatch.setattr(sys, "platform", "synthetic-test")
    monkeypatch.setattr(sys, "argv", ["ocr-render", *args])
    ocr_render.main()
    assert raw.getvalue() == expected


def tsv(*lines: str) -> bytes:
    return ("\t".join(ocr_engine._TSV_FIELDS) + "\n" + "\n".join(lines) + "\n").encode()


def test_tsv_preserves_values_geometry_and_unknown_confidence() -> None:
    lines = ocr_engine._lines(
        tsv(
            "5\t1\t1\t1\t1\t1\t10\t20\t20\t10\t98\tFees",
            "5\t1\t1\t1\t1\t2\t40\t22\t40\t11\t10\t-$3.75",
            "4\t1\t1\t1\t2\t0\t0\t0\t0\t0\t-1\t",
            "5\t1\t1\t1\t2\t1\t10\t45\t60\t12\t87\t(£12.30)",
        ),
        3,
        100,
        100,
    )
    assert [block.text for block in lines] == ["Fees -$3.75", "(£12.30)"]
    assert lines[0].source_page.region == BoundingRegion(left=0.1, top=0.2, right=0.8, bottom=0.33)
    assert all(block.source_page.page_number == 3 and block.confidence is None for block in lines)


@pytest.mark.parametrize(
    "output",
    [
        b"synthetic-invalid-tsv",
        b"x" * 1_000_001,
        tsv("5\t1\t1\t1\t1\t1\t-2\t20\t20\t10\t10\tSYNTHETIC"),
        tsv("5\t1\t1\t1\t1\t1\t5\t20\t300\t10\t10\tSYNTHETIC"),
    ],
)
def test_bad_tsv_is_rejected(output: bytes) -> None:
    with pytest.raises(ValueError):
        ocr_engine._lines(output, 1, 100, 100)


@pytest.mark.parametrize(
    ("result", "code"),
    [
        (b"B", OcrStatus.BLANK),
        (b"E", ExtractionErrorCode.OCR_RENDER_FAILED),
        (b"L", ExtractionErrorCode.OCR_RASTER_LIMIT),
        (
            b"P" + ocr_engine._PNG + struct.pack(">II", 9000, 9000),
            ExtractionErrorCode.OCR_RASTER_LIMIT,
        ),
        (
            b"P" + ocr_engine._PNG + struct.pack(">II", 100, 100) + b"x" * 4_100_000,
            ExtractionErrorCode.OCR_RASTER_LIMIT,
        ),
        (subprocess.TimeoutExpired("SYNTHETIC", 1), ExtractionErrorCode.OCR_TIMEOUT),
        (OSError("SYNTHETIC detail"), ExtractionErrorCode.OCR_RENDER_FAILED),
    ],
)
def test_renderer_failures(
    result: bytes | Exception,
    code: OcrStatus | ExtractionErrorCode,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def execute(*args: object) -> bytes:
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(ocr_engine, "_execute", execute)
    assert ocr_engine.render(b"SYNTHETIC", 1, OcrLimits(), 5.0) is code


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        (tsv("5\t1\t1\t1\t1\t1\t10\t20\t20\t10\t98\tSYNTHETIC"), None),
        (tsv(), ExtractionErrorCode.OCR_NO_TEXT),
        (b"malformed TSV", ExtractionErrorCode.OCR_ENGINE_FAILED),
        (subprocess.TimeoutExpired("SYNTHETIC", 1), ExtractionErrorCode.OCR_TIMEOUT),
        (subprocess.CalledProcessError(2, "SYNTHETIC"), ExtractionErrorCode.OCR_ENGINE_FAILED),
    ],
)
def test_engine_boundaries(
    output: bytes | Exception,
    expected: ExtractionErrorCode | None,
    config: OcrConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ocr_engine, "render", lambda *_: (b"PNG", 100, 100))

    def execute(commands: list[str], payload: bytes, deadline: float) -> bytes:
        assert str(config.executable) in commands
        assert payload == b"PNG"
        assert deadline == 5.0
        if isinstance(output, Exception):
            raise output
        return output

    monkeypatch.setattr(ocr_engine, "_execute", execute)
    result = recognize_page(b"SYNTHETIC", 2, config, OcrLimits(), 5.0)
    if expected is not None:
        assert result is expected
    else:
        assert (
            isinstance(result, OcrEvidence) and result.observations[0].source_page.page_number == 2
        )


def test_execution_uses_closed_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BANKINTEL_SYNTHETIC_CANARY", "SYNTHETIC private detail")

    def run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        assert "BANKINTEL_SYNTHETIC_CANARY" not in kwargs["env"]
        assert kwargs["env"]["OMP_THREAD_LIMIT"] == "1"
        assert kwargs["stderr"] == subprocess.DEVNULL
        assert kwargs["timeout"] > 0
        return subprocess.CompletedProcess(args[0], 0, stdout=b"SYNTHETIC")

    monkeypatch.setattr(subprocess, "run", run)
    assert ocr_engine._execute(["synthetic"], b"SYNTHETIC", float("inf")) == b"SYNTHETIC"
    with pytest.raises(subprocess.TimeoutExpired):
        ocr_engine._execute(["synthetic"], b"SYNTHETIC", 0)


def test_merge_prefers_native_and_never_changes_table_values() -> None:
    title = line("SYNTHETIC Original", method=ExtractionMethod.NATIVE)
    table_region = line("stub", top=0.30).source_page
    table = ContentBlock(
        source_page=table_region,
        section_path=("SYNTHETIC",),
        method=ExtractionMethod.NATIVE,
        block_type=BlockType.TABLE,
        table=Table(rows=(("Fees", "-$3.75"),)),
    )
    additional = line("SYNTHETIC appendix", top=0.50)
    recognized = evidence(
        line("  synthetic original  "),
        line("SYNTHETIC misread"),
        line("Fees $3.75", top=0.30),
        additional,
    )
    prior = [title, table]
    added, flags = merge_page(prior, recognized)
    assert added == [additional]
    assert prior == [title, table]
    assert table.table is not None and table.table.rows == (("Fees", "-$3.75"),)
    assert flags == (QualityFlag.OCR_CONFLICT, QualityFlag.LAYOUT_UNCERTAIN)
    assert len(recognized.observations) == 4


def test_live_native_boundary_early_rejection_and_missing_engine() -> None:
    intake, data = load_fixture("clean")
    failed = extract_with_ocr(intake, data + b"synthetic", config=OcrConfig())
    assert failed.errors[0].code is ExtractionErrorCode.INTEGRITY_MISMATCH
    result = extract_with_ocr(intake, data, config=OcrConfig())
    assert result.errors[0].code is ExtractionErrorCode.OCR_ENGINE_UNAVAILABLE
    assert result.pages[0].ocr == OcrEvidence(status=OcrStatus.FAILED)
    assert not result.blocks


@pytest.mark.parametrize("limit", [1, 8])
def test_partial_pdf_keeps_native_and_routes_by_physical_page(
    limit: int,
    config: OcrConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    intake, data = load_fixture("multi")
    native = parse_pdf(data, intake.manifest.version, PdfLimits())
    monkeypatch.setattr(ocr, "extract_pdf", lambda *_, **__: native)
    observed = []

    def recognize(payload: bytes, page: int, *_: object) -> OcrEvidence | ExtractionErrorCode:
        assert payload == data
        observed.append(page)
        return (
            evidence(line("SYNTHETIC raster evidence", page=page))
            if page == 2
            else ExtractionErrorCode.OCR_TIMEOUT
        )

    monkeypatch.setattr(ocr, "recognize_page", recognize)
    result = extract_with_ocr(intake, data, config=config, ocr_limits=OcrLimits(max_pages=limit))
    assert observed == ([2] if limit == 1 else [2, 3])
    assert result.status == "partial"
    assert result.errors[0].page_number == 3
    assert result.errors[0].code is (
        ExtractionErrorCode.OCR_PAGE_LIMIT if limit == 1 else ExtractionErrorCode.OCR_TIMEOUT
    )
    assert [block for block in result.blocks if block.method == ExtractionMethod.NATIVE] == list(
        native.blocks
    )
    assert result.pages[1].ocr is not None
    if limit == 1:
        assert classify(result) is None, "A fixed page budget must not schedule another attempt"
    assert ExtractionResult.model_validate_json(result.model_dump_json()) == result


def test_blank_ocr_and_concurrent_cap(config: OcrConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    intake, data = load_fixture("blank")
    native = parse_pdf(data, intake.manifest.version, PdfLimits())
    monkeypatch.setattr(ocr, "extract_pdf", lambda *_, **__: native)
    monkeypatch.setattr(ocr, "recognize_page", lambda *_: OcrEvidence(status=OcrStatus.BLANK))
    result = extract_with_ocr(intake, data, config=config)
    assert result.errors[0].code is ExtractionErrorCode.NO_CONTENT
    assert result.pages[0].ocr == OcrEvidence(status=OcrStatus.BLANK)
    with ocr._SLOTS, ocr._SLOTS:
        capped = extract_with_ocr(intake, data, config=config)
    assert capped.errors[0].code is ExtractionErrorCode.OCR_SLOT_BUSY


def test_invalid_evidence_rejected() -> None:
    with pytest.raises(ValidationError):
        OcrEvidence(status=OcrStatus.FAILED, observations=(line("SYNTHETIC"),))
    with pytest.raises(ValidationError):
        evidence(line("SYNTHETIC", method=ExtractionMethod.NATIVE))
