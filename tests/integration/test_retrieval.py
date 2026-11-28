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
