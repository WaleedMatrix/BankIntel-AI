"""Run the synthetic OCR benchmark or compare both command-line engines on the same rasters."""

import argparse
import hashlib
import json
import shutil
import statistics
import subprocess
import tempfile
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from time import monotonic, perf_counter
from typing import Any

from PIL import Image

from bankintel.documents.extraction import ExtractionMethod, OcrStatus
from bankintel.documents.identity import Contract, DocumentIdentity, DocumentVersionIdentity
from bankintel.documents.manifest import IngestionManifest, SourceEntry, SourceKind
from bankintel.documents.ocr import extract_with_ocr
from bankintel.documents.ocr_engine import OcrConfig, OcrLimits, render
from bankintel.documents.pdf import extract_pdf
from bankintel.documents.validation import AcceptedInput, evaluate_manifest

ROOT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "ocr"
_SOURCE = SourceEntry(
    source_id="synthetic-ocr", kind=SourceKind.SYNTHETIC, institution="SYNTHETIC Training Office"
)
Metric = dict[str, int]


class Fixture(Contract):
    pages: int
    category: str
    lines: dict[str, tuple[str, ...]]
    values: tuple[str, ...] = ()


class Gold(Contract):
    label: str
    cases: dict[str, Fixture]


def gold() -> dict[str, Fixture]:
    return Gold.model_validate_json((ROOT / "annotations.json").read_bytes()).cases


def load_fixture(name: str) -> tuple[AcceptedInput, bytes]:
    file = ROOT / f"synthetic-{name}.pdf"
    content = file.read_bytes()
    version = DocumentVersionIdentity(
        document=DocumentIdentity(source_id=_SOURCE.source_id, document_key=name),
        version_key="fixture",
    )
    date = {"state": "not_applicable"}
    manifest = IngestionManifest.model_validate_json(
        json.dumps(
            {
                "schema_version": 1,
                "version": version.model_dump(mode="json"),
                "title": f"SYNTHETIC {name}",
                "institution": _SOURCE.institution,
                "provenance": {
                    "kind": "synthetic",
                    "generator": "task203",
                    "generator_version": "1",
                    "created_at": "2026-11-27T00:00:00Z",
                },
                "access": "internal",
                "rights": {"status": "not_applicable"},
                "dates": {"published": date, "effective_from": date, "effective_until": date},
                "lifecycle": "active",
                "relative_path": file.name,
                "media_type": "application/pdf",
                "content_sha256": hashlib.sha256(content).hexdigest(),
            }
        )
    )
    intake = evaluate_manifest(
        manifest.model_dump_json().encode(), ROOT, {_SOURCE.source_id: _SOURCE}, {}
    )
    if not isinstance(intake, AcceptedInput):
        raise RuntimeError("Synthetic fixture did not pass intake")
    return intake, content


def _normal(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def _distance(reference: Sequence[str], prediction: Sequence[str]) -> int:
    row = list(range(len(prediction) + 1))
    for i, gold_item in enumerate(reference, 1):
        next_row = [i]
        for j, observed in enumerate(prediction, 1):
            next_row.append(
                min(row[j] + 1, next_row[j - 1] + 1, row[j - 1] + (gold_item != observed))
            )
        row = next_row
    return row[-1]


def _text_scores(reference: tuple[str, ...], observed: tuple[str, ...]) -> Metric:
    expected = _normal(" ".join(reference))
    actual = _normal(" ".join(observed))
    return {
        "char_edits": _distance(expected, actual),
        "chars": len(expected),
        "word_edits": _distance(expected.split(), actual.split()),
        "words": len(expected.split()),
        "exact": int(expected == actual),
        "text_pages": 1,
        "order_matches": sum(
            _normal(a) == _normal(b) for a, b in zip(reference, observed, strict=False)
        ),
        "reference_lines": len(reference),
    }


def evaluate(config: OcrConfig, repeats: int) -> dict[str, Any]:
    categories: dict[str, Counter[str]] = {}
    overall: Counter[str] = Counter()
    fixtures = []
    for name, fixture in gold().items():
        intake, content = load_fixture(name)
        native = extract_pdf(intake, content)
        durations = []
        for _ in range(repeats):
            started = perf_counter()
            result = extract_with_ocr(intake, content, config=config)
            durations.append((perf_counter() - started) * 1000)
        score: Counter[str] = Counter()
        expected_pages = {int(number) for number in fixture.lines}
        observed_pages = {page.page_number for page in result.pages if page.ocr_required}
        score.update(
            route_tp=len(expected_pages & observed_pages),
            route_fp=len(observed_pages - expected_pages),
            route_fn=len(expected_pages - observed_pages),
            route_tn=fixture.pages - len(expected_pages | observed_pages),
        )
        observed_native = tuple(
            block for block in result.blocks if block.method == ExtractionMethod.NATIVE
        )
        score.update(
            native_matches=sum(block in observed_native for block in native.blocks),
            native_blocks=len(native.blocks),
        )
        for number, reference in fixture.lines.items():
            index = int(number)
            evidence = result.pages[index - 1].ocr if index <= len(result.pages) else None
            lines = evidence.observations if evidence is not None else ()
            prediction = tuple(block.text or "" for block in lines)
            if reference:
                score.update(_text_scores(reference, prediction))
                score.update(
                    recognized=int(
                        evidence is not None and evidence.status == OcrStatus.RECOGNIZED
                    ),
                    recognition_pages=1,
                )
            else:
                score.update(
                    blank_matches=int(evidence is not None and evidence.status == OcrStatus.BLANK),
                    blank_pages=1,
                )
            score.update(
                page_matches=sum(block.source_page.page_number == index for block in lines),
                identified_blocks=len(lines),
                region_matches=sum(
                    block.source_page.region is not None
                    and 0.04 <= block.source_page.region.left < 0.35
                    and block.source_page.region.bottom <= 0.55
                    for block in lines
                ),
                region_blocks=len(lines),
            )
        tokens = [
            token
            for block in result.blocks
            if block.method == ExtractionMethod.OCR
            for token in (block.text or "").split()
        ]
        score.update(
            values_found=sum(value in tokens for value in fixture.values),
            reference_values=len(fixture.values),
        )
        all_blocks = [
            (block.source_page.page_number, _normal(block.text or "").lower())
            for block in result.blocks
            if block.text
        ]
        score.update(
            duplicate_blocks=len(all_blocks) - len(set(all_blocks)), text_blocks=len(all_blocks)
        )
        categories.setdefault(fixture.category, Counter()).update(score)
        overall.update(score)
        fixtures.append(
            {
                "fixture": name,
                "category": fixture.category,
                "scores": dict(score),
                "status": result.status.value,
                "codes": [error.code.value for error in result.errors],
                "median_ms": round(statistics.median(durations), 2),
            }
        )
    return {
        "fixtures": fixtures,
        "categories": categories,
        "overall": overall,
        "failures": _failure_cases(config),
    }


def _failure_cases(config: OcrConfig) -> dict[str, str]:
    intake, content = load_fixture("clean")
    scenarios = {
        "missing_engine": (replace(config, executable=None), OcrLimits(), "ocr_engine_unavailable"),
        "missing_language": (
            replace(config, tessdata=None),
            OcrLimits(),
            "ocr_language_unavailable",
        ),
        "unsupported_language": (
            replace(config, language="urd"),
            OcrLimits(),
            "ocr_language_unavailable",
        ),
        "pixel_limit": (config, OcrLimits(max_pixels=50), "ocr_raster_limit"),
        "timeout": (config, OcrLimits(page_seconds=0.001), "ocr_timeout"),
    }
    failures = {}
    for label, (settings, limits, expected) in scenarios.items():
        result = extract_with_ocr(intake, content, config=settings, ocr_limits=limits)
        observed = result.errors[0].code.value if result.errors else result.status.value
        failures[label] = observed
        if observed != expected:
            raise RuntimeError(f"Synthetic disposition mismatch for {label}")
    return failures


def _timed_engine(
    command: list[str], data: bytes
) -> tuple[tuple[str, ...], float, int | None, float | None]:
    timer = shutil.which("time")
    env = {"OMP_THREAD_LIMIT": "1", "LC_ALL": "C.UTF-8"}
    with tempfile.TemporaryDirectory() as tmp:
        measure = Path(tmp) / "rss"
        args = [timer, "-f", "%M %U %S", "-o", str(measure), *command] if timer else command
        start = perf_counter()
        result = subprocess.run(
            args,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=15,
            check=True,
            env=env,
        )
        elapsed = (perf_counter() - start) * 1000
        performance = measure.read_text().split() if measure.exists() else []
        rss = int(performance[0]) if performance else None
        cpu_ms = (float(performance[1]) + float(performance[2])) * 1000 if performance else None
    return tuple(result.stdout.decode("utf-8").splitlines()), elapsed, rss, cpu_ms


def compare(config: OcrConfig, ocrad: Path) -> list[dict[str, Any]]:
    rows = []
    limits = OcrLimits()
    for name, fixture in gold().items():
        _, content = load_fixture(name)
        for page, reference in fixture.lines.items():
            if not reference:
                continue
            bitmap = render(content, int(page), limits, monotonic() + 12)
            if not isinstance(bitmap, tuple):
                raise RuntimeError("Expected a rendered synthetic comparison page")
            png, _, _ = bitmap
            stream = BytesIO()
            with Image.open(BytesIO(png)) as image:
                image.save(stream, format="PPM")
            commands = (
                (
                    "tesseract",
                    [
                        str(config.executable),
                        "stdin",
                        "stdout",
                        "--tessdata-dir",
                        str(config.tessdata),
                        "-l",
                        "eng",
                        "--dpi",
                        str(limits.dpi),
                        "--psm",
                        "6",
                    ],
                    png,
                ),
                ("ocrad", [str(ocrad), "--format=utf8", "-"], stream.getvalue()),
            )
            for engine, command, data in commands:
                prediction, elapsed, rss, cpu_ms = _timed_engine(command, data)
                rows.append(
                    {
                        "fixture": name,
                        "page": int(page),
                        "engine": engine,
                        **_text_scores(reference, prediction),
                        "recognized": bool(_normal(" ".join(prediction))),
                        "elapsed_ms": round(elapsed, 2),
                        "peak_rss_kib": rss,
                        "cpu_ms": cpu_ms,
                    }
                )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--compare-ocrad", type=Path)
    parser.add_argument("--require-engine", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    config = OcrConfig.from_environment()
    if issue := config.availability_issue():
        parser.exit(1, f"OCR prerequisite failed: {issue.value}\n")
    if args.compare_ocrad:
        result: Any = compare(config, args.compare_ocrad.resolve())
    else:
        result = evaluate(config, args.repeats)
        if args.require_engine:
            clean = result["fixtures"][0]["scores"]
            totals = result["overall"]
            if (
                clean["exact"] != 1
                or totals["route_fp"]
                or totals["route_fn"]
                or totals["recognized"] != totals["recognition_pages"]
                or totals["blank_matches"] != totals["blank_pages"]
                or totals["native_matches"] != totals["native_blocks"]
                or totals["duplicate_blocks"]
                or totals["values_found"] != totals["reference_values"]
            ):
                print(json.dumps(result, ensure_ascii=True))
                parser.exit(1, "Required synthetic OCR gates failed\n")
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
