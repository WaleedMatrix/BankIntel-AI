"""Internal lexical and semantic retrieval with authoritative parent reconstruction."""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from time import perf_counter
from typing import Any

from pydantic import ValidationError
from sqlalchemy import RowMapping, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.documents.persistence import PersistenceError, transaction
from bankintel.embeddings.contracts import (
    EmbeddingError,
    EmbeddingIssue,
    EmbeddingVector,
    GenerationKey,
)
from bankintel.embeddings.index import InputDescriptor
from bankintel.embeddings.inputs import prepare_passages
from bankintel.embeddings.runtime import OfflineEmbeddingProvider
from bankintel.embeddings.schema import generations
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.contracts import Chunk, ChunkingConfiguration, ChunkSet
from bankintel.retrieval.evidence import EvidenceRejected
from bankintel.retrieval.lexical_index import LexicalKey, profile_from_row
from bankintel.retrieval.lexical_schema import lexical_generations
from bankintel.retrieval.lexical_terms import fields_for
from bankintel.retrieval.scope import ScopedEvidence, ScopeResolver
from bankintel.retrieval.search_contracts import (
    EvidenceReference,
    RankedResults,
    RetrievalDiagnostics,
    RetrievalError,
    RetrievalIssue,
    RetrievalResult,
    SearchConfiguration,
    SearchMethod,
    SearchQuery,
    TableEvidence,
    TrustedRetrievalScope,
)
from bankintel.retrieval.search_sql import (
    has_search_terms,
    lexical_query,
    lexical_ranking,
    semantic_ranking,
)
from bankintel.retrieval.validation import ChunkValidationError


@dataclass(frozen=True)
class RetrievalTimings:
    scope_ms: float
    embedding_ms: float
    ranking_ms: float
    reconstruction_ms: float
    total_ms: float


@dataclass(frozen=True)
class _IndexedEvidence:
    scoped: ScopedEvidence
    chunks: ChunkSet
    parents: dict[str, Chunk]


def _build_indexed(
    scoped: ScopedEvidence, config: ChunkingConfiguration, indexed_on: date | None
) -> ChunkSet:
    # The request date establishes current eligibility; the index date preserves its
    # historical chunk fingerprint for the same accepted version and sealed run.
    prepared = replace(
        scoped.prepared, scope=scoped.prepared.scope.model_copy(update={"as_of": indexed_on})
    )
    return build_chunks(prepared, config)


def _evidence(indexed: _IndexedEvidence, chunk: Chunk) -> EvidenceReference:
    payload = chunk.payload
    table = None
    if payload.table is not None:
        source = payload.table.source
        original = indexed.scoped.prepared.result.blocks[source.block_index].table
        if original is None:
            raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH)
        table = TableEvidence(
            source=source,
            original=original,
            parent_rows=payload.table.row_span,
            parent_notes=payload.table.note_span,
        )
    return EvidenceReference(
        scope=indexed.scoped.prepared.scope,
        title=indexed.scoped.version.manifest.title,
        section_path=payload.section_path,
        text=payload.text,
        table=table,
    )


class RetrievalService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        resolver: ScopeResolver,
        *,
        provider: OfflineEmbeddingProvider | None = None,
    ) -> None:
        self._sessions = sessions
        self._resolver = resolver
        self._provider = provider

    async def search(
        self,
        query: SearchQuery,
        scope: TrustedRetrievalScope | None,
        configuration: SearchConfiguration,
        *,
        measurements: Callable[[RetrievalTimings], None] | None = None,
    ) -> RankedResults:
        if not isinstance(scope, TrustedRetrievalScope):
            raise RetrievalError(RetrievalIssue.INVALID_SCOPE)
        try:
            scope = TrustedRetrievalScope.model_validate(scope.model_dump())
        except ValidationError:
            raise RetrievalError(RetrievalIssue.INVALID_SCOPE) from None
        started = perf_counter()
        indexed: dict[str, _IndexedEvidence] = {}
        stats = [0.0, 0.0, 0.0, 0.0]
        issue = RetrievalIssue.EMPTY_QUERY
        hits: tuple[RetrievalResult, ...] = ()
        try:
            if query.text.strip():
                issue, hits = await self._execute(query, scope, configuration, indexed, stats)
        except PersistenceError:
            raise RetrievalError(RetrievalIssue.DATABASE_FAILURE) from None
        except (ChunkValidationError, EvidenceRejected, ValidationError):
            raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH) from None
        if measurements is not None:
            measurements(
                RetrievalTimings(
                    stats[0], stats[1], stats[2], stats[3], (perf_counter() - started) * 1000
                )
            )
        return RankedResults(
            configuration=configuration,
            results=hits,
            diagnostics=RetrievalDiagnostics(
                selected_targets=len(scope.targets),
                eligible_generations=len(indexed),
                eligible_parents=len(
                    {parent for entry in indexed.values() for parent in entry.parents}
                ),
                excluded_targets=len(scope.targets) - len(indexed),
                issue=issue if not hits else None,
            ),
        )

    async def _execute(
        self,
        query: SearchQuery,
        scope: TrustedRetrievalScope,
        config: SearchConfiguration,
        indexed: dict[str, _IndexedEvidence],
        stats: list[float],
    ) -> tuple[RetrievalIssue, tuple[RetrievalResult, ...]]:
        begin = perf_counter()
        candidates = await self._resolver.resolve(scope)
        if not candidates:
            stats[0] = (perf_counter() - begin) * 1000
            return RetrievalIssue.NO_ELIGIBLE_EVIDENCE, ()
        if config.method is SearchMethod.SEMANTIC and self._provider is None:
            raise RetrievalError(RetrievalIssue.MODEL_UNAVAILABLE)
        async with transaction(self._sessions) as session:
            indexed.update(await self._indexes(session, candidates, config))
            stats[0] = (perf_counter() - begin) * 1000
            allowed = tuple(indexed)
            if config.lexical is not None:
                query_expression = lexical_query(query.text, config.lexical)
                before_rank = perf_counter()
                if not await has_search_terms(session, query_expression):
                    stats[2] = (perf_counter() - before_rank) * 1000
                    return RetrievalIssue.NO_SEARCH_TERMS, ()
                statement = lexical_ranking(
                    query_expression, config.lexical, scope, allowed, config.limit
                )
            else:
                before_embedding = perf_counter()
                vector = await self._query_vector(query.text)
                stats[1] = (perf_counter() - before_embedding) * 1000
                before_rank = perf_counter()
                assert self._provider is not None
                statement = semantic_ranking(
                    vector, self._provider.config.sha256, scope, allowed, config.limit
                )
            rows = tuple((await session.execute(statement)).mappings().all())
            stats[2] = (perf_counter() - before_rank) * 1000

        begin = perf_counter()
        hits = await asyncio.to_thread(self._reconstruct, rows, indexed, config)
        stats[3] = (perf_counter() - begin) * 1000
        return RetrievalIssue.NO_MATCHES, hits

    async def _indexes(
        self,
        session: AsyncSession,
        candidates: tuple[ScopedEvidence, ...],
        cfg: SearchConfiguration,
    ) -> dict[str, _IndexedEvidence]:
        table = lexical_generations if cfg.lexical is not None else generations
        selected = {
            candidate.target.lexical_generation_id
            if cfg.lexical is not None
            else candidate.target.embedding_generation_id: candidate
            for candidate in candidates
        }
        if None in selected or len(selected) != len(candidates):
            raise RetrievalError(RetrievalIssue.GENERATION_MISSING)
        result = (
            (
                await session.execute(
                    select(table).where(table.c.generation_id.in_(tuple(selected)), table.c.sealed)
                )
            )
            .mappings()
            .all()
        )
        if len(result) != len(selected):
            raise RetrievalError(RetrievalIssue.GENERATION_MISSING)
        entries = {}
        for row in result:
            generation = row["generation_id"]
            scoped = selected[generation]
            prepared = scoped.prepared.scope
            if (
                row["version_id"] != scoped.target.version_id
                or row["run_id"] != scoped.target.run_id
                or row["access"] != prepared.access.value
                or row["review_confirmed"] != prepared.review_confirmed
            ):
                raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH)
            self._check_generation(row, cfg)
            chunk_cfg = ChunkingConfiguration.model_validate_json(
                json.dumps(row["chunk_configuration"])
            )
            chunks = await asyncio.to_thread(_build_indexed, scoped, chunk_cfg, row["as_of"])
            if (
                chunks.chunk_set_id != row["chunk_set_id"]
                or chunks.payload.evidence_sha256 != row["evidence_sha256"]
                or (
                    cfg.lexical is not None
                    and len(chunks.payload.chunks) != row["expected_parents"]
                )
            ):
                raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH)
            entries[generation] = _IndexedEvidence(
                scoped, chunks, {chunk.chunk_id: chunk for chunk in chunks.payload.chunks}
            )
        return entries

    def _check_generation(self, row: RowMapping, cfg: SearchConfiguration) -> None:
        base = dict(
            version_id=row["version_id"], run_id=row["run_id"], chunk_set_id=row["chunk_set_id"]
        )
        if cfg.lexical is not None:
            profile = profile_from_row(row)
            if profile != cfg.lexical or row["profile_sha256"] != profile.sha256:
                raise RetrievalError(RetrievalIssue.INCOMPATIBLE_GENERATION)
            expected = LexicalKey(**base, profile_sha256=profile.sha256).generation_id
        else:
            provider = self._provider
            assert provider is not None
            if (
                provider.model.repository != "intfloat/e5-small-v2"
                or row["model_id"] != provider.model.model_id
                or row["configuration_sha256"] != provider.config.sha256
                or row["inference_configuration"] != provider.config.model_dump(mode="json")
            ):
                raise RetrievalError(RetrievalIssue.INCOMPATIBLE_GENERATION)
            expected = GenerationKey(
                **base, model_id=provider.model.model_id, inference_sha256=provider.config.sha256
            ).generation_id
        if row["generation_id"] != expected:
            raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH)

    async def _query_vector(self, query: str) -> EmbeddingVector:
        provider = self._provider
        assert provider is not None
        try:
            raw = await asyncio.to_thread(provider.embed_query, query)
            vector = EmbeddingVector.model_validate(raw.model_dump())
        except EmbeddingError as exc:
            issue = (
                RetrievalIssue.QUERY_LIMIT
                if exc.issue is EmbeddingIssue.INPUT_LIMIT
                else RetrievalIssue.INVALID_QUERY_VECTOR
                if exc.issue is EmbeddingIssue.INVALID_VECTOR
                else RetrievalIssue.MODEL_UNAVAILABLE
            )
            raise RetrievalError(issue) from None
        except ValidationError:
            raise RetrievalError(RetrievalIssue.INVALID_QUERY_VECTOR) from None
        if (
            vector.model_id != provider.model.model_id
            or vector.dimensions != provider.model.dimensions
        ):
            raise RetrievalError(RetrievalIssue.INVALID_QUERY_VECTOR)
        return vector

    def _reconstruct(
        self,
        rows: tuple[RowMapping, ...],
        indexed: dict[str, _IndexedEvidence],
        cfg: SearchConfiguration,
    ) -> tuple[RetrievalResult, ...]:
        output = []
        prepared_inputs: dict[str, dict[str, InputDescriptor]] = {}
        for rank, row in enumerate(rows, 1):
            generation, parent = row["generation_id"], row["parent_chunk_id"]
            index = indexed[generation]
            chunk = index.parents.get(parent)
            if chunk is None:
                raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH)
            model = self._provider
            identifiers: dict[str, Any] = {}
            if cfg.lexical is None:
                assert model is not None
                if generation not in prepared_inputs:
                    try:
                        prepared_inputs[generation] = {
                            item.segment_id: InputDescriptor.from_input(item)
                            for item in prepare_passages(index.chunks, model.model, model.tokenizer)
                        }
                    except EmbeddingError:
                        raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH) from None
                segment_id = row["segment_id"]
                matched = prepared_inputs[generation].get(segment_id)
                if (
                    matched is None
                    or matched.parent_chunk_id != parent
                    or matched.input_sha256 != row["input_sha256"]
                    or matched.model_dump(mode="json") != row["descriptor"]
                ):
                    raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH)
                identifiers = dict(
                    matching_segment_id=segment_id,
                    model_id=model.model.model_id,
                    inference_sha256=model.config.sha256,
                )
            elif fields_for(index.scoped.version.manifest, chunk).sha256 != row["fields_sha256"]:
                raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH)
            output.append(
                RetrievalResult(
                    rank=rank,
                    generation_id=generation,
                    parent_chunk_id=parent,
                    raw_score=float(row["score"]),
                    score_kind="ts_rank_cd" if cfg.lexical is not None else "cosine_distance",
                    configuration=cfg,
                    evidence=_evidence(index, chunk),
                    **identifiers,
                )
            )
        return tuple(output)
