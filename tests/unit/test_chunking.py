import socket
from dataclasses import replace
from datetime import date
from typing import Literal
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from pydantic import ValidationError

from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.evidence_eligibility import EvidenceIssue
from bankintel.documents.extraction import (
    BlockType,
    ExtractionMethod,
    ExtractionStatus,
    QualityFlag,
    Table,
)
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.documents.manifest import AccessClassification, DateState, Lifecycle
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.contracts import (
    Chunk,
    ChunkingConfiguration,
    ChunkNotice,
    ChunkSet,
    Span,
    Strategy,
    canonical_json,
)
from bankintel.retrieval.evidence import (
    EvidencePreparation,
    EvidenceRejected,
    EvidenceSelection,
    PreparationIssue,
    PreparedEvidence,
    prepare_snapshot,
)
from bankintel.retrieval.tokens import CodePointEstimate
from bankintel.retrieval.validation import ChunkValidationError, validate_chunk_set
from scripts.chunking_fixtures import Fixture, corpus, fixture, table_block, text_block
from scripts.evaluate_chunks import evaluate


@pytest.fixture(scope="module")
def cases() -> dict[str, Fixture]:
    return {case.name: case for case in corpus()}


def _prepare(case: Fixture, **changes: object) -> PreparedEvidence:
    selection = case.selection.model_copy(update=changes)
    return prepare_snapshot(case.record, case.attempt, selection, successors=())


def _sized(
    strategy: Strategy, *, target: int = 10, maximum: int = 12, overlap: int = 0
) -> ChunkingConfiguration:
    return ChunkingConfiguration(
        strategy=strategy, target_tokens=target, max_tokens=maximum, overlap_tokens=overlap
    )


def test_explicit_selection_access_and_version(cases: dict[str, Fixture]) -> None:
    case = cases["policy-current"]
    for field in ("version_id", "run_id", "permitted_access"):
        with pytest.raises(ValidationError):
            EvidenceSelection.model_validate(case.selection.model_dump(exclude={field}))
    for changes, issue in (
        ({"run_id": UUID(int=0)}, EvidenceIssue.UNSELECTED_RUN),
        ({"version_id": "1" * 64}, EvidenceIssue.VERSION_MISMATCH),
        (
            {"permitted_access": frozenset({AccessClassification.INTERNAL})},
            PreparationIssue.ACCESS_OUTSIDE_SCOPE,
        ),
        ({"permitted_access": frozenset()}, PreparationIssue.ACCESS_OUTSIDE_SCOPE),
    ):
        with pytest.raises(EvidenceRejected) as rejected:
            _prepare(case, **changes)
        assert rejected.value.issue is issue

    with pytest.raises(EvidenceRejected) as rejected:
        prepare_snapshot(
            case.record,
            cases["policy-2020"].attempt,
            case.selection.model_copy(update={"run_id": cases["policy-2020"].attempt.run_id}),
            successors=(),
        )
    assert rejected.value.issue is EvidenceIssue.VERSION_MISMATCH


@pytest.mark.parametrize(
    ("name", "issue"),
    [
        ("failed-document", EvidenceIssue.FAILED_EXTRACTION),
        ("unreviewed-partial", EvidenceIssue.REVIEW_REQUIRED),
    ],
)
def test_evidence_gate_rejects_bad_runs(
    cases: dict[str, Fixture], name: str, issue: EvidenceIssue
) -> None:
    with pytest.raises(EvidenceRejected) as rejected:
        _prepare(cases[name])
    assert rejected.value.issue is issue


def test_reviewed_partial_keeps_diagnostics_and_excludes_uncertain_tables(
    cases: dict[str, Fixture],
) -> None:
    prepared = _prepare(cases["reviewed-partial"])
    result = build_chunks(prepared)
    assert result.payload.scope.extraction_status is ExtractionStatus.PARTIAL
    assert result.payload.scope.review_required and result.payload.scope.review_confirmed
    assert result.payload.scope.extraction_errors == prepared.result.errors
    assert QualityFlag.OCR_CONFLICT in result.payload.scope.extraction_flags
    assert QualityFlag.TABLE_STRUCTURE_UNCERTAIN in result.payload.scope.extraction_flags
    assert [(e.source.block_index, e.reason) for e in result.payload.excluded_tables] == [
        (2, "ineligible_table_structure")
    ]
    native, scanned = (chunk.payload for chunk in result.payload.chunks)
    assert native.text[0].source.method is ExtractionMethod.NATIVE
    assert scanned.text[0].source.method is ExtractionMethod.OCR
    assert scanned.text[0].source.page.page_number == 2
    assert "45.00 54.00" in scanned.text[0].text
    assert native.table is None and scanned.table is None


def test_history_dates_and_access_survive_even_with_identical_text(
    cases: dict[str, Fixture],
) -> None:
    original, current = cases["policy-2020"], cases["policy-current"]
    first, second = (build_chunks(_prepare(case)) for case in (original, current))
    assert first.payload.scope.version.document == second.payload.scope.version.document
    assert first.payload.scope.as_of == date(2023, 7, 1)
    assert first.payload.scope.lifecycle is Lifecycle.SUPERSEDED
    assert first.payload.scope.access is AccessClassification.INTERNAL
    assert second.payload.scope.access is AccessClassification.PUBLIC
    assert second.payload.scope.dates.effective_from.state is DateState.UNKNOWN
    assert second.payload.scope.dates.effective_from.value is None
    assert second.payload.scope.dates.published == current.record.manifest.dates.published
    assert second.payload.scope.redistribution == current.record.manifest.rights
    assert second.payload.scope.provenance == current.record.manifest.provenance
    a, b = first.payload.chunks[0], second.payload.chunks[0]
    assert a.payload.retrieval_text == b.payload.retrieval_text
    assert a.chunk_id != b.chunk_id and first.chunk_set_id != second.chunk_set_id
    for case, when in ((original, None), (original, date(2024, 1, 1)), (current, date(2024, 1, 1))):
        with pytest.raises(EvidenceRejected, match="version_outside_scope"):
            _prepare(case, as_of=when)


def test_identity_round_trip_changes_with_configuration_run_source_and_evidence(
    cases: dict[str, Fixture],
) -> None:
    case = cases["policy-current"]
    prepared = _prepare(case)
    first = build_chunks(prepared)
    restored = ChunkSet.model_validate_json(canonical_json(first))
    assert restored == first
    assert canonical_json(first) == canonical_json(build_chunks(prepared))
    assert canonical_json(restored) == canonical_json(first)
    with pytest.raises(ValidationError, match="frozen"):
        first.chunk_set_id = "1" * 64

    changed_configuration = build_chunks(prepared, ChunkingConfiguration(overlap_tokens=2))
    assert changed_configuration.chunk_set_id != first.chunk_set_id
    assert changed_configuration.payload.chunks[0].chunk_id != first.payload.chunks[0].chunk_id
    new_run = case.attempt.model_copy(update={"run_id": UUID(int=7)})
    other_run = prepare_snapshot(
        case.record,
        new_run,
        case.selection.model_copy(update={"run_id": new_run.run_id}),
        successors=(),
    )
    assert build_chunks(other_run).payload.chunks[0].chunk_id != first.payload.chunks[0].chunk_id
    different_source = fixture(
        case.name,
        case.attempt.result.blocks,
        source="synthetic-alternate",
        access=AccessClassification.PUBLIC,
        document=case.record.manifest.version.document.document_key,
        revision="rev-2",
    )
    alternative = build_chunks(_prepare(different_source))
    assert alternative.payload.chunks[0].chunk_id != first.payload.chunks[0].chunk_id

    changed_block = case.attempt.result.blocks[0].model_copy(update={"text": "Different source."})
    changed_result = case.attempt.result.model_copy(update={"blocks": (changed_block,)})
    changed_attempt = case.attempt.model_copy(update={"result": changed_result})
    changed = build_chunks(
        prepare_snapshot(case.record, changed_attempt, case.selection, successors=())
    )
    assert changed.payload.evidence_sha256 != first.payload.evidence_sha256
    assert changed.payload.chunks[0].chunk_id != first.payload.chunks[0].chunk_id


def test_fixed_windows_and_overlap_map_exact_original_spans() -> None:
    case = fixture("fixed", (text_block("abcdefghijklmnopqrstuvwx"),))
    configuration = _sized(Strategy.FIXED, target=2, maximum=3, overlap=1)
    chunks = build_chunks(_prepare(case), configuration).payload.chunks
    spans = [chunk.payload.text[0].span for chunk in chunks]
    assert [(span.start, span.end) for span in spans] == [
        (0, 8),
        (4, 12),
        (8, 16),
        (12, 20),
        (16, 24),
    ]
    assert [c.payload.token_count for c in chunks] == [2] * 5
    assert all(c.payload.token_count_kind == "estimated" for c in chunks)


def test_recursive_prefers_paragraphs_sentences_and_whole_decimal_values() -> None:
    text = (
        "Retain all evidence.\n\n" + "£12.30 is payable. " + "Preserve the record at the archive."
    )
    case = fixture("recursive", (text_block(text),))
    chunks = build_chunks(_prepare(case), _sized(Strategy.RECURSIVE)).payload.chunks
    pieces = [chunk.payload.text[0].text for chunk in chunks]
    assert pieces[0] == "Retain all evidence.\n\n"
    assert any("£12.30 is payable." in piece for piece in pieces)
    assert "".join(pieces) == text


def test_recursive_overlap_must_contribute_source_at_virtual_separator() -> None:
    case = fixture(
        "virtual-boundary", (text_block("abcdefghijkl"), text_block("second block text", 2))
    )
    chunks = build_chunks(
        _prepare(case), _sized(Strategy.RECURSIVE, target=3, maximum=4, overlap=2)
    ).payload.chunks
    assert chunks[0].payload.retrieval_text == "abcdefghijkl"
    assert chunks[1].payload.text[0].source.block_index == 1
    assert chunks[-1].payload.text[-1].span.end == len("second block text")


def test_structure_groups_related_pages_lists_and_footnotes(cases: dict[str, Fixture]) -> None:
    chunks = build_chunks(_prepare(cases["regulatory-sections"])).payload.chunks
    oversight = next(
        c.payload for c in chunks if c.payload.section_path[-1:] == ("Settlement oversight",)
    )
    assert {f.source.page.page_number for f in oversight.text} == {1, 2}
    assert oversight.text[0].source.block_type is BlockType.HEADING
    assert oversight.context_prefix.startswith("Section: Operations / Settlement oversight")
    assert all("Section:" not in f.text for f in oversight.text)
    assert {f.source.section_path for f in oversight.text} == {oversight.section_path}
    escalation = next(c.payload for c in chunks if c.payload.section_path[-1:] == ("Escalation",))
    assert [f.source.block_type for f in escalation.text].count(BlockType.LIST_ITEM) == 2
    assert escalation.text[-1].text == "* The time limit starts at discovery."
    assert (
        sum(
            QualityFlag.RUNNING_HEADER in frag.source.block_flags
            for c in chunks
            for frag in c.payload.text
        )
        == 2
    )
    assert [c.payload.sequence for c in chunks] == list(range(len(chunks)))


@pytest.mark.parametrize("strategy", list(Strategy))
def test_large_text_has_no_loss_or_unflagged_oversize(
    strategy: Strategy, cases: dict[str, Fixture]
) -> None:
    evidence = _prepare(cases["oversized-clause"])
    chunks = build_chunks(evidence, ChunkingConfiguration(strategy=strategy)).payload.chunks
    source = evidence.result.blocks[0].text
    assert source is not None
    offsets = set()
    for chunk in chunks:
        assert chunk.payload.token_count <= 480
        (fragment,) = chunk.payload.text
        assert fragment.text == source[fragment.span.start : fragment.span.end]
        offsets.update(range(fragment.span.start, fragment.span.end))
    assert len(offsets) == len(source)
    assert chunks[-1].payload.retrieval_text.endswith("This suffix must survive.")


def test_tables_preserve_row_indexes_headers_numeric_strings_empty_cells_and_notes(
    cases: dict[str, Fixture],
) -> None:
    evidence = _prepare(cases["segmented-table"])
    result = build_chunks(evidence)
    tables = [chunk.payload.table for chunk in result.payload.chunks]
    assert len(tables) > 3 and all(table is not None for table in tables)
    exact = evidence.result.blocks[0].table
    assert exact is not None
    rows, notes = [], []
    for chunk, table in zip(result.payload.chunks, tables, strict=True):
        assert table is not None and table.source.page.region is not None
        assert table.header_rows == 1 and table.column_count == 3
        assert table.source.method is ExtractionMethod.NATIVE
        if table.row_span is not None:
            assert table.row_span.start == len(rows)
            rows.extend(table.rows)
        if table.note_span is not None:
            assert table.note_span.start == len(notes)
            notes.extend(table.footnotes)
        if chunk.payload.token_count > 480:
            assert ChunkNotice.OVERSIZED_TABLE_COMPONENT in chunk.payload.notices
            assert len(table.rows) == 1 and len(table.rows[0][2]) == 2301
        elif table.row_span is not None and table.row_span.start > 0:
            assert "Header context" in chunk.payload.context_prefix
            assert ("Reserve class", "Amount", "Note") not in table.rows
    assert tuple(rows) == exact.rows and tuple(notes) == exact.footnotes
    assert rows[1][1:] == ("($1,250.25)", "")
    assert rows[-1][1] == "-₹12.35"


def test_headers_and_indivisible_notes_are_accounted_for_at_a_small_budget() -> None:
    case = fixture(
        "small-budget-table",
        (
            table_block(
                Table(
                    rows=(("H" * 72, "A"), ("Native", "(-4.35)")),
                    header_rows=1,
                    footnotes=("*" + "n" * 120, "Second note"),
                )
            ),
        ),
    )
    chunks = build_chunks(
        _prepare(case), _sized(Strategy.STRUCTURE, target=6, maximum=8)
    ).payload.chunks
    assert len(chunks) == 4
    first, row, oversized_note, last_note = [chunk.payload for chunk in chunks]
    assert ChunkNotice.OVERSIZED_TABLE_COMPONENT in first.notices
    assert ChunkNotice.SECTION_CONTEXT_OMITTED in first.notices
    assert ChunkNotice.REPEATED_HEADERS_OMITTED in row.notices
    assert ChunkNotice.OVERSIZED_TABLE_COMPONENT in oversized_note.notices
    assert oversized_note.table is not None and oversized_note.table.row_span is None
    assert last_note.table is not None and last_note.table.note_span == Span(start=1, end=2)


class ExactCharacters:
    method = "test-codepoints"
    kind: Literal["exact"] = "exact"

    def count(self, text: str) -> int:
        return len(text)


def test_token_counter_boundary_and_deliberately_small_budget() -> None:
    evidence = _prepare(fixture("exact", (text_block("Hello €"),)))
    config = ChunkingConfiguration(
        strategy=Strategy.FIXED,
        counting_method=ExactCharacters.method,
        target_tokens=1,
        max_tokens=1,
        overlap_tokens=0,
    )
    with pytest.raises(ValueError, match="counting method"):
        build_chunks(evidence, config)
    result = build_chunks(evidence, config, counter=ExactCharacters())
    assert len(result.payload.chunks) == 7
    assert all(c.payload.token_count_kind == "exact" for c in result.payload.chunks)
    assert "".join(c.payload.text[0].text for c in result.payload.chunks) == "Hello €"
    with pytest.raises(ValidationError):
        ChunkingConfiguration(overlap_tokens=384)


@pytest.mark.parametrize(
    "change", ["identity", "scope", "source", "rendering", "coverage", "overlap"]
)
def test_provenance_validates_resealed_bad_data(change: str) -> None:
    evidence = _prepare(fixture("validate", (text_block("abcdefghijklmno"),)))
    original = build_chunks(evidence, _sized(Strategy.FIXED, target=2, maximum=3, overlap=1))
    payload = original.payload
    first = payload.chunks[0]
    if change == "identity":
        altered = original.model_copy(update={"chunk_set_id": "1" * 64})
    elif change == "scope":
        altered = ChunkSet.seal(
            payload.model_copy(
                update={
                    "scope": payload.scope.model_copy(
                        update={"access": AccessClassification.PUBLIC}
                    )
                }
            )
        )
    elif change == "coverage":
        altered = ChunkSet.seal(payload.model_copy(update={"chunks": payload.chunks[:1]}))
    elif change == "overlap":
        repeated = Chunk.seal(first.payload.model_copy(update={"sequence": 1}))
        altered = ChunkSet.seal(payload.model_copy(update={"chunks": (first, repeated)}))
    else:
        replacement = first.payload
        if change == "source":
            original_fragment = replacement.text[0]
            wrong_ref = original_fragment.source.model_copy(update={"block_index": 2})
            replacement = replacement.model_copy(
                update={"text": (original_fragment.model_copy(update={"source": wrong_ref}),)}
            )
        else:
            replacement = replacement.model_copy(update={"retrieval_text": "forged"})
        altered = ChunkSet.seal(
            payload.model_copy(update={"chunks": (Chunk.seal(replacement), *payload.chunks[1:])})
        )
    with pytest.raises(ChunkValidationError):
        validate_chunk_set(altered, evidence, CodePointEstimate())


@pytest.mark.anyio
async def test_service_uses_exact_records_and_checks_lineage_before_releasing_evidence(
    cases: dict[str, Fixture],
) -> None:
    case = cases["policy-current"]
    current = case.record
    catalog = AsyncMock(spec=DocumentCatalog)
    history = AsyncMock(spec=ExtractionHistory)
    service = EvidencePreparation(catalog, history)
    catalog.get_version.return_value = None
    with pytest.raises(EvidenceRejected, match="version_not_found"):
        await service.prepare(case.selection)
    catalog.get_version.return_value = current
    history.get_run.return_value = None
    with pytest.raises(EvidenceRejected, match="run_not_found"):
        await service.prepare(case.selection)
    history.get_run.assert_awaited_once_with(case.attempt.run_id)
    history.get_run.return_value = case.attempt
    catalog.successors.return_value = ()
    assert (await service.prepare(case.selection)).scope.version == current.manifest.version
    catalog.successors.assert_awaited_once_with(case.selection.version_id)
    deny = case.selection.model_copy(update={"permitted_access": frozenset()})
    history.get_run.reset_mock()
    with pytest.raises(EvidenceRejected, match="access_outside_scope"):
        await service.prepare(deny)
    history.get_run.assert_not_awaited()

    older = cases["policy-2020"]
    successor = replace(
        current,
        manifest=current.manifest.model_copy(
            update={
                "dates": older.record.manifest.dates,
            }
        ),
    )
    with pytest.raises(EvidenceRejected, match="successor_applies"):
        prepare_snapshot(older.record, older.attempt, older.selection, successors=(successor,))
    later = replace(
        successor,
        manifest=successor.manifest.model_copy(update={"dates": current.manifest.dates}),
    )
    assert prepare_snapshot(
        older.record, older.attempt, older.selection, successors=(later,)
    ).scope.as_of == date(2023, 7, 1)
    invalid = replace(current, artifact=replace(current.artifact, sha256="0" * 64))
    with pytest.raises(EvidenceRejected, match="artifact_mismatch"):
        prepare_snapshot(invalid, case.attempt, case.selection, successors=())


def test_evaluator_uses_no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def reject_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("Offline chunking attempted a connection")

    monkeypatch.setattr(socket, "create_connection", reject_network)
    monkeypatch.setattr(socket.socket, "connect", reject_network)
    metrics = evaluate(1)
    for strategy in Strategy:
        summary = metrics[strategy]
        assert isinstance(summary, dict)
        totals = summary["aggregate"]
        assert totals["expected_characters"] == totals["covered_characters"] > 0
        assert totals["matched_references"] == totals["checked_references"] > 0
        assert totals["expected_cells"] == totals["matched_cells"] > 0
        assert totals["eligibility_violations"] == 0
        assert totals["rejected_inputs"] == 2
        assert totals["budget_violations"] == totals["flagged_oversized"] == 1
