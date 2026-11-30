"""Compare offline chunking strategies on independent synthetic evidence spans."""

import argparse
import json
import statistics
import tracemalloc
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.contracts import (
    ChunkingConfiguration,
    ChunkNotice,
    ChunkSet,
    SourceReference,
    Span,
    Strategy,
)
from bankintel.retrieval.evidence import EvidenceRejected, prepare_snapshot
from scripts.chunking_fixtures import Fixture, GoldBlock, corpus


@dataclass(frozen=True)
class Measurement:
    sizes: tuple[int, ...]
    counts: dict[str, int]
    build_ms: float = 0
    traced_peak_bytes: int = 0

    def report(self) -> dict[str, object]:
        counts = self.counts
        characters = counts.get("emitted_original_characters", 0)
        rendered = counts.get("rendered_characters", 0)
        return {
            "chunks": len(self.sizes),
            "mean_tokens": statistics.mean(self.sizes) if self.sizes else 0,
            "median_tokens": statistics.median(self.sizes) if self.sizes else 0,
            "max_tokens": max(self.sizes, default=0),
            "duplicate_source_ratio": (
                (characters - counts.get("covered_characters", 0)) / characters
                if characters
                else None
            ),
            "added_context_ratio": counts.get("added_context_characters", 0) / rendered
            if rendered
            else None,
            "build_ms": self.build_ms,
            "traced_peak_bytes": self.traced_peak_bytes,
            **counts,
        }


def _matches(source: SourceReference, block: GoldBlock) -> bool:
    return (
        source.page.page_number == block.page
        and source.block_type == block.kind
        and source.section_path == block.section
        and source.method == block.method
    )


def _score(case: Fixture, chunks: ChunkSet) -> dict[str, int]:
    manifest = case.record.manifest
    scope = chunks.payload.scope
    counts: Counter[str] = Counter(
        expected_characters=sum(len(block.text or "") for block in case.original),
        expected_requirements=len(case.required_spans),
        eligibility_violations=int(
            case.expected_issue is not None
            or scope.version != manifest.version
            or scope.extraction_run_id != case.attempt.run_id
            or scope.access != manifest.access
            or scope.dates != manifest.dates
            or scope.as_of != case.selection.as_of
            or scope.provenance != manifest.provenance
            or scope.redistribution != manifest.rights
            or scope.extraction_status != case.attempt.result.status
            or scope.extraction_errors != case.attempt.result.errors
            or scope.review_confirmed != case.selection.review_confirmed
        ),
        expected_rows=0,
        matched_rows=0,
        expected_cells=0,
        matched_cells=0,
        expected_notes=0,
        matched_notes=0,
        checked_references=0,
        matched_references=0,
        added_context_characters=0,
        rendered_characters=0,
        emitted_original_characters=0,
        budget_violations=0,
        flagged_oversized=0,
        excluded_tables=len(chunks.payload.excluded_tables),
        repeated_header_omissions=0,
    )
    original_tables = {
        index: block.table for index, block in enumerate(case.original) if block.table is not None
    }
    for gold_table in original_tables.values():
        if case.tables_allowed:
            counts["expected_rows"] += len(gold_table.rows)
            counts["expected_cells"] += sum(len(row) for row in gold_table.rows)
            counts["expected_notes"] += len(gold_table.footnotes)
    expected_exclusions = set() if case.tables_allowed else set(original_tables)
    if {
        entry.source.block_index for entry in chunks.payload.excluded_tables
    } != expected_exclusions:
        counts["eligibility_violations"] += 1

    coverage: dict[int, set[int]] = defaultdict(set)
    source_windows: list[dict[int, Span]] = []
    representations: set[str] = set()
    sizes: list[int] = []
    for chunk in chunks.payload.chunks:
        payload = chunk.payload
        table = payload.table
        sizes.append(payload.token_count)
        representations.add(payload.retrieval_text)
        counts["rendered_characters"] += len(payload.retrieval_text)
        counts["added_context_characters"] += len(payload.context_prefix)
        counts["budget_violations"] += payload.token_count > payload.configuration.max_tokens
        counts["flagged_oversized"] += ChunkNotice.OVERSIZED_TABLE_COMPONENT in payload.notices
        counts["repeated_header_omissions"] += (
            ChunkNotice.REPEATED_HEADERS_OMITTED in payload.notices
        )
        window = {}
        for fragment in payload.text:
            index = fragment.source.block_index
            gold = case.original[index]
            span = fragment.span
            counts["checked_references"] += 1
            counts["emitted_original_characters"] += len(fragment.text)
            if gold.text is not None and gold.text[span.start : span.end] == fragment.text:
                coverage[index].update(range(span.start, span.end))
                window[index] = span
                counts["matched_references"] += _matches(fragment.source, gold)
        if window:
            source_windows.append(window)

        if table is not None:
            counts["checked_references"] += 1
            index = table.source.block_index
            expected = original_tables.get(index)
            if expected is None or not case.tables_allowed:
                counts["eligibility_violations"] += 1
                continue
            start = table.row_span.start if table.row_span else 0
            for offset, row in enumerate(table.rows, start):
                gold_row = expected.rows[offset]
                counts["matched_rows"] += row == gold_row
                counts["matched_cells"] += sum(
                    cell == gold_cell for cell, gold_cell in zip(row, gold_row, strict=True)
                )
            notes_start = table.note_span.start if table.note_span else 0
            notes_match = (
                table.footnotes
                == expected.footnotes[notes_start : notes_start + len(table.footnotes)]
            )
            if notes_match:
                counts["matched_notes"] += len(table.footnotes)
            counts["matched_references"] += (
                _matches(table.source, case.original[index])
                and table.header_rows == expected.header_rows
                and table.rows == expected.rows[start : start + len(table.rows)]
                and notes_match
            )

    transitions = {
        index
        for index, (left, right) in enumerate(
            zip(case.original[:-1], case.original[1:], strict=True)
        )
        if left.text is not None and right.text is not None and left.section != right.section
    }
    crossed = {
        index
        for window in source_windows
        for index in transitions
        if index in window and index + 1 in window
    }
    counts["covered_characters"] = sum(len(offsets) for offsets in coverage.values())
    counts["expected_section_transitions"] = len(transitions)
    counts["preserved_section_transitions"] = len(transitions - crossed)
    counts["preserved_requirements"] = sum(
        any(
            all(
                span.block in window
                and window[span.block].start <= span.start
                and window[span.block].end >= span.end
                for span in requirement
            )
            for window in source_windows
        )
        for requirement in case.required_spans
    )
    counts["identical_representations"] = len(sizes) - len(representations)
    return dict(counts)


def _measure(case: Fixture, configuration: ChunkingConfiguration, repeats: int) -> Measurement:
    try:
        evidence = prepare_snapshot(case.record, case.attempt, case.selection, successors=())
    except EvidenceRejected as error:
        return Measurement(
            (),
            {
                "eligibility_checks": 1,
                "eligibility_violations": int(error.issue != case.expected_issue),
                "rejected_inputs": 1,
            },
        )

    result = build_chunks(evidence, configuration)
    timings = []
    for _ in range(repeats):
        before = perf_counter()
        repeat = build_chunks(evidence, configuration)
        timings.append((perf_counter() - before) * 1000)
        if repeat != result:
            raise RuntimeError(f"Chunk output was non-deterministic for {case.name}")
    tracemalloc.start()
    try:
        build_chunks(evidence, configuration)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    counts = _score(case, result)
    counts["eligibility_checks"] = 1
    counts["rejected_inputs"] = 0
    return Measurement(
        tuple(chunk.payload.token_count for chunk in result.payload.chunks),
        counts,
        statistics.median(timings),
        peak,
    )


def evaluate(repeats: int) -> dict[str, object]:
    cases = corpus()
    output: dict[str, object] = {}
    for strategy in Strategy:
        configuration = ChunkingConfiguration(strategy=strategy)
        measured = {case.name: _measure(case, configuration, repeats) for case in cases}
        counts: Counter[str] = Counter()
        for item in measured.values():
            counts.update(item.counts)
        aggregate = Measurement(
            tuple(size for item in measured.values() for size in item.sizes),
            dict(counts),
            sum(item.build_ms for item in measured.values()),
            max(item.traced_peak_bytes for item in measured.values()),
        )
        output[strategy] = {
            "configuration": configuration.model_dump(mode="json"),
            "aggregate": aggregate.report(),
            "fixtures": {name: item.report() for name, item in measured.items()},
        }
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    report = json.dumps(evaluate(args.repeats), indent=2, sort_keys=True)
    if args.output is not None:
        args.output.write_text(report + "\n", encoding="utf-8")
    else:
        print(report)


if __name__ == "__main__":
    main()
