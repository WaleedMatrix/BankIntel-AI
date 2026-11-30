"""Rank and reconstruct evidence using disposable PostgreSQL and immutable indexes."""

import asyncio
from datetime import UTC, date, datetime
from typing import Literal
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction import (
    BlockType,
    ContentBlock,
    ExtractionError,
    ExtractionErrorCode,
    ExtractionMethod,
    ExtractionResult,
    ExtractionStatus,
    QualityFlag,
    SourcePage,
    Table,
)
from bankintel.documents.extraction_history import (
    EngineVersion,
    ExtractionAttempt,
    ExtractionConfiguration,
    ExtractionHistory,
)
from bankintel.documents.manifest import AccessClassification, DateState
from bankintel.documents.pdf import PdfLimits
from bankintel.embeddings.contracts import (
    EmbeddingError,
    EmbeddingIssue,
    EmbeddingVector,
    InferenceConfig,
)
from bankintel.embeddings.index import EmbeddingStore
from bankintel.embeddings.inputs import prepare_passages
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.contracts import ChunkingConfiguration
from bankintel.retrieval.evidence import EvidencePreparation, EvidenceSelection
from bankintel.retrieval.fusion import BranchStatus, HybridConfiguration, HybridResults
from bankintel.retrieval.hybrid import HybridRetrievalService
from bankintel.retrieval.lexical_index import LexicalIndex, LexicalKey
from bankintel.retrieval.lexical_schema import lexical_generations
from bankintel.retrieval.lexical_terms import fields_for
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import (
    CandidateSelection,
    LexicalConfiguration,
    RankedResults,
    RetrievalError,
    RetrievalIssue,
    SearchConfiguration,
    SearchMethod,
    SearchQuery,
    TrustedRetrievalScope,
)
from bankintel.retrieval.service import RetrievalService
from scripts.provision_embedding import models
from tests.integration.test_document_persistence import (
    admitted,
    anyio_backend,
    catalog,
    migrated_database,
    root,
    sessions,
    trusted_source,
)

pytestmark = [pytest.mark.database, pytest.mark.anyio]
_FIXTURES = (anyio_backend, catalog, migrated_database, root, sessions)
_PUBLIC = AccessClassification.PUBLIC
_INTERNAL = AccessClassification.INTERNAL
_CONFIG = ChunkingConfiguration()
_LEX = SearchConfiguration(method=SearchMethod.LEXICAL, lexical=LexicalConfiguration())
_SEM = SearchConfiguration(method=SearchMethod.SEMANTIC, limit=2)


def phrase(value: str, page: int = 1) -> ContentBlock:
    return ContentBlock(
        source_page=SourcePage(page_number=page),
        section_path=("Controls",),
        block_type=BlockType.PARAGRAPH,
        method=ExtractionMethod.NATIVE,
        text=value,
    )


def financial(table: Table, *, flagged: bool = False) -> ContentBlock:
    return ContentBlock(
        source_page=SourcePage(page_number=2),
        section_path=("Financial meaning",),
        block_type=BlockType.TABLE,
        method=ExtractionMethod.NATIVE,
        table=table,
        quality_flags=(QualityFlag.TABLE_STRUCTURE_UNCERTAIN,) if flagged else (),
    )


async def admitted_run(
    catalog: DocumentCatalog,
    history: ExtractionHistory,
    blocks: tuple[ContentBlock, ...],
    *,
    access: AccessClassification = _PUBLIC,
    source_id: str | None = None,
    document: str | None = None,
    rev: str = "rev-1",
    supersedes: str | None = None,
    dates: dict[str, object] | None = None,
    title: str = "Fictional evidence",
    status: ExtractionStatus = ExtractionStatus.COMPLETE,
) -> EvidenceSelection:
    source = await catalog.get_source(source_id) if source_id else None
    source = source or await catalog.register_source(trusted_source())
    intake, content = admitted(
        source,
        document=document,
        revision=rev,
        supersedes=supersedes,
        access=access.value,
        dates=dates,
        title=title,
    )
    record = await catalog.register_version(intake, content)
    stamp = datetime.now(UTC)
    run = await history.save(
        ExtractionAttempt(
            run_id=uuid4(),
            parser=EngineVersion(name="synthetic", version="1"),
            configuration=ExtractionConfiguration(pdf=PdfLimits()),
            started_at=stamp,
            completed_at=stamp,
            result=ExtractionResult(
                version=record.manifest.version,
                page_count=2,
                status=status,
                blocks=blocks,
                errors=()
                if status is ExtractionStatus.COMPLETE
                else (ExtractionError(code=ExtractionErrorCode.TABLE_REQUIRED, page_number=2),),
            ),
        )
    )
    return EvidenceSelection(
        version_id=record.manifest.version.version_id,
        run_id=run.run_id,
        permitted_access=frozenset({access}),
    )


def target(
    selection: EvidenceSelection, *, lexical: str | None = None, embedding: str | None = None
) -> CandidateSelection:
    return CandidateSelection(
        version_id=selection.version_id,
        run_id=selection.run_id,
        review_confirmed=selection.review_confirmed,
        lexical_generation_id=lexical,
        embedding_generation_id=embedding,
    )


def _scope(*targets: CandidateSelection, as_of: date | None = None) -> TrustedRetrievalScope:
    return TrustedRetrievalScope(
        permitted_access=frozenset({_PUBLIC}), targets=targets, as_of=as_of
    )


async def test_lexical_publication_replay_atomicity_and_fts(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history = ExtractionHistory(sessions)
    resolver = ScopeResolver(catalog, history)
    selection = await admitted_run(
        catalog,
        history,
        (phrase("Control CIRC-2025/07 specifies warehouse cash clearance."),),
    )
    store = LexicalIndex(sessions, resolver)
    profile = LexicalConfiguration()
    first, second = await asyncio.gather(
        *(store.publish(selection, _CONFIG, profile) for _ in range(2))
    )
    assert first == second
    changed = await store.publish(selection, _CONFIG, LexicalConfiguration(dictionary="simple"))
    assert changed != first
    async with sessions() as session:
        row = (
            (
                await session.execute(
                    select(lexical_generations).where(lexical_generations.c.generation_id == first)
                )
            )
            .mappings()
            .one()
        )
        assert (
            await session.scalar(
                text(
                    "SELECT amname FROM pg_index JOIN pg_class ON pg_class.oid=indexrelid "
                    "JOIN pg_am ON pg_am.oid=relam WHERE relname='ix_lexical_entries_vector'"
                )
            )
            == "gin"
        )
        vector = await session.scalar(
            text("SELECT search_vector::text FROM lexical_entries WHERE generation_id=:generation"),
            {"generation": first},
        )
        assert "warehous" in vector and "biref" in vector
    invalid = dict(row)
    invalid.update(generation_id="9" * 64, sealed=False)
    with pytest.raises(DBAPIError, match="published completely"):
        async with sessions.begin() as session:
            await session.execute(insert(lexical_generations).values(**invalid))

    service = RetrievalService(sessions, resolver)
    selected = _scope(target(selection, lexical=first))
    result = await service.search(SearchQuery(text="CIRC-2025/07"), selected, _LEX)
    assert result.results[0].evidence.text[0].text.endswith("clearance.")
    assert result.results[0].evidence.text[0].source.page.page_number == 1
    assert result.results[0].evidence.scope.extraction_run_id == selection.run_id
    assert RankedResults.model_validate_json(result.model_dump_json()) == result
    assert await service.search(SearchQuery(text="CIRC-2025/07"), selected, _LEX) == result
    for query, reason in (
        ("  ", RetrievalIssue.EMPTY_QUERY),
        ("the and is", RetrievalIssue.NO_SEARCH_TERMS),
        ('"clearance warehouse"', RetrievalIssue.NO_MATCHES),
        ("CIRC-2025/70", RetrievalIssue.NO_MATCHES),
    ):
        assert (
            await service.search(SearchQuery(text=query), selected, _LEX)
        ).diagnostics.issue is reason
    for query in ('"warehouse cash"', "<<warehouse>> & ???", "warehouse clearance"):
        assert len((await service.search(SearchQuery(text=query), selected, _LEX)).results) == 1
    with pytest.raises(RetrievalError, match=RetrievalIssue.INVALID_SCOPE):
        await service.search(SearchQuery(text="warehouse"), None, _LEX)
    with pytest.raises(RetrievalError, match=RetrievalIssue.GENERATION_MISSING):
        await service.search(SearchQuery(text="warehouse"), _scope(target(selection)), _LEX)
    with pytest.raises(RetrievalError, match=RetrievalIssue.INCOMPATIBLE_GENERATION):
        await service.search(
            SearchQuery(text="warehouse"), _scope(target(selection, lexical=changed)), _LEX
        )

    monkeypatch.setattr(LexicalKey, "generation_id", property(lambda self: first))
    with pytest.raises(RetrievalError, match=RetrievalIssue.CONFLICT):
        await store.publish(selection, _CONFIG, LexicalConfiguration(weighting="uniform"))


async def test_scope_before_top_k_and_authoritative_table_reconstruction(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    history = ExtractionHistory(sessions)
    resolver = ScopeResolver(catalog, history)
    lex = LexicalIndex(sessions, resolver)
    table = Table(
        rows=(("Tier", "Reserve"), ("Covered", "(£20.25)"), ("Uncovered", "£20.25")),
        header_rows=1,
        footnotes=("Fictional evaluation note.",),
    )
    public = await admitted_run(catalog, history, (financial(table),))
    internal = await admitted_run(
        catalog,
        history,
        (phrase("Covered Reserve (£20.25). " * 15),),
        access=_INTERNAL,
    )
    first, second = [
        await lex.publish(selection, _CONFIG, LexicalConfiguration())
        for selection in (public, internal)
    ]
    service = RetrievalService(sessions, resolver)
    query = SearchQuery(text="(£20.25)")
    scope = _scope(target(public, lexical=first), target(internal, lexical=second))
    result = await service.search(query, scope, _LEX.model_copy(update={"limit": 1}))
    assert result.diagnostics.excluded_targets == 1
    evidence = result.results[0].evidence
    assert evidence.scope.access is _PUBLIC
    assert evidence.table is not None and evidence.table.original == table
    assert evidence.table.source.page.page_number == 2
    assert evidence.scope.dates.published.state is DateState.NOT_APPLICABLE
    broad_scope = scope.model_copy(update={"permitted_access": frozenset({_PUBLIC, _INTERNAL})})
    relevant = SearchQuery(text="covered reserve")
    only_one = _LEX.model_copy(update={"limit": 1})
    assert (await service.search(relevant, broad_scope, only_one)).results[
        0
    ].evidence.scope.access is _INTERNAL
    assert (await service.search(relevant, scope, only_one)).results[
        0
    ].evidence.scope.access is _PUBLIC
    empty = await service.search(query, _scope(), _LEX)
    assert empty.diagnostics.issue is RetrievalIssue.NO_ELIGIBLE_EVIDENCE

    partial = await admitted_run(
        catalog,
        history,
        (phrase("Safe threshold review evidence."), financial(table, flagged=True)),
        status=ExtractionStatus.PARTIAL,
    )
    failed = await admitted_run(catalog, history, (), status=ExtractionStatus.FAILED)
    for denied in (partial, failed):
        with pytest.raises(RetrievalError, match=RetrievalIssue.NO_ELIGIBLE_EVIDENCE):
            await lex.publish(denied, _CONFIG, LexicalConfiguration())
    reviewed = partial.model_copy(update={"review_confirmed": True})
    reviewed_id = await lex.publish(reviewed, _CONFIG, LexicalConfiguration())
    excluded = await service.search(query, _scope(target(reviewed, lexical=reviewed_id)), _LEX)
    assert excluded.diagnostics.issue is RetrievalIssue.NO_MATCHES
    safe = await service.search(
        SearchQuery(text="threshold"), _scope(target(reviewed, lexical=reviewed_id)), _LEX
    )
    assert safe.results[0].evidence.scope.review_confirmed
    assert QualityFlag.TABLE_STRUCTURE_UNCERTAIN in safe.results[0].evidence.scope.extraction_flags
    assert safe.results[0].evidence.table is None


async def test_historical_generation_and_publication_cutoff(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history = ExtractionHistory(sessions)
    resolver = ScopeResolver(catalog, history)
    lex = LexicalIndex(sessions, resolver)
    issued: dict[str, object] = {
        "published": {"state": "known", "value": "2020-04-01"},
        "effective_from": {"state": "known", "value": "2020-05-01"},
        "effective_until": {"state": "not_applicable"},
    }
    old = await admitted_run(
        catalog, history, (phrase("Fictional overdraft evidence."),), dates=issued
    )
    root_version = await catalog.get_version(old.version_id)
    assert root_version is not None
    index = await lex.publish(old, _CONFIG, LexicalConfiguration())
    service = RetrievalService(sessions, resolver)
    scope = _scope(target(old, lexical=index))
    query = SearchQuery(text="overdraft")
    assert (await service.search(query, scope, _LEX)).results
    unknown = await admitted_run(
        catalog,
        history,
        (phrase("Undated overdraft reference."),),
        dates={
            "published": {"state": "unknown"},
            "effective_from": {"state": "unknown"},
            "effective_until": {"state": "unknown"},
        },
    )
    unknown_id = await lex.publish(unknown, _CONFIG, LexicalConfiguration())
    dated_scope = _scope(
        target(old, lexical=index), target(unknown, lexical=unknown_id)
    ).model_copy(update={"published_on_or_before": date(2022, 1, 1)})
    assert (await service.search(query, dated_scope, _LEX)).diagnostics.excluded_targets == 1
    race_scope = _scope(target(old, lexical=index), target(unknown, lexical=unknown_id))
    prior_candidates = await resolver.resolve(race_scope)
    await admitted_run(
        catalog,
        history,
        (phrase("Replacement overdraft rule."),),
        source_id=root_version.manifest.version.document.source_id,
        document=root_version.manifest.version.document.document_key,
        rev="rev-2",
        supersedes="rev-1",
        dates={
            **issued,
            "effective_from": {"state": "known", "value": "2024-01-01"},
        },
    )
    assert (
        await service.search(query, scope, _LEX)
    ).diagnostics.issue is RetrievalIssue.NO_ELIGIBLE_EVIDENCE
    historical = _scope(target(old, lexical=index), as_of=date(2022, 1, 1))
    previous = (await service.search(query, historical, _LEX)).results[0]
    assert previous.evidence.scope.as_of == date(2022, 1, 1)
    assert (
        await service.search(
            query, _scope(target(old, lexical=index), as_of=date(2024, 1, 1)), _LEX
        )
    ).diagnostics.issue is RetrievalIssue.NO_ELIGIBLE_EVIDENCE
    cutoff = historical.model_copy(update={"published_on_or_before": date(2020, 3, 1)})
    assert (
        await service.search(query, cutoff, _LEX)
    ).diagnostics.issue is RetrievalIssue.NO_ELIGIBLE_EVIDENCE

    monkeypatch.setattr(resolver, "resolve", AsyncMock(return_value=prior_candidates))
    ranked = await service.search(query, race_scope, _LEX)
    assert [item.evidence.scope.version.version_id for item in ranked.results] == [
        unknown.version_id
    ]


class _CharacterCounter:
    method = "synthetic-character-counter"
    kind: Literal["exact"] = "exact"

    def count(self, value: str) -> int:
        return len(value) + 2


class _SemanticProvider:
    def __init__(self) -> None:
        self.model = models().resolve("e5").model_copy(update={"input_limit": 64})
        self.config = InferenceConfig(
            runtime_version="synthetic", tokenizer_version="synthetic", numeric_version="synthetic"
        )
        self.tokenizer = _CharacterCounter()
        self.override: EmbeddingVector | None = None

    def embed_query(self, value: str) -> EmbeddingVector:
        if self.tokenizer.count(self.model.query_prefix + value) > self.model.input_limit:
            raise EmbeddingError(EmbeddingIssue.INPUT_LIMIT)
        return self.override or self.vector("a" * 64, 1.0, 0.0)

    def vector(self, segment: str, first: float, second: float) -> EmbeddingVector:
        return EmbeddingVector(
            model_id=self.model.model_id,
            segment_id=segment,
            dimensions=384,
            values=(first, second, *((0.0,) * 382)),
        )


async def test_semantic_best_segment_and_distinct_eligible_top_k(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    history = ExtractionHistory(sessions)
    resolver = ScopeResolver(catalog, history)
    store = EmbeddingStore(sessions)
    authority = EvidencePreparation(catalog, history)
    provider = _SemanticProvider()
    candidates = []
    ids_by_version: dict[str, tuple[str, ...]] = {}
    for access, body, coords in (
        (_PUBLIC, "Public wire settlement controls. " * 12, (1.0, 0.0)),
        (_PUBLIC, "Lower ranked public settlement guidance.", (0.6, 0.8)),
        (_INTERNAL, "Internal wire settlement controls.", (1.0, 0.0)),
    ):
        selection = await admitted_run(catalog, history, (phrase(body),), access=access)
        chunks = build_chunks(await authority.prepare(selection))
        inputs = prepare_passages(chunks, provider.model, provider.tokenizer)
        vectors = tuple(provider.vector(item.segment_id, *coords) for item in inputs)
        generation = await store.publish(chunks, provider.model, provider.config, inputs, vectors)
        candidates.append(target(selection, embedding=generation))
        ids_by_version[selection.version_id] = tuple(item.segment_id for item in inputs)
    service = RetrievalService(sessions, resolver, provider=provider)
    scope = _scope(*candidates)
    query = SearchQuery(text="wire settlement")
    result = await service.search(query, scope, _SEM)
    assert len(result.results) == 2 and result.diagnostics.excluded_targets == 1
    best, secondary = result.results
    assert best.evidence.scope.version.version_id == candidates[0].version_id
    assert len(ids_by_version[candidates[0].version_id]) > 2
    assert best.matching_segment_id == min(ids_by_version[candidates[0].version_id])
    assert secondary.evidence.scope.version.version_id == candidates[1].version_id
    assert (best.raw_score, secondary.raw_score) == pytest.approx((0.0, 0.4), abs=1e-6)
    assert RankedResults.model_validate_json(result.model_dump_json()) == result
    assert await service.search(query, scope, _SEM) == result

    with pytest.raises(RetrievalError, match=RetrievalIssue.QUERY_LIMIT):
        await service.search(SearchQuery(text="wire " * 80), scope, _SEM)
    provider.override = provider.vector("a" * 64, 1, 0).model_copy(
        update={"values": (float("nan"), *((0.0,) * 383))}
    )
    with pytest.raises(RetrievalError, match=RetrievalIssue.INVALID_QUERY_VECTOR):
        await service.search(query, scope, _SEM)
    provider.override = None
    wrong = candidates[0].model_copy(
        update={"embedding_generation_id": candidates[1].embedding_generation_id}
    )
    with pytest.raises(RetrievalError, match=RetrievalIssue.EVIDENCE_MISMATCH):
        await service.search(query, _scope(wrong), _SEM)
    previous_model = provider.model
    provider.model = previous_model.model_copy(update={"revision": "d" * 40})
    with pytest.raises(RetrievalError, match=RetrievalIssue.INCOMPATIBLE_GENERATION):
        await service.search(query, scope, _SEM)
    provider.model = previous_model
    original_tokenizer = provider.tokenizer
    provider.tokenizer = _CharacterCounter()
    provider.tokenizer.count = lambda value: len(value) + 3
    with pytest.raises(RetrievalError, match=RetrievalIssue.EVIDENCE_MISMATCH):
        await service.search(query, scope, _SEM)
    provider.tokenizer = original_tokenizer
    provider.config = provider.config.model_copy(update={"threads": 3})
    with pytest.raises(RetrievalError, match=RetrievalIssue.INCOMPATIBLE_GENERATION):
        await service.search(query, scope, _SEM)
    with pytest.raises(RetrievalError, match=RetrievalIssue.MODEL_UNAVAILABLE):
        await RetrievalService(sessions, resolver).search(query, scope, _SEM)


async def _publish_hybrid(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
    provider: _SemanticProvider,
    selection: EvidenceSelection,
    coords: tuple[float, float],
    *,
    semantic_config: ChunkingConfiguration = _CONFIG,
) -> CandidateSelection:
    history = ExtractionHistory(sessions)
    lexical = await LexicalIndex(sessions, ScopeResolver(catalog, history)).publish(
        selection, _CONFIG, LexicalConfiguration()
    )
    chunks = build_chunks(
        await EvidencePreparation(catalog, history).prepare(selection), semantic_config
    )
    inputs = prepare_passages(chunks, provider.model, provider.tokenizer)
    vectors = tuple(provider.vector(item.segment_id, *coords) for item in inputs)
    embedding = await EmbeddingStore(sessions).publish(
        chunks, provider.model, provider.config, inputs, vectors
    )
    return target(selection, lexical=lexical, embedding=embedding)


async def test_hybrid_both_branches_scope_top_k_and_table(
    catalog: DocumentCatalog, sessions: async_sessionmaker[AsyncSession]
) -> None:
    history = ExtractionHistory(sessions)
    resolver = ScopeResolver(catalog, history)
    provider = _SemanticProvider()
    table = Table(
        rows=(("Category", "Reserve"), ("Covered", "(£20.25)"), ("Other", "")),
        header_rows=1,
        footnotes=("Fictional table evidence.",),
    )
    public_runs = (
        await admitted_run(catalog, history, (phrase("Fictional settlement rule."),)),
        await admitted_run(catalog, history, (financial(table),)),
    )
    internal = await admitted_run(
        catalog,
        history,
        (phrase("Fictional settlement rule."), phrase("Covered Reserve. " * 15)),
        access=_INTERNAL,
    )
    selected = [
        await _publish_hybrid(catalog, sessions, provider, item, coords)
        for item, coords in zip(
            (*public_runs, internal), ((0.6, 0.8), (0.8, 0.6), (1.0, 0.0)), strict=True
        )
    ]
    service = HybridRetrievalService(RetrievalService(sessions, resolver, provider=provider))
    cfg = HybridConfiguration(lexical_depth=2, semantic_depth=2, limit=2)
    scope = _scope(*selected)
    query = SearchQuery(text="covered reserve")
    only_public = await service.search(query, scope, cfg)
    assert only_public == HybridResults.model_validate_json(only_public.model_dump_json())
    assert {hit.evidence.scope.version.version_id for hit in only_public.results} == {
        item.version_id for item in public_runs
    }
    assert only_public.diagnostics.candidate_union == 2
    for branch in (only_public.diagnostics.lexical, only_public.diagnostics.semantic):
        assert branch.retrieval is not None and branch.retrieval.excluded_targets == 1
    winner = only_public.results[0]
    assert winner.evidence.table is not None
    assert (
        winner.evidence.table.original == table
        and winner.evidence.table.source.page.page_number == 2
    )
    assert [item.rank for item in winner.contributions] == [1, 1]
    assert winner.fused_score == pytest.approx(2 / 61)
    broad = scope.model_copy(update={"permitted_access": frozenset({_PUBLIC, _INTERNAL})})
    wide = HybridConfiguration(lexical_depth=5, semantic_depth=5, limit=5, execution="concurrent")
    full = await service.search(query, broad, wide)
    assert full.results[0].evidence.scope.access is _INTERNAL
    assert len({hit.parent_chunk_id for hit in full.results}) == full.diagnostics.candidate_union
    same_text = await service.search(SearchQuery(text="settlement rule"), broad, wide)
    duplicates = [
        item
        for item in same_text.results
        if any(fragment.text == "Fictional settlement rule." for fragment in item.evidence.text)
    ]
    assert {item.evidence.scope.access for item in duplicates} == {_PUBLIC, _INTERNAL}
    lex_only = selected[0].model_copy(update={"embedding_generation_id": None})
    missing_coverage = await service.search(SearchQuery(text="settlement"), _scope(lex_only), cfg)
    assert missing_coverage.diagnostics.semantic.status is BranchStatus.EMPTY
    assert not missing_coverage.diagnostics.degraded and missing_coverage.results


async def test_hybrid_stale_between_ranking_and_release_and_historical_scope(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history = ExtractionHistory(sessions)
    provider = _SemanticProvider()
    resolver = ScopeResolver(catalog, history)
    backend = RetrievalService(sessions, resolver, provider=provider)
    service = HybridRetrievalService(backend)
    issued = {
        "published": {"state": "known", "value": "2020-04-01"},
        "effective_from": {"state": "known", "value": "2020-05-01"},
        "effective_until": {"state": "not_applicable"},
    }
    old = await admitted_run(
        catalog, history, (phrase("Fictional reserve evidence."),), dates=issued
    )
    selected = await _publish_hybrid(catalog, sessions, provider, old, (1.0, 0.0))
    root_version = await catalog.get_version(old.version_id)
    assert root_version is not None
    verify = backend.verify_evidence

    async def add_successor(*args: object) -> None:
        await admitted_run(
            catalog,
            history,
            (phrase("Replacement reserve evidence."),),
            source_id=root_version.manifest.version.document.source_id,
            document=root_version.manifest.version.document.document_key,
            rev="rev-2",
            supersedes="rev-1",
            dates={**issued, "effective_from": {"state": "known", "value": "2024-01-01"}},
        )
        await verify(*args)

    query = SearchQuery(text="reserve")
    cfg = HybridConfiguration()
    with monkeypatch.context() as patch:
        patch.setattr(backend, "verify_evidence", add_successor)
        with pytest.raises(RetrievalError, match=RetrievalIssue.STALE_EVIDENCE):
            await service.search(query, _scope(selected), cfg)
    assert not (await service.search(query, _scope(selected), cfg)).results
    prior = await service.search(query, _scope(selected, as_of=date(2022, 1, 1)), cfg)
    assert prior.results[0].evidence.scope.version.version_id == old.version_id
    assert not (await service.search(query, _scope(selected, as_of=date(2025, 1, 1)), cfg)).results


async def test_hybrid_generation_and_review_requirements_and_recovery(
    catalog: DocumentCatalog, sessions: async_sessionmaker[AsyncSession]
) -> None:
    history = ExtractionHistory(sessions)
    resolver = ScopeResolver(catalog, history)
    provider = _SemanticProvider()
    backend = RetrievalService(sessions, resolver, provider=provider)
    service = HybridRetrievalService(backend)
    cfg = HybridConfiguration(fallback="lexical_if_model_unavailable")
    query = SearchQuery(text="threshold")
    table = Table(rows=(("Fictional rate",), ("91.25%",)), header_rows=1)
    partial = await admitted_run(
        catalog,
        history,
        (phrase("Fictional threshold evidence."), financial(table, flagged=True)),
        status=ExtractionStatus.PARTIAL,
    )
    reviewed = partial.model_copy(update={"review_confirmed": True})
    selected = await _publish_hybrid(catalog, sessions, provider, reviewed, (1.0, 0.0))
    bad_scope = _scope(selected.model_copy(update={"review_confirmed": False}))
    assert not (await service.search(query, bad_scope, cfg)).results
    good_scope = _scope(selected)
    approved = await service.search(query, good_scope, cfg)
    assert approved.results and all(item.evidence.table is None for item in approved.results)
    flags = approved.results[0].evidence.scope.extraction_flags
    assert QualityFlag.TABLE_STRUCTURE_UNCERTAIN in flags
    assert (
        await service.search(SearchQuery(text="91.25%"), good_scope, cfg)
    ).diagnostics.lexical.status is BranchStatus.EMPTY
    broken = selected.model_copy(update={"embedding_generation_id": "0" * 64})
    with pytest.raises(RetrievalError, match=RetrievalIssue.GENERATION_MISSING):
        await service.search(query, _scope(broken), cfg)
    failed = await admitted_run(catalog, history, (), status=ExtractionStatus.FAILED)
    forged_run = selected.model_copy(update={"run_id": failed.run_id})
    with pytest.raises(RetrievalError, match=RetrievalIssue.EVIDENCE_MISMATCH):
        await service.search(query, _scope(forged_run), cfg)
    invalid_candidate = selected.model_copy(
        update={"run_id": failed.run_id, "version_id": failed.version_id}
    )
    assert not (await service.search(query, _scope(invalid_candidate), cfg)).results
    other = await _publish_hybrid(
        catalog,
        sessions,
        provider,
        reviewed,
        (1.0, 0.0),
        semantic_config=ChunkingConfiguration(overlap_tokens=24),
    )
    with pytest.raises(RetrievalError, match=RetrievalIssue.INCOMPATIBLE_GENERATION):
        await service.search(query, _scope(other), cfg)
    fallback = HybridRetrievalService(RetrievalService(sessions, resolver))
    degraded = await fallback.search(query, good_scope, cfg)
    assert (
        degraded.diagnostics.degraded
        and degraded.diagnostics.semantic.failure is RetrievalIssue.MODEL_UNAVAILABLE
    )
    assert degraded.results[0].evidence == approved.results[0].evidence
    assert await service.search(query, good_scope, cfg) == approved


async def test_hybrid_exact_guard_respects_authorized_index_coverage(
    catalog: DocumentCatalog, sessions: async_sessionmaker[AsyncSession]
) -> None:
    history = ExtractionHistory(sessions)
    provider = _SemanticProvider()
    resolver = ScopeResolver(catalog, history)
    cases = [
        await admitted_run(
            catalog, history, (phrase(f"Fictional POL-RSK-{suffix}, reference."),), access=access
        )
        for suffix, access in (("19", _PUBLIC), ("91", _PUBLIC), ("11", _INTERNAL))
    ]
    exact, near, internal = [
        await _publish_hybrid(catalog, sessions, provider, item, coords)
        for item, coords in zip(cases, ((0.6, 0.8), (1.0, 0.0), (1.0, 0.0)), strict=True)
    ]
    hybrid = HybridRetrievalService(RetrievalService(sessions, resolver, provider=provider))
    scope = _scope(exact, near, internal)
    config = HybridConfiguration(exact_reference_guard=True)
    query = SearchQuery(text="POL-RSK-19")
    ordinary = await hybrid.search(query, scope, HybridConfiguration())
    assert len(ordinary.results) == 2
    guarded = await hybrid.search(query, scope, config)
    assert guarded.diagnostics.exact_reference_applied
    assert [item.evidence.scope.version.version_id for item in guarded.results] == [
        exact.version_id
    ]
    absent = await hybrid.search(SearchQuery(text="POL-RSK-11"), scope, config)
    assert absent.diagnostics.exact_reference_applied and not absent.results
    semantic_only = near.model_copy(update={"lexical_generation_id": None})
    uneven = await hybrid.search(query, _scope(exact, semantic_only), config)
    assert not uneven.diagnostics.exact_reference_applied and len(uneven.results) == 2


async def test_conflicting_lexical_fields_fail_safe_reconstruction(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history = ExtractionHistory(sessions)
    resolver = ScopeResolver(catalog, history)
    selection = await admitted_run(catalog, history, (phrase("Treasury collateral clearance"),))
    with monkeypatch.context() as controlled:
        controlled.setattr(
            "bankintel.retrieval.lexical_index.fields_for",
            lambda manifest, chunk: fields_for(manifest, chunk).model_copy(
                update={"source_labels": "non-authoritative labels"}
            ),
        )
        chosen = await LexicalIndex(sessions, resolver).publish(
            selection, _CONFIG, LexicalConfiguration()
        )
    service = RetrievalService(sessions, resolver)
    with pytest.raises(RetrievalError, match=RetrievalIssue.EVIDENCE_MISMATCH) as raised:
        await service.search(
            SearchQuery(text="collateral"), _scope(target(selection, lexical=chosen)), _LEX
        )
    assert "Treasury" not in str(raised.value)
