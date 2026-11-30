from datetime import date
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from pydantic import ValidationError

from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.documents.manifest import AccessClassification
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.evidence import prepare_snapshot
from bankintel.retrieval.lexical_terms import exact_references, fields_for, query_atoms
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import (
    CandidateSelection,
    EvidenceReference,
    LexicalConfiguration,
    RankedResults,
    RetrievalDiagnostics,
    RetrievalError,
    RetrievalIssue,
    RetrievalResult,
    SearchConfiguration,
    SearchMethod,
    SearchQuery,
    TrustedRetrievalScope,
)
from scripts.chunking_fixtures import corpus


def test_lexical_atoms_preserve_exact_signed_amounts_and_regulatory_identifiers() -> None:
    atoms, refs = query_atoms('"cash settlement" AML CIRC-2025/07', include_references=True)
    assert [(atom.text, atom.phrase) for atom in atoms] == [
        ("cash settlement", True),
        ("aml", False),
        ("circ-2025/07", False),
    ]
    assert refs == exact_references("CIRC-2025/07")
    assert query_atoms("ＣＩＲＣ-2025/07", include_references=True) == ((), refs)
    assert exact_references("(£1,250.75)") == exact_references("−£1250.75")
    assert exact_references("£1,250.75") != exact_references("(£1,250.75)")
    assert exact_references("CIRC-2025/07") != exact_references("CIRC-2025/70")
    assert query_atoms("“!” %", include_references=False) == ((), ())
    with pytest.raises(RetrievalError, match=RetrievalIssue.QUERY_LIMIT):
        query_atoms(" ".join(f"query{i}" for i in range(49)), include_references=True)
    with pytest.raises(ValidationError):
        SearchQuery(text="x" * 2049)


def test_lexical_fields_keep_original_and_context_separate() -> None:
    for example in corpus():
        if example.name not in {"regulatory-sections", "phase2-ruled-table"}:
            continue
        prepared = prepare_snapshot(
            example.record, example.attempt, example.selection, successors=()
        )
        chunks = build_chunks(prepared)
        for chunk in chunks.payload.chunks:
            fields = fields_for(example.record.manifest, chunk)
            assert fields.generated_context == chunk.payload.context_prefix
            assert tuple(weight for weight, _ in fields.channels()) == (
                "A",
                "A",
                "B",
                "C",
                "D",
                "D",
            )
            assert fields.title == example.record.manifest.title
            assert fields.sha256 == fields_for(example.record.manifest, chunk).sha256
            if chunk.payload.table:
                assert not fields.original_text and fields.table_text
            else:
                assert not fields.table_text and fields.original_text


def test_scope_requires_explicit_access_ids_and_unique_versions() -> None:
    selection = CandidateSelection(version_id="a" * 64, run_id=UUID(int=1))
    for access, targets in (
        (frozenset(), (selection,)),
        (frozenset({AccessClassification.RESTRICTED}), (selection,)),
        (frozenset({AccessClassification.PUBLIC}), (selection, selection)),
    ):
        with pytest.raises(ValidationError):
            TrustedRetrievalScope(permitted_access=access, targets=targets)
    with pytest.raises(ValidationError):
        SearchConfiguration(method=SearchMethod.LEXICAL)
    with pytest.raises(ValidationError):
        SearchConfiguration(method=SearchMethod.SEMANTIC, lexical=LexicalConfiguration())
    assert LexicalConfiguration().sha256 != LexicalConfiguration(dictionary="simple").sha256


@pytest.mark.anyio
async def test_shared_scope_checks_access_and_publication_before_reading_run() -> None:
    sample = next(f for f in corpus() if f.name == "policy-current")
    catalog = AsyncMock(spec=DocumentCatalog)
    history = AsyncMock(spec=ExtractionHistory)
    catalog.get_version.return_value = sample.record
    history.get_run.return_value = sample.attempt
    catalog.successors.return_value = ()
    target = CandidateSelection(
        version_id=sample.selection.version_id, run_id=sample.attempt.run_id
    )
    resolver = ScopeResolver(catalog, history)
    wrong = TrustedRetrievalScope(
        permitted_access=frozenset({AccessClassification.INTERNAL}), targets=(target,)
    )
    assert await resolver.resolve(wrong) == ()
    dated = TrustedRetrievalScope(
        permitted_access=frozenset({AccessClassification.PUBLIC}),
        targets=(target,),
        published_on_or_before=date(2024, 1, 1),
    )
    assert await resolver.resolve(dated) == ()
    history.get_run.assert_not_awaited()
    active = dated.model_copy(update={"published_on_or_before": None})
    (resolved,) = await resolver.resolve(active)
    assert resolved.prepared.scope.dates.published == sample.record.manifest.dates.published


def test_common_result_rejects_missing_original_evidence_and_conflicting_scores() -> None:
    case = next(item for item in corpus() if item.name == "policy-current")
    prepared = prepare_snapshot(case.record, case.attempt, case.selection, successors=())
    chunk = build_chunks(prepared).payload.chunks[0]
    with pytest.raises(ValidationError):
        EvidenceReference(scope=prepared.scope, title=case.record.manifest.title, section_path=())
    evidence = EvidenceReference(
        scope=prepared.scope,
        title=case.record.manifest.title,
        section_path=(),
        text=chunk.payload.text,
    )
    profile = SearchConfiguration(method=SearchMethod.LEXICAL, lexical=LexicalConfiguration())
    hit = RetrievalResult(
        rank=1,
        parent_chunk_id=chunk.chunk_id,
        generation_id="e" * 64,
        raw_score=0.5,
        score_kind="ts_rank_cd",
        configuration=profile,
        evidence=evidence,
    )
    diagnostics = RetrievalDiagnostics(
        selected_targets=1, eligible_generations=1, eligible_parents=1, excluded_targets=0
    )
    original = RankedResults(configuration=profile, results=(hit,), diagnostics=diagnostics)
    assert RankedResults.model_validate_json(original.model_dump_json()) == original
    with pytest.raises(ValidationError):
        RankedResults(configuration=profile, results=(hit, hit), diagnostics=diagnostics)
    modified = hit.model_dump()
    modified["matching_segment_id"] = "2" * 64
    with pytest.raises(ValidationError):
        RetrievalResult.model_validate(modified)
