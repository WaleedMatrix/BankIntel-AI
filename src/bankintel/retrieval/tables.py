"""Pack trusted original table rows and notes without splitting a row or cell."""

from collections.abc import Iterator
from dataclasses import dataclass

from bankintel.documents.extraction import Table
from bankintel.retrieval.contracts import (
    ChunkingConfiguration,
    ChunkNotice,
    SourceReference,
    Span,
    Strategy,
    TableFragment,
)
from bankintel.retrieval.rendering import TEXT_SEPARATOR, ChunkDraft, render_rows, section_context
from bankintel.retrieval.tokens import TokenCounter


@dataclass(frozen=True)
class TablePacker:
    source: SourceReference
    table: Table
    configuration: ChunkingConfiguration
    counter: TokenCounter

    def draft(self, rows: Span | None, notes: Span | None) -> ChunkDraft:
        section = self.source.section_path
        prefix = ""
        notices: tuple[ChunkNotice, ...] = ()
        if self.configuration.strategy is Strategy.STRUCTURE:
            prefix, notices = section_context(
                section, self.configuration.target_tokens, self.counter
            )
        fragment = TableFragment(
            source=self.source,
            row_span=rows,
            rows=self.table.rows[rows.start : rows.end] if rows else (),
            header_rows=self.table.header_rows,
            column_count=len(self.table.rows[0]),
            note_span=notes,
            footnotes=self.table.footnotes[notes.start : notes.end] if notes else (),
        )
        bare = ChunkDraft(section, table=fragment)
        length = self.counter.count(bare.render())
        maximum = self.configuration.max_tokens
        if prefix and self.counter.count(prefix + bare.render()) > maximum:
            prefix = ""
            notices = (*notices, ChunkNotice.SECTION_CONTEXT_OMITTED)

        repeated = rows is None or rows.start > 0
        if repeated and self.table.header_rows:
            end = min(self.table.header_rows, rows.start) if rows else self.table.header_rows
            header = "Header context\n" + render_rows(self.table.rows[:end]) + TEXT_SEPARATOR
            if self.counter.count(prefix + header + bare.render()) <= maximum:
                prefix += header
            else:
                notices = (*notices, ChunkNotice.REPEATED_HEADERS_OMITTED)
        if length > maximum:
            notices = (*notices, ChunkNotice.OVERSIZED_TABLE_COMPONENT)
        return ChunkDraft(section, table=fragment, context_prefix=prefix, notices=notices)

    def chunks(self) -> Iterator[ChunkDraft]:
        rows = len(self.table.rows)
        notes = len(self.table.footnotes)
        start = 0
        while start < rows:
            end = start + 1
            draft = self.draft(Span(start=start, end=end), None)
            while end < rows:
                candidate = self.draft(Span(start=start, end=end + 1), None)
                lost_header = (
                    ChunkNotice.REPEATED_HEADERS_OMITTED in candidate.notices
                    and ChunkNotice.REPEATED_HEADERS_OMITTED not in draft.notices
                )
                limit = (
                    self.configuration.max_tokens
                    if start == 0 and end <= self.table.header_rows
                    else self.configuration.target_tokens
                )
                if lost_header or self.counter.count(candidate.render()) > limit:
                    break
                end += 1
                draft = candidate
            if end == rows and notes:
                candidate = self.draft(Span(start=start, end=end), Span(start=0, end=notes))
                if self.counter.count(candidate.render()) <= self.configuration.max_tokens:
                    draft = candidate
                    notes = 0
            yield draft
            start = end

        start = 0
        while start < notes:
            end = start + 1
            draft = self.draft(None, Span(start=start, end=end))
            while end < notes:
                candidate = self.draft(None, Span(start=start, end=end + 1))
                if self.counter.count(candidate.render()) > self.configuration.target_tokens:
                    break
                end += 1
                draft = candidate
            yield draft
            start = end


def split_table(
    source: SourceReference,
    table: Table,
    configuration: ChunkingConfiguration,
    counter: TokenCounter,
) -> Iterator[ChunkDraft]:
    return TablePacker(source, table, configuration, counter).chunks()
