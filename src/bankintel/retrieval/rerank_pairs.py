"""Create exact tokenizer pairs and preserve source mappings for every segment."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal, Protocol

from bankintel.embeddings.contracts import Location, TableLocation
from bankintel.retrieval.contracts import Span
from bankintel.retrieval.rendering import render_rows
from bankintel.retrieval.rerank_contracts import (
    Candidate,
    CrossEncoderSpec,
    PairInput,
    PairReference,
    RerankError,
    RerankIssue,
)
from bankintel.retrieval.rerank_runtime import pair_digest
from bankintel.retrieval.search_contracts import SearchQuery, TableEvidence
from bankintel.retrieval.tokens import fitting_prefix

_NUMBER = re.compile(r"(?:\(\s*)?[+−-]?\s*[$£€₹]?\s*\d[\d,./]*(?:\s*%)?(?:\s*\))?")


class PairCounter(Protocol):
    def count_single(self, text: str) -> int: ...
    def count_pair(self, query: str, evidence: str) -> int: ...


@dataclass(frozen=True)
class _Budget:
    counter: PairCounter
    query: str
    limit: int
    method: str = "exact-cross-encoder-pair"
    kind: Literal["exact"] = "exact"

    def count(self, text: str) -> int:
        return self.counter.count_pair(self.query, text)

    def fits(self, value: str) -> bool:
        return self.count(value) <= self.limit


@dataclass(frozen=True)
class _Segment:
    content: str
    text: tuple[Location, ...] = ()
    table: tuple[TableLocation, ...] = ()
    headers: tuple[TableLocation, ...] = ()


def _split(value: str, prefix: str, budget: _Budget) -> Iterator[tuple[int, int, str]]:
    protected = [(m.start(), m.end()) for m in _NUMBER.finditer(value)]
    start = 0
    while start < len(value):
        end = start + fitting_prefix(value, start, prefix, budget.limit, budget)
        if end < len(value):
            spaces = list(re.finditer(r"\s+", value[start:end]))
            if spaces and value[start : start + spaces[-1].end()].strip():
                end = start + spaces[-1].end()
            for left, right in protected:
                if left < end < right:
                    end = left
                    break
        text = prefix + value[start:end]
        if end <= start or not budget.fits(text):
            raise RerankError(RerankIssue.UNSUPPORTED_EVIDENCE)
        yield start, end, text
        start = end


def _table_segments(table: TableEvidence, budget: _Budget) -> Iterator[_Segment]:
    block = table.source.block_index
    row_span, notes = table.parent_rows, table.parent_notes
    original = table.original
    headers = original.rows[: original.header_rows]
    rows = range(row_span.start, row_span.end) if row_span else range(0)
    note_numbers = range(notes.start, notes.end) if notes else range(0)
    first_data_row = row_span.start if row_span is not None else len(headers)
    contextual = range(min(first_data_row, len(headers)))
    context = (
        "Headers\n" + render_rows(tuple(headers[i] for i in contextual)) + "\n"
        if contextual
        else ""
    )
    table_maps = tuple(TableLocation(block_index=block, row=i) for i in rows)
    note_maps = tuple(TableLocation(block_index=block, note=i) for i in note_numbers)
    header_maps = tuple(TableLocation(block_index=block, row=i) for i in contextual)
    complete = context + render_rows(tuple(original.rows[i] for i in rows))
    if note_numbers:
        complete += "\nNotes\n" + "\n".join(original.footnotes[i] for i in note_numbers)
    if complete and budget.fits(complete):
        yield _Segment(complete, table=table_maps + note_maps, headers=header_maps)
        return
    for i in rows:
        earlier = headers[:i]
        header_context = "Headers\n" + render_rows(earlier) + "\n" if earlier else ""
        row = original.rows[i]
        row_text = f"Row {i + 1}\n" + render_rows((row,))
        if budget.fits(header_context + row_text):
            yield _Segment(
                header_context + row_text,
                table=(TableLocation(block_index=block, row=i),),
                headers=tuple(TableLocation(block_index=block, row=h) for h in range(len(earlier))),
            )
            continue
        for column, cell in enumerate(row):
            labels = " / ".join(head[column] for head in earlier)
            prefix = f"Row {i + 1}, column {column + 1}\n" + (
                f"Headers: {labels}\n" if earlier else ""
            )
            cell_location = TableLocation(block_index=block, row=i, column=column)
            column_headers = tuple(
                TableLocation(block_index=block, row=h, column=column) for h in range(len(earlier))
            )
            if budget.fits(prefix + cell):
                yield _Segment(prefix + cell, table=(cell_location,), headers=column_headers)
            else:
                for start, end, value in _split(cell, prefix, budget):
                    loc = cell_location.model_copy(update={"cell_span": Span(start=start, end=end)})
                    yield _Segment(value, table=(loc,), headers=column_headers)
    for i in note_numbers:
        for start, end, text in _split(original.footnotes[i], f"Table note {i + 1}\n", budget):
            mapping = TableLocation(block_index=block, note=i, cell_span=Span(start=start, end=end))
            yield _Segment(text, table=(mapping,))


def _segments(candidate: Candidate, budget: _Budget) -> Iterator[_Segment]:
    evidence = candidate.evidence
    if evidence.table is not None:
        yield from _table_segments(evidence.table, budget)
        return
    combined = "\n\n".join(item.text for item in evidence.text)
    if budget.fits(combined):
        yield _Segment(
            combined,
            text=tuple(
                Location(fragment_index=i, span=item.span) for i, item in enumerate(evidence.text)
            ),
        )
        return
    for i, fragment in enumerate(evidence.text):
        for start, end, text in _split(fragment.text, "", budget):
            location = Location(
                fragment_index=i,
                span=Span(start=fragment.span.start + start, end=fragment.span.start + end),
            )
            yield _Segment(text, text=(location,))


def prepare_pairs(
    query: SearchQuery,
    candidates: tuple[Candidate, ...],
    model: CrossEncoderSpec,
    tokenizer: PairCounter,
    *,
    pair_budget: int,
) -> tuple[PairInput, ...]:
    if not candidates:
        return ()
    q_tokens = tokenizer.count_single(query.text)
    budget = _Budget(tokenizer, query.text, model.pair_limit)
    if not q_tokens or budget.count("") >= model.pair_limit:
        raise RerankError(RerankIssue.PAIR_LIMIT)
    pairs: list[PairInput] = []
    for candidate in candidates:
        section = candidate.evidence.section_path
        context = "Section: " + " / ".join(section) + "\n\n" if section else ""
        for seq, piece in enumerate(_segments(candidate, budget)):
            if seq >= 32 or len(pairs) >= pair_budget:
                raise RerankError(RerankIssue.PAIR_LIMIT)
            with_context = bool(context) and budget.fits(context + piece.content)
            evidence = context + piece.content if with_context else piece.content
            count = budget.count(evidence)
            evidence_tokens = tokenizer.count_single(evidence)
            if (
                count > model.pair_limit
                or evidence_tokens < 1
                or count - q_tokens - evidence_tokens != 3
            ):
                raise RerankError(RerankIssue.UNSUPPORTED_EVIDENCE)
            reference = PairReference(
                parent_chunk_id=candidate.parent_chunk_id,
                sequence=seq,
                model_id=model.model_id,
                input_sha256=pair_digest(query.text, evidence),
                query_tokens=q_tokens,
                evidence_tokens=evidence_tokens,
                special_tokens=3,
                token_count=count,
                original_text=piece.text,
                table=piece.table,
                contextual_headers=piece.headers,
                section_context=with_context,
            )
            pairs.append(PairInput(query=query.text, evidence=evidence, reference=reference))
    return tuple(pairs)
