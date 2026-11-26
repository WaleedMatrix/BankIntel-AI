"""Evaluate offline synthetic gold annotations or compare isolated parser baselines."""

import argparse
import hashlib
import importlib
import json
import statistics
import tracemalloc
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from difflib import SequenceMatcher
from functools import partial
from io import BytesIO
from pathlib import Path
from time import perf_counter, process_time
from typing import Any, TypeVar

from pydantic import Field

from bankintel.documents.extraction import BlockType, ExtractionResult, Table
from bankintel.documents.identity import Contract, DocumentIdentity, DocumentVersionIdentity
from bankintel.documents.manifest import IngestionManifest, SourceEntry, SourceKind
from bankintel.documents.pdf import PdfLimits, extract_pdf
from bankintel.documents.validation import AcceptedInput, evaluate_manifest

ROOT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "pdf"
SOURCE = SourceEntry(
    source_id="synthetic-task202",
    kind=SourceKind.SYNTHETIC,
    institution="SYNTHETIC BankIntel Training Bank",
)


class ExpectedBlock(Contract):
    page: int
    type: BlockType
    section_path: tuple[str, ...]
    text: str | None = None
    table: Table | None = None
    flags: tuple[str, ...] = ()


class Case(Contract):
    name: str
    category: str
    fixture: str | None = None
    status: str
    pages: tuple[str, ...] = ()
    errors: tuple[tuple[str, int | None], ...] = ()
    ocr: tuple[int, ...] = ()
    printed_labels: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()
    limits: PdfLimits = Field(default_factory=PdfLimits)
    blocks: tuple[ExpectedBlock, ...]


class Annotations(Contract):
    label: str
    cases: tuple[Case, ...]


def annotations() -> tuple[Case, ...]:
    return Annotations.model_validate_json((ROOT / "annotations.json").read_bytes()).cases


def load_fixture(case: Case) -> tuple[AcceptedInput, bytes]:
    filename = f"synthetic-{case.fixture or case.name}.pdf"
    content = (ROOT / filename).read_bytes()
    document = DocumentIdentity(source_id=SOURCE.source_id, document_key=case.name)
    version = DocumentVersionIdentity(document=document, version_key="fixture")
    date = {"state": "not_applicable"}
    manifest = IngestionManifest.model_validate_json(
        json.dumps(
            {
                "schema_version": 1,
                "version": version.model_dump(mode="json"),
                "title": f"SYNTHETIC {case.name}",
                "institution": SOURCE.institution,
                "provenance": {
                    "kind": "synthetic",
                    "generator": "task202-fixtures",
                    "generator_version": "1",
                    "created_at": "2026-11-27T00:00:00Z",
                },
                "access": "internal",
                "rights": {"status": "not_applicable"},
                "dates": {"published": date, "effective_from": date, "effective_until": date},
                "lifecycle": "active",
                "relative_path": filename,
                "media_type": "application/pdf",
                "content_sha256": hashlib.sha256(content).hexdigest(),
            }
        )
    )
    outcome = evaluate_manifest(
        manifest.model_dump_json().encode("utf-8"), ROOT, {SOURCE.source_id: SOURCE}, {}
    )
    if not isinstance(outcome, AcceptedInput):
        raise RuntimeError(f"Synthetic fixture failed intake: {case.name}")
    return outcome, content


def _normal(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def _payload(text: str | None, table: Table | None) -> str:
    return _normal(text or "") if table is None else _normal(" ".join(sum(table.rows, ())))


def _distance(expected: str, actual: str) -> int:
    # Wagner-Fischer Levenshtein distance. The synthetic references are small.
    row = list(range(len(actual) + 1))
    for i, reference in enumerate(expected, 1):
        next_row = [i]
        for j, candidate in enumerate(actual, 1):
            next_row.append(
                min(row[j] + 1, next_row[j - 1] + 1, row[j - 1] + (reference != candidate))
            )
        row = next_row
    return row[-1]


Value = TypeVar("Value")


def _measure(action: Callable[[], Value], repeats: int) -> tuple[Value, float, float]:
    samples = []
    cpu_samples = []
    value = None
    for _ in range(repeats):
        start = perf_counter()
        cpu = process_time()
        value = action()
        cpu_samples.append((process_time() - cpu) * 1000)
        samples.append((perf_counter() - start) * 1000)
    assert value is not None
    return value, round(statistics.median(samples), 3), round(statistics.median(cpu_samples), 3)


def _python_peak(action: Callable[[], object]) -> int:
    tracemalloc.start()
    try:
        action()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def _texts(expected: Sequence[ExpectedBlock]) -> str:
    return _normal(" ".join(_payload(block.text, block.table) for block in expected))


def _table_cells(tables: Sequence[tuple[int, Table]]) -> Counter[tuple[int, int, int, int, str]]:
    return Counter(
        (page, index, row, col, value)
        for index, (page, table) in enumerate(tables)
        for row, cells in enumerate(table.rows)
        for col, value in enumerate(cells)
    )


def _scores(case: Case, result: ExtractionResult) -> dict[str, int]:
    gold = case.blocks
    actual = result.blocks
    expected_keys = [(block.type.value, _payload(block.text, block.table)) for block in gold]
    actual_keys = [(block.block_type.value, _payload(block.text, block.table)) for block in actual]
    alignment = [
        (gold[match.a + i], actual[match.b + i])
        for match in SequenceMatcher(
            a=expected_keys, b=actual_keys, autojunk=False
        ).get_matching_blocks()
        for i in range(match.size)
    ]
    ref_text = _texts(gold)
    output_text = _normal(" ".join(key[1] for key in actual_keys))
    ref_words = Counter(ref_text.split())
    out_words = Counter(output_text.split())
    gold_tables = [(block.page, block.table) for block in gold if block.table is not None]
    actual_tables = [
        (block.source_page.page_number, block.table) for block in actual if block.table is not None
    ]
    gold_cells = _table_cells(gold_tables)
    output_cells = _table_cells(actual_tables)
    expected_ocr = set(case.ocr)
    actual_ocr = {page.page_number for page in result.pages if page.ocr_required}
    return {
        "char_edits": _distance(ref_text, output_text),
        "ref_chars": len(ref_text),
        "words_found": sum((ref_words & out_words).values()),
        "ref_words": sum(ref_words.values()),
        "order_matched": len(alignment),
        "ref_blocks": len(gold),
        "observed_blocks": len(actual),
        "page_matched": sum(
            expected.page == observed.source_page.page_number for expected, observed in alignment
        ),
        "section_matched": sum(
            expected.section_path == observed.section_path for expected, observed in alignment
        ),
        "page_status_matched": sum(
            a == b.content for a, b in zip(case.pages, result.pages, strict=False)
        ),
        "ref_pages": len(case.pages),
        "table_cells_matched": sum((gold_cells & output_cells).values()),
        "ref_table_cells": sum(gold_cells.values()),
        "observed_table_cells": sum(output_cells.values()),
        "tables_matched": sum(
            ref == out for ref, out in zip(gold_tables, actual_tables, strict=False)
        ),
        "ref_tables": len(gold_tables),
        "ocr_tp": len(expected_ocr & actual_ocr),
        "ocr_fp": len(actual_ocr - expected_ocr),
        "ocr_fn": len(expected_ocr - actual_ocr),
        "outcome_matched": int(
            result.status == case.status
            and tuple((error.code.value, error.page_number) for error in result.errors)
            == case.errors
            and tuple(page.content.value for page in result.pages) == case.pages
            and tuple(flag.value for flag in result.quality_flags) == case.flags
            and (
                not case.printed_labels
                or tuple(p.printed_label for p in result.pages) == case.printed_labels
            )
        ),
        "cases": 1,
    }


def evaluate(repeats: int) -> dict[str, Any]:
    from bankintel.documents.pdf_worker import parse_pdf

    overall: Counter[str] = Counter()
    categories: dict[str, Counter[str]] = defaultdict(Counter)
    cases = []
    for case in annotations():
        intake, raw = load_fixture(case)
        result, elapsed, _ = _measure(
            partial(extract_pdf, intake, raw, limits=case.limits), repeats
        )
        parse = partial(parse_pdf, raw, intake.manifest.version, case.limits)
        peak = _python_peak(parse) if len(raw) <= case.limits.max_bytes else None
        scores = _scores(case, result)
        scores["version_matched"] = int(result.version == intake.manifest.version)
        categories[case.category].update(scores)
        overall.update(scores)
        cases.append(
            {
                "case": case.name,
                "category": case.category,
                "status": result.status.value,
                "errors": [error.code.value for error in result.errors],
                "ocr_pages": [page.page_number for page in result.pages if page.ocr_required],
                "median_ms": elapsed,
                "parser_python_peak_bytes": peak,
                "scores": scores,
            }
        )
    return {"cases": cases, "categories": categories, "overall": overall, "repeats": repeats}


def _candidate_pages(engine: str, data: bytes) -> tuple[list[str], int | None, int | None]:
    if engine == "pypdf":
        reader = importlib.import_module("pypdf").PdfReader(BytesIO(data), strict=True)
        return [page.extract_text(extraction_mode="layout") for page in reader.pages], None, None
    module = importlib.import_module("pdfplumber")
    with module.open(BytesIO(data)) as pdf:
        return (
            [page.extract_text() for page in pdf.pages],
            sum(len(page.chars) for page in pdf.pages),
            sum(len(page.find_tables()) for page in pdf.pages),
        )


def compare(engine: str, repeats: int) -> list[dict[str, Any]]:
    rows = []
    for case in annotations():
        if case.name not in {
            "circular",
            "policy",
            "statement",
            "columns",
            "mixed",
            "scan",
            "blank",
        }:
            continue
        raw = (ROOT / f"synthetic-{case.name}.pdf").read_bytes()
        action = partial(_candidate_pages, engine, raw)
        (pages, glyphs, tables), millis, cpu_millis = _measure(action, repeats)
        actual = _normal(" ".join(pages))
        gold = _texts(case.blocks)
        rows.append(
            {
                "case": case.name,
                "engine": engine,
                "char_edits": _distance(gold, actual),
                "ref_chars": len(gold),
                "pages": len(pages),
                "glyph_regions": glyphs,
                "tables": tables,
                "median_ms": millis,
                "median_cpu_ms": cpu_millis,
                "parser_python_peak_bytes": _python_peak(action),
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", choices=("pypdf", "pdfplumber"))
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path)
    options = parser.parse_args()
    if options.repeats < 1:
        parser.error("--repeats must be positive")
    result = (
        compare(options.candidate, options.repeats)
        if options.candidate
        else evaluate(options.repeats)
    )
    report = json.dumps(result, indent=2, ensure_ascii=True) + "\n"
    if options.output:
        options.output.write_text(report, encoding="utf-8")
    else:
        print(report, end="")


if __name__ == "__main__":
    main()
