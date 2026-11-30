"""Disposable PostgreSQL exercises for versioned embeddings and exact pgvector distance."""

import asyncio
import math
import statistics
from datetime import UTC, datetime
from time import perf_counter
from typing import Literal
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.evidence_eligibility import EvidenceIssue
from bankintel.documents.extraction import (
    BlockType,
    ContentBlock,
    ExtractionError,
    ExtractionErrorCode,
    ExtractionMethod,
    ExtractionResult,
    ExtractionStatus,
    SourcePage,
)
from bankintel.documents.extraction_history import (
    EngineVersion,
    ExtractionAttempt,
    ExtractionConfiguration,
    ExtractionHistory,
)
from bankintel.documents.manifest import AccessClassification
from bankintel.documents.pdf import PdfLimits
from bankintel.embeddings.contracts import (
    EmbeddingError,
    EmbeddingIssue,
    EmbeddingVector,
    InferenceConfig,
    ModelInput,
)
from bankintel.embeddings.index import EmbeddingIndexer, EmbeddingStore
from bankintel.embeddings.inputs import prepare_passages
from bankintel.embeddings.schema import generations, segments
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.contracts import ChunkingConfiguration
from bankintel.retrieval.evidence import EvidencePreparation, EvidenceRejected, EvidenceSelection
from scripts.provision_embedding import models as registry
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
# Imported fixtures keep the same isolated database and tuning as the catalog suite.
_FIXTURES = (anyio_backend, catalog, migrated_database, root, sessions)


class _Counter:
    method = "test"
    kind: Literal["exact"] = "exact"

    def count(self, text: str) -> int:
        return len(text.split()) + 2


class _SyntheticProvider:
    def __init__(self, threads: int = 2, revision: str | None = None) -> None:
        self.model = registry().resolve("e5")
        if revision:
            self.model = self.model.model_copy(update={"revision": revision})
        self.config = InferenceConfig(
            runtime_version="test",
            tokenizer_version="test",
            numeric_version="test",
            threads=threads,
        )
        self.tokenizer = _Counter()

    def embed_many(self, inputs: tuple[ModelInput, ...]) -> tuple[EmbeddingVector, ...]:
        return tuple(
            EmbeddingVector(
                model_id=self.model.model_id,
                segment_id=item.segment_id,
                dimensions=384,
                values=(
                    (1.0, 0.0, *((0.0,) * 382)) if index % 2 == 0 else (0.6, 0.8, *((0.0,) * 382))
                ),
            )
            for index, item in enumerate(inputs)
        )


async def _accepted(
    catalog: DocumentCatalog,
    history: ExtractionHistory,
    *,
    access: AccessClassification = AccessClassification.INTERNAL,
    state: ExtractionStatus = ExtractionStatus.COMPLETE,
) -> tuple[EvidenceSelection, ExtractionAttempt]:
    source = await catalog.register_source(trusted_source())
    version = (
        await catalog.register_version(*admitted(source, access=access.value))
    ).manifest.version
    stamp = datetime.now(UTC)
    error = ExtractionError(code=ExtractionErrorCode.TABLE_REQUIRED, page_number=1)
    blocks = (
        ()
        if state is ExtractionStatus.FAILED
        else tuple(
            ContentBlock(
                source_page=SourcePage(page_number=page),
                section_path=(section,),
                block_type=BlockType.PARAGRAPH,
                method=ExtractionMethod.NATIVE,
                text=f"Fictional authorized controls for {section}.",
            )
            for page, section in ((1, "Settlement"), (2, "Escalation"))
        )
    )
    attempt = await history.save(
        ExtractionAttempt(
            run_id=uuid4(),
            parser=EngineVersion(name="test", version="1"),
            started_at=stamp,
            completed_at=stamp,
            configuration=ExtractionConfiguration(pdf=PdfLimits()),
            result=ExtractionResult(
                version=version,
                page_count=2,
                status=state,
                blocks=blocks,
                errors=() if state is ExtractionStatus.COMPLETE else (error,),
            ),
        )
    )
    return EvidenceSelection(
        version_id=version.version_id, run_id=attempt.run_id, permitted_access=frozenset({access})
    ), attempt


async def test_versioned_atomic_concurrent_embedding_publication(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    history = ExtractionHistory(sessions)
    selection, attempt = await _accepted(catalog, history)
    store = EmbeddingStore(sessions)
    evidence = EvidencePreparation(catalog, history)
    indexer = EmbeddingIndexer(evidence, store)
    provider = _SyntheticProvider()
    configuration = ChunkingConfiguration()
    # Exercise worker orchestration with deterministic vectors; the dedicated model tests
    # exercise the authentic provider.
    pair = await asyncio.gather(
        *(indexer.publish(selection, configuration, provider) for _ in range(2))
    )
    generation_id = pair[0]
    assert pair[0] == pair[1]
    persisted = await store.load(generation_id)
    assert persisted is not None
    assert persisted.model == provider.model and persisted.key.version_id == selection.version_id
    assert persisted.key.run_id == attempt.run_id
    assert persisted.access is AccessClassification.INTERNAL
    assert persisted.selection == selection
    original, inputs = await indexer.reconstruct(generation_id, selection, provider)
    assert original.chunk_set_id == persisted.key.chunk_set_id
    assert {entry.parent_chunk_id for entry in persisted.inputs} == {
        c.chunk_id for c in original.payload.chunks
    }
    assert tuple(entry.input_sha256 for entry in persisted.inputs) == tuple(
        item.input_sha256 for item in inputs
    )
    assert await history.get_run(attempt.run_id) == attempt
    assert await store.load("f" * 64) is None

    other = _SyntheticProvider(threads=3)
    new_model = _SyntheticProvider(revision="f" * 40)
    new_ids = [
        await indexer.publish(selection, configuration, candidate)
        for candidate in (other, new_model)
    ]
    assert len({generation_id, *new_ids}) == 3
    replaced = await store.load(new_ids[1])
    assert replaced is not None and replaced.model.model_id != persisted.model.model_id
    assert await store.load(generation_id) == persisted

    vectors = provider.embed_many(inputs)
    close = (
        vectors[0].model_copy(
            update={
                "values": (math.sqrt(1 - 1e-12), 1e-6, *((0.0,) * 382)),
            }
        ),
        *vectors[1:],
    )
    assert (
        await store.publish(original, provider.model, provider.config, inputs, close)
        == generation_id
    )
    shifted = vectors[0].model_copy(update={"values": (0.0, 1.0, *((0.0,) * 382))})
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.GENERATION_CONFLICT):
        await store.publish(
            original, provider.model, provider.config, inputs, (shifted, *vectors[1:])
        )
    wrong_model = vectors[0].model_copy(update={"model_id": new_model.model.model_id})
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.INVALID_INPUT):
        await store.publish(
            original, provider.model, provider.config, inputs, (wrong_model, *vectors[1:])
        )
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.GENERATION_CONFLICT):
        await indexer.reconstruct(
            generation_id, selection.model_copy(update={"permitted_access": frozenset()}), provider
        )

    async with sessions() as session:
        assert await session.scalar(text("SELECT count(*) FROM embedding_models")) >= 2
        header = (
            (
                await session.execute(
                    select(generations).where(generations.c.generation_id == generation_id)
                )
            )
            .mappings()
            .one()
        )
        row = (
            (
                await session.execute(
                    select(segments).where(
                        segments.c.generation_id == generation_id, segments.c.ordinal == 0
                    )
                )
            )
            .mappings()
            .one()
        )
    pending = dict(header)
    pending.update(generation_id="b" * 64, sealed=False)
    with pytest.raises(DBAPIError, match="published completely"):
        async with sessions.begin() as session:
            await session.execute(insert(generations).values(**pending))
    assert await store.load("b" * 64) is None
    pending.update(generation_id="c" * 64)
    invalid = dict(row)
    invalid.update(generation_id="c" * 64, embedding=[1.0, 0.0])
    with pytest.raises(DBAPIError):
        async with sessions.begin() as session:
            await session.execute(insert(generations).values(**pending))
            await session.execute(insert(segments).values(**invalid))
    assert await store.load("c" * 64) is None
    with pytest.raises(DBAPIError, match="immutable"):
        async with sessions.begin() as session:
            await session.execute(
                update(generations)
                .where(generations.c.generation_id == generation_id)
                .values(sealed=False)
            )


async def test_vector_exact_cosine_scope_and_model_separation(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    history = ExtractionHistory(sessions)
    store = EmbeddingStore(sessions)
    service = EvidencePreparation(catalog, history)
    provider = _SyntheticProvider()
    other = _SyntheticProvider(revision="e" * 40)
    generation_ids = []
    trusted_parents = []
    for access, runtime in (
        (AccessClassification.PUBLIC, provider),
        (AccessClassification.INTERNAL, provider),
        (AccessClassification.PUBLIC, other),
    ):
        selection, _ = await _accepted(catalog, history, access=access)
        chunks = build_chunks(await service.prepare(selection))
        inputs = prepare_passages(chunks, runtime.model, runtime.tokenizer)
        generation_ids.append(
            await store.publish(
                chunks, runtime.model, runtime.config, inputs, runtime.embed_many(inputs)
            )
        )
        trusted_parents.append(tuple(chunk.chunk_id for chunk in chunks.payload.chunks))
    query = EmbeddingVector(
        model_id=provider.model.model_id,
        segment_id="1" * 64,
        dimensions=384,
        values=(1.0, *((0.0,) * 383)),
    )
    params = dict(
        generation_ids=frozenset(generation_ids),
        permitted_access=frozenset({AccessClassification.PUBLIC}),
    )
    found = await store.exact_distances(query, **params)
    assert tuple(parent for parent, _ in found) == trusted_parents[0]
    assert tuple(distance for _, distance in found) == pytest.approx((0.0, 0.4), abs=1e-6)
    assert (
        await store.exact_distances(
            query, generation_ids=frozenset(), permitted_access=params["permitted_access"]
        )
        == ()
    )
    durations = []
    for _ in range(20):
        before = perf_counter()
        await store.exact_distances(query, **params)
        durations.append((perf_counter() - before) * 1000)
    async with sessions() as session:
        size = await session.scalar(
            text("SELECT pg_relation_size('ix_embedding_generations_space')")
        )
        pool = await session.scalar(text("SELECT pg_relation_size('evidence_embeddings')"))
    print(
        f"VECTOR_BENCH eligible=2 total=6 samples=20 median_ms={statistics.median(durations):.3f} "
        f"btree_bytes={size} heap_bytes={pool}"
    )


@pytest.mark.parametrize(
    ("state", "issue"),
    [
        (ExtractionStatus.FAILED, EvidenceIssue.FAILED_EXTRACTION),
        (ExtractionStatus.PARTIAL, EvidenceIssue.REVIEW_REQUIRED),
    ],
)
async def test_indexing_reuses_evidence_gate(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
    state: ExtractionStatus,
    issue: EvidenceIssue,
) -> None:
    history = ExtractionHistory(sessions)
    selection, _ = await _accepted(catalog, history, state=state)
    store = EmbeddingStore(sessions)
    service = EmbeddingIndexer(EvidencePreparation(catalog, history), store)
    with pytest.raises(EvidenceRejected, match=issue):
        await service.publish(selection, ChunkingConfiguration(), _SyntheticProvider())
    if state is ExtractionStatus.PARTIAL:
        approved = selection.model_copy(update={"review_confirmed": True})
        ident = await service.publish(approved, ChunkingConfiguration(), _SyntheticProvider())
        stored = await store.load(ident)
        assert stored is not None and stored.selection.review_confirmed
