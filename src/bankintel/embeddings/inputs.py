"""Build bounded model inputs while keeping authoritative chunks and offsets intact."""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from bankintel.embeddings.contracts import (
    EmbeddingError,
    EmbeddingIssue,
    Location,
    ModelInput,
    ModelSpec,
    TableLocation,
)
from bankintel.retrieval.contracts import Chunk, ChunkNotice, ChunkSet, Span, TableFragment
from bankintel.retrieval.rendering import render_rows
from bankintel.retrieval.tokens import TokenCounter, fitting_prefix

_ROLE = Literal["query", "passage"]
_WHITESPACE = re.compile(r"\s+")
_NUMERIC = re.compile(r"[\d,.()−+%\-$£€₹₨/]+")


@dataclass(frozen=True)
class ModelTokenCounter:
    """Bridge to the Task 301 interface, accounting for a role prefix and special tokens."""

    tokenizer: TokenCounter
    model: ModelSpec
    role: _ROLE

    @property
    def kind(self) -> Literal["exact"]:
        return "exact"

    @property
    def method(self) -> str:
        return f"{self.role}-{self.model.model_id[:20]}-{self.tokenizer.method[:38]}"

    def count(self, text: str) -> int:
        prefix = self.model.query_prefix if self.role == "query" else self.model.passage_prefix
        return self.tokenizer.count(prefix + text) if text else 0


def query_input(model: ModelSpec, counter: TokenCounter, text: str) -> ModelInput:
    if not text.strip():
        raise EmbeddingError(EmbeddingIssue.INVALID_INPUT)
    rendered = model.query_prefix + text
    tokens = counter.count(rendered)
    if tokens > model.input_limit:
        raise EmbeddingError(EmbeddingIssue.INPUT_LIMIT)
    return ModelInput(
        model_id=model.model_id,
        parent_chunk_id=None,
        sequence=0,
        kind="query",
        text=rendered,
        tokens=tokens,
    )


def _spans(
    source: str, prefix: str, limit: int, counter: TokenCounter
) -> Iterator[tuple[Span, str]]:
    start = 0
    while start < len(source):
        end = start + fitting_prefix(source, start, prefix, limit, counter)
        if end < len(source):
            window = source[start:end]
            matches = list(_WHITESPACE.finditer(window))
            if matches:
                boundary = start + matches[-1].end()
                if counter.count(prefix + source[start:boundary]) <= limit:
                    end = boundary
            elif _NUMERIC.fullmatch(
                source[start:].split(maxsplit=1)[0] if source[start:].strip() else ""
            ):
                raise EmbeddingError(EmbeddingIssue.INPUT_LIMIT)
        if end <= start or counter.count(prefix + source[start:end]) > limit:
            raise EmbeddingError(EmbeddingIssue.INPUT_LIMIT)
        yield Span(start=start, end=end), source[start:end]
        start = end


def _table_locations(table: TableFragment) -> tuple[TableLocation, ...]:
    block_index = table.source.block_index
    rows = range(table.row_span.start, table.row_span.end) if table.row_span else ()
    notes = range(table.note_span.start, table.note_span.end) if table.note_span else ()
    return (
        *(TableLocation(block_index=block_index, row=index) for index in rows),
        *(TableLocation(block_index=block_index, note=index) for index in notes),
    )


@dataclass(frozen=True)
class _Piece:
    text: str
    spans: tuple[Location, ...] = ()
    table: tuple[TableLocation, ...] = ()
    omitted: bool = False


def _bounded_context(
    prefix: str, context: str, required: str, limit: int, counter: TokenCounter
) -> tuple[str, bool]:
    # Budget at most half of the input for optional context when splitting long evidence.
    return (
        (prefix + context, False)
        if counter.count(prefix + context + required) <= limit // 2
        else (prefix, bool(context))
    )


def _table_pieces(
    table: TableFragment,
    prefix: str,
    section: str,
    headers: tuple[tuple[str, ...], ...],
    limit: int,
    counter: TokenCounter,
) -> Iterator[_Piece]:
    block = table.source.block_index
    locations = _table_locations(table)
    for loc, row in zip(locations[: len(table.rows)], table.rows, strict=True):
        earlier_headers = headers[: loc.row] if loc.row is not None else ()
        header = (
            "Header context\n" + render_rows(earlier_headers) + "\n\n" if earlier_headers else ""
        )
        base, omitted = _bounded_context(prefix, section + header, "", limit, counter)
        rendered = base + render_rows((row,))
        if counter.count(rendered) <= limit:
            yield _Piece(rendered, table=(loc,), omitted=omitted)
            continue
        for column, cell in enumerate(row):
            label = f"Row {loc.row + 1 if loc.row is not None else 0}, column {column + 1}"
            names = [head[column] for head in earlier_headers if head[column]]
            col_context = section + ("Header: " + " / ".join(names) + "\n" if names else "")
            required = label + "\n"
            base, missing = _bounded_context(prefix, col_context, required, limit, counter)
            exact = base + required + json.dumps(cell, ensure_ascii=False)
            cell_location = TableLocation(block_index=block, row=loc.row, column=column)
            if counter.count(exact) <= limit:
                yield _Piece(exact, table=(cell_location,), omitted=missing)
                continue
            for span, part in _spans(cell, base + required, limit, counter):
                yield _Piece(
                    base + required + part,
                    table=(cell_location.model_copy(update={"cell_span": span}),),
                    omitted=missing,
                )
    for loc, note in zip(locations[len(table.rows) :], table.footnotes, strict=True):
        label = f"Table note {loc.note + 1 if loc.note is not None else 0}\n"
        base, omitted = _bounded_context(prefix, section, label, limit, counter)
        for span, part in _spans(note, base + label, limit, counter):
            yield _Piece(
                base + label + part,
                table=(loc.model_copy(update={"cell_span": span}),),
                omitted=omitted,
            )


def _pieces(
    chunk: Chunk, model: ModelSpec, counter: TokenCounter, headers: tuple[tuple[str, ...], ...]
) -> Iterator[_Piece]:
    payload = chunk.payload
    table = payload.table
    prefix = model.passage_prefix
    limit = model.input_limit
    complete = prefix + payload.retrieval_text
    omitted = False
    if table and headers and ChunkNotice.REPEATED_HEADERS_OMITTED in payload.notices:
        previous = headers[: table.row_span.start] if table.row_span else headers
        if previous:
            with_headers = (
                prefix
                + "Header context\n"
                + render_rows(previous)
                + "\n\n"
                + payload.retrieval_text
            )
            if counter.count(with_headers) <= limit:
                complete = with_headers
            else:
                omitted = True
    locations = tuple(Location(fragment_index=i, span=f.span) for i, f in enumerate(payload.text))
    if counter.count(complete) <= limit:
        yield _Piece(complete, locations, _table_locations(table) if table else ())
        return
    if table:
        section = (
            "Section: " + " / ".join(payload.section_path) + "\n\n" if payload.section_path else ""
        )
        yield from _table_pieces(table, prefix, section, headers, limit, counter)
        return
    base, omitted = _bounded_context(prefix, payload.context_prefix, "", limit, counter)
    for i, fragment in enumerate(payload.text):
        for span, part in _spans(fragment.text, base, limit, counter):
            location = Location(
                fragment_index=i,
                span=Span(
                    start=fragment.span.start + span.start, end=fragment.span.start + span.end
                ),
            )
            yield _Piece(base + part, spans=(location,), omitted=omitted)


def prepare_passages(
    chunks: ChunkSet, model: ModelSpec, counter: TokenCounter
) -> tuple[ModelInput, ...]:
    if counter.kind != "exact":
        raise EmbeddingError(EmbeddingIssue.INVALID_INPUT)
    header_index: dict[int, list[tuple[str, ...]]] = {}
    for chunk in chunks.payload.chunks:
        table = chunk.payload.table
        if table is not None and table.row_span and table.row_span.start < table.header_rows:
            remaining = table.header_rows - table.row_span.start
            header_index.setdefault(table.source.block_index, []).extend(table.rows[:remaining])
    output = []
    for chunk in chunks.payload.chunks:
        table = chunk.payload.table
        headers = tuple(header_index.get(table.source.block_index, [])) if table else ()
        for sequence, piece in enumerate(_pieces(chunk, model, counter, headers)):
            tokens = counter.count(piece.text)
            if tokens > model.input_limit:
                raise EmbeddingError(EmbeddingIssue.INPUT_LIMIT)
            output.append(
                ModelInput(
                    model_id=model.model_id,
                    parent_chunk_id=chunk.chunk_id,
                    sequence=sequence,
                    kind="passage",
                    text=piece.text,
                    tokens=tokens,
                    original_text=piece.spans,
                    table=piece.table,
                    context_omitted=piece.omitted,
                )
            )
    return tuple(output)
