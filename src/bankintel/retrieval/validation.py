"""Validate immutable chunk identity, exact provenance, coverage and bounded duplication."""

from dataclasses import dataclass, field

from bankintel.documents.extraction import ExtractionStatus
from bankintel.retrieval.contracts import (
    Chunk,
    ChunkNotice,
    ChunkPayload,
    ChunkSet,
    ExcludedTable,
    SourceReference,
    Strategy,
    TableFragment,
    fingerprint,
)
from bankintel.retrieval.evidence import PreparedEvidence
from bankintel.retrieval.rendering import (
    TEXT_SEPARATOR,
    ChunkDraft,
    common_section,
    section_context,
)
from bankintel.retrieval.tables import TablePacker
from bankintel.retrieval.tokens import TokenCounter


class ChunkValidationError(ValueError):
    """The chunk set does not describe its selected immutable evidence."""


def source_references(evidence: PreparedEvidence) -> tuple[SourceReference, ...]:
    flags = {page.page_number: page.quality_flags for page in evidence.result.pages}
    return tuple(
        SourceReference(
            block_index=index,
            page=block.source_page,
            section_path=block.section_path,
            block_type=block.block_type,
            method=block.method,
            block_flags=block.quality_flags,
            page_flags=flags.get(block.source_page.page_number, ()),
            confidence=block.confidence,
        )
        for index, block in enumerate(evidence.result.blocks)
    )


@dataclass
class _Coverage:
    refs: tuple[SourceReference, ...]
    evidence: PreparedEvidence
    text_ends: dict[int, int] = field(default_factory=dict)
    row_ends: dict[int, int] = field(default_factory=dict)
    note_ends: dict[int, int] = field(default_factory=dict)

    def verify_ref(self, ref: SourceReference) -> None:
        page_count = self.evidence.result.page_count
        if (
            ref.block_index >= len(self.refs)
            or self.refs[ref.block_index] != ref
            or (page_count is not None and ref.page.page_number > page_count)
        ):
            raise ChunkValidationError("Source reference does not match the sealed run")

    def text(self, payload: ChunkPayload, counter: TokenCounter) -> tuple[int, int, int]:
        overlap = []
        has_new = False
        previous_index = -1
        previous_complete = True
        first = payload.text[0]
        state = (frozenset(first.source.block_flags), frozenset(first.source.page_flags))
        structure = payload.configuration.strategy is Strategy.STRUCTURE
        for fragment in payload.text:
            ref = fragment.source
            self.verify_ref(ref)
            index, start, end = ref.block_index, fragment.span.start, fragment.span.end
            original = self.evidence.result.blocks[index].text
            next_offset = self.text_ends.get(index, 0)
            if (
                (previous_index >= 0 and (index != previous_index + 1 or start != 0))
                or not previous_complete
                or start > next_offset
                or original is None
                or original[start:end] != fragment.text
                or (frozenset(ref.block_flags), frozenset(ref.page_flags)) != state
                or (structure and ref.section_path != first.source.section_path)
            ):
                raise ChunkValidationError(
                    "Text source spans are unordered, incompatible or inaccurate"
                )
            previous_index = index
            previous_complete = end == len(original)
            if start < next_offset:
                overlap.append(original[start : min(end, next_offset)])
            if end > next_offset:
                has_new = True
                self.text_ends[index] = end
        if (
            not has_new
            or counter.count(TEXT_SEPARATOR.join(overlap)) > payload.configuration.overlap_tokens
        ):
            raise ChunkValidationError(
                "Text overlap exceeds its budget or contributes no new source"
            )
        if structure and len(overlap) > 1:
            raise ChunkValidationError("Structure-aware overlap must stay inside one source block")
        if payload.section_path != common_section(payload.text):
            raise ChunkValidationError("Section path does not match the source fragments")
        return first.source.block_index, 0, first.span.start

    def table(
        self, table: TableFragment, payload: ChunkPayload, counter: TokenCounter
    ) -> tuple[int, int, int]:
        index = table.source.block_index
        self.verify_ref(table.source)
        original = self.evidence.result.blocks[index].table
        if original is None or index not in self.evidence.trusted_tables:
            raise ChunkValidationError("Table structure is ineligible")
        if table.header_rows != original.header_rows or table.column_count != len(original.rows[0]):
            raise ChunkValidationError("Table source shape does not match")
        if table.row_span:
            start, end = table.row_span.start, table.row_span.end
            if start != self.row_ends.get(index, 0) or table.rows != original.rows[start:end]:
                raise ChunkValidationError("Original rows must appear once and in order")
            self.row_ends[index] = end
        if table.note_span:
            start, end = table.note_span.start, table.note_span.end
            if (
                self.row_ends.get(index) != len(original.rows)
                or start != self.note_ends.get(index, 0)
                or table.footnotes != original.footnotes[start:end]
            ):
                raise ChunkValidationError("Original notes must follow the rows and appear once")
            self.note_ends[index] = end

        # Verify that repeated headers and notes are represented distinctly.
        expected = TablePacker(table.source, original, payload.configuration, counter).draft(
            table.row_span, table.note_span
        )
        if (
            payload.context_prefix != expected.context_prefix
            or payload.notices != expected.notices
            or payload.section_path != table.source.section_path
        ):
            raise ChunkValidationError("Table context or diagnostics do not match the source")
        if table.row_span:
            return index, 0, table.row_span.start
        if table.note_span is None:
            raise ChunkValidationError("A rowless table chunk must map to a note")
        return index, 1, table.note_span.start

    def complete(self, excluded: tuple[ExcludedTable, ...]) -> None:
        expected_excluded = []
        trusted = frozenset(self.evidence.trusted_tables)
        for index, block in enumerate(self.evidence.result.blocks):
            if block.table is None and block.text is not None:
                if self.text_ends.get(index) != len(block.text):
                    raise ChunkValidationError("Uncovered original text")
            elif block.table is not None and index in trusted:
                if self.row_ends.get(index) != len(block.table.rows) or self.note_ends.get(
                    index, 0
                ) != len(block.table.footnotes):
                    raise ChunkValidationError("Uncovered original table rows or notes")
            elif block.table is not None:
                expected_excluded.append(ExcludedTable(source=self.refs[index]))
        if tuple(expected_excluded) != excluded:
            raise ChunkValidationError("Every intentionally excluded table must be recorded once")


def _validate_rendering(payload: ChunkPayload, counter: TokenCounter) -> None:
    # Only whole, indivisible rows and notes can exceed the configured maximum.
    draft = ChunkDraft(
        payload.section_path, payload.text, payload.table, payload.context_prefix, payload.notices
    )
    if payload.retrieval_text != draft.render() or payload.token_count != counter.count(
        draft.render()
    ):
        raise ChunkValidationError("Rendered text or token count differs from the chunk payload")
    oversized = payload.token_count > payload.configuration.max_tokens
    if oversized != (ChunkNotice.OVERSIZED_TABLE_COMPONENT in payload.notices) or (
        oversized
        and (payload.table is None or len(payload.table.rows) + len(payload.table.footnotes) != 1)
    ):
        raise ChunkValidationError("Unaccounted budget violation")


def validate_chunk_set(
    chunk_set: ChunkSet, evidence: PreparedEvidence, counter: TokenCounter
) -> None:
    data = chunk_set.payload
    if (
        evidence.scope.extraction_status is ExtractionStatus.FAILED
        or evidence.scope.version != evidence.result.version
        or (evidence.scope.review_required and not evidence.scope.review_confirmed)
        or data.scope != evidence.scope
        or data.configuration.counting_method != counter.method
        or data.configuration_sha256 != data.configuration.sha256
        or data.evidence_sha256 != fingerprint("bankintel:ordered-extraction:v1", evidence.result)
        or chunk_set != ChunkSet.seal(data)
    ):
        raise ChunkValidationError("Chunk set identity or evidence scope is invalid")

    coverage = _Coverage(source_references(evidence), evidence)
    previous_order = (-1, -1, -1)
    for sequence, chunk in enumerate(data.chunks):
        payload = chunk.payload
        if (
            payload.scope != data.scope
            or payload.configuration != data.configuration
            or payload.configuration_sha256 != data.configuration_sha256
            or payload.sequence != sequence
            or payload.token_count_kind != counter.kind
            or chunk != Chunk.seal(payload)
        ):
            raise ChunkValidationError("Chunk identity, order or evidence scope is invalid")
        _validate_rendering(payload, counter)
        if payload.table is not None:
            order = coverage.table(payload.table, payload, counter)
        else:
            order = coverage.text(payload, counter)
            expected: tuple[str, tuple[ChunkNotice, ...]] = ("", ())
            if payload.configuration.strategy is Strategy.STRUCTURE:
                expected = section_context(
                    payload.section_path, payload.configuration.target_tokens, counter
                )
            if (payload.context_prefix, payload.notices) != expected:
                raise ChunkValidationError("Text context does not match its source section")
        if order <= previous_order:
            raise ChunkValidationError("Source chunks are out of order")
        previous_order = order
    coverage.complete(data.excluded_tables)
