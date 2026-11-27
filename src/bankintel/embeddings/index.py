"""Publish and reconstruct immutable vector generations in the existing PostgreSQL catalog."""

import asyncio
import json
import math
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import RowMapping, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.documents.identity import Contract, Sha256
from bankintel.documents.manifest import AccessClassification
from bankintel.documents.persistence import transaction
from bankintel.embeddings.contracts import (
    EmbeddingError,
    EmbeddingIssue,
    EmbeddingVector,
    GenerationKey,
    InferenceConfig,
    Location,
    ModelInput,
    ModelSpec,
    TableLocation,
)
from bankintel.embeddings.inputs import prepare_passages
from bankintel.embeddings.runtime import OfflineEmbeddingProvider
from bankintel.embeddings.schema import generations, models, segments
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.contracts import ChunkingConfiguration, ChunkSet
from bankintel.retrieval.evidence import EvidencePreparation, EvidenceSelection

MAX_SEGMENTS = 50_000
_REPLAY_TOLERANCE = 1e-5


class InputDescriptor(Contract):
    segment_id: Sha256
    parent_chunk_id: Sha256
    sequence: int
    input_sha256: Sha256
    tokens: int
    original_text: tuple[Location, ...]
    table: tuple[TableLocation, ...]
    context_omitted: bool

    @classmethod
    def from_input(cls, item: ModelInput) -> "InputDescriptor":
        if item.parent_chunk_id is None or item.kind != "passage":
            raise EmbeddingError(EmbeddingIssue.INVALID_INPUT)
        return cls(
            segment_id=item.segment_id,
            parent_chunk_id=item.parent_chunk_id,
            sequence=item.sequence,
            input_sha256=item.input_sha256,
            tokens=item.tokens,
            original_text=item.original_text,
            table=item.table,
            context_omitted=item.context_omitted,
        )


@dataclass(frozen=True)
class StoredGeneration:
    key: GenerationKey
    model: ModelSpec
    inference: InferenceConfig
    chunk_configuration: ChunkingConfiguration
    evidence_sha256: str
    access: AccessClassification
    selection: EvidenceSelection
    created_at: datetime
    inputs: tuple[InputDescriptor, ...]
    vectors: tuple[EmbeddingVector, ...]


def _model_from_row(row: RowMapping) -> ModelSpec:
    return ModelSpec.model_validate_json(json.dumps(row["spec"]))


def _key(chunks: ChunkSet, model: ModelSpec, inference: InferenceConfig) -> GenerationKey:
    scope = chunks.payload.scope
    return GenerationKey(
        chunk_set_id=chunks.chunk_set_id,
        model_id=model.model_id,
        inference_sha256=inference.sha256,
        version_id=scope.version.version_id,
        run_id=scope.extraction_run_id,
    )


def _prepared(
    chunks: ChunkSet,
    model: ModelSpec,
    inputs: tuple[ModelInput, ...],
    vectors: tuple[EmbeddingVector, ...],
) -> tuple[InputDescriptor, ...]:
    parents = {chunk.chunk_id for chunk in chunks.payload.chunks}
    if (
        not parents
        or not 1 <= len(inputs) <= MAX_SEGMENTS
        or len(inputs) != len(vectors)
        or {item.parent_chunk_id for item in inputs} != parents
        or chunks != ChunkSet.seal(chunks.payload)
        or (chunks.payload.scope.review_required and not chunks.payload.scope.review_confirmed)
    ):
        raise EmbeddingError(EmbeddingIssue.INVALID_INPUT)
    result = []
    next_sequence: dict[str, int] = {}
    for item, vector in zip(inputs, vectors, strict=True):
        descriptor = InputDescriptor.from_input(item)
        parent = descriptor.parent_chunk_id
        if (
            item.model_id != model.model_id
            or item.tokens > model.input_limit
            or item.sequence != next_sequence.get(parent, 0)
            or vector.model_id != model.model_id
            or vector.segment_id != item.segment_id
            or vector.dimensions != model.dimensions
        ):
            raise EmbeddingError(EmbeddingIssue.INVALID_INPUT)
        next_sequence[parent] = item.sequence + 1
        result.append(descriptor)
    return tuple(result)


class EmbeddingStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def publish(
        self,
        chunks: ChunkSet,
        model: ModelSpec,
        inference: InferenceConfig,
        inputs: tuple[ModelInput, ...],
        vectors: tuple[EmbeddingVector, ...],
    ) -> str:
        key = _key(chunks, model, inference)
        scope = chunks.payload.scope
        descriptors = _prepared(chunks, model, inputs, vectors)
        data = dict(
            generation_id=key.generation_id,
            model_id=key.model_id,
            version_id=key.version_id,
            run_id=key.run_id,
            chunk_set_id=key.chunk_set_id,
            evidence_sha256=chunks.payload.evidence_sha256,
            configuration_sha256=key.inference_sha256,
            chunk_configuration=chunks.payload.configuration.model_dump(mode="json"),
            inference_configuration=inference.model_dump(mode="json"),
            access=scope.access.value,
            as_of=scope.as_of,
            review_confirmed=scope.review_confirmed,
            expected_segments=len(descriptors),
        )
        async with transaction(self._sessions) as session:
            await session.execute(
                insert(models)
                .values(
                    model_id=key.model_id,
                    dimensions=model.dimensions,
                    spec=model.model_dump(mode="json"),
                )
                .on_conflict_do_nothing(index_elements=[models.c.model_id])
            )
            model_row = (
                (await session.execute(select(models).where(models.c.model_id == key.model_id)))
                .mappings()
                .one()
            )
            if _model_from_row(model_row) != model or model_row["dimensions"] != model.dimensions:
                raise EmbeddingError(EmbeddingIssue.GENERATION_CONFLICT)
            created = await session.scalar(
                insert(generations)
                .values(**data)
                .on_conflict_do_nothing(index_elements=[generations.c.generation_id])
                .returning(generations.c.generation_id)
            )
            if created is None:
                existing = await self._load(session, key.generation_id)
                if (
                    existing is None
                    or existing.key != key
                    or existing.model != model
                    or existing.evidence_sha256 != chunks.payload.evidence_sha256
                    or existing.chunk_configuration != chunks.payload.configuration
                    or existing.inference != inference
                    or existing.access != scope.access
                    or existing.selection.as_of != scope.as_of
                    or existing.selection.review_confirmed != scope.review_confirmed
                    or existing.inputs != descriptors
                    or not all(
                        math.isclose(a, b, rel_tol=0, abs_tol=_REPLAY_TOLERANCE)
                        for previous, proposed in zip(existing.vectors, vectors, strict=True)
                        for a, b in zip(previous.values, proposed.values, strict=True)
                    )
                ):
                    raise EmbeddingError(EmbeddingIssue.GENERATION_CONFLICT)
            else:
                await session.execute(
                    insert(segments),
                    [
                        dict(
                            generation_id=key.generation_id,
                            ordinal=ordinal,
                            model_id=key.model_id,
                            segment_id=data.segment_id,
                            parent_chunk_id=data.parent_chunk_id,
                            dimensions=vector.dimensions,
                            input_sha256=data.input_sha256,
                            descriptor=data.model_dump(mode="json"),
                            embedding=list(vector.values),
                        )
                        for ordinal, (data, vector) in enumerate(
                            zip(descriptors, vectors, strict=True)
                        )
                    ],
                )
                await session.execute(
                    update(generations)
                    .where(generations.c.generation_id == key.generation_id)
                    .values(sealed=True)
                )
        return key.generation_id

    async def load(self, generation_id: str) -> StoredGeneration | None:
        async with transaction(self._sessions) as session:
            return await self._load(session, generation_id)

    @staticmethod
    async def _load(session: AsyncSession, generation_id: str) -> StoredGeneration | None:
        header = (
            (
                await session.execute(
                    select(generations, models.c.spec)
                    .join(models, generations.c.model_id == models.c.model_id)
                    .where(generations.c.generation_id == generation_id, generations.c.sealed)
                )
            )
            .mappings()
            .one_or_none()
        )
        if header is None:
            return None
        model = _model_from_row(header)
        inference = InferenceConfig.model_validate_json(
            json.dumps(header["inference_configuration"])
        )
        key = GenerationKey(
            model_id=model.model_id,
            inference_sha256=inference.sha256,
            version_id=header["version_id"],
            run_id=header["run_id"],
            chunk_set_id=header["chunk_set_id"],
        )
        access = AccessClassification(header["access"])
        entries = (
            (
                await session.execute(
                    select(segments)
                    .where(segments.c.generation_id == generation_id)
                    .order_by(segments.c.ordinal)
                )
            )
            .mappings()
            .all()
        )
        inputs = tuple(
            InputDescriptor.model_validate_json(json.dumps(row["descriptor"])) for row in entries
        )
        if (
            key.generation_id != generation_id
            or key.model_id != header["model_id"]
            or key.inference_sha256 != header["configuration_sha256"]
            or len(inputs) != header["expected_segments"]
            or any(
                item.segment_id != row["segment_id"]
                or item.input_sha256 != row["input_sha256"]
                or item.parent_chunk_id != row["parent_chunk_id"]
                or row["ordinal"] != ordinal
                for ordinal, (item, row) in enumerate(zip(inputs, entries, strict=True))
            )
        ):
            raise EmbeddingError(EmbeddingIssue.GENERATION_CONFLICT)
        return StoredGeneration(
            key=key,
            model=model,
            inference=inference,
            evidence_sha256=header["evidence_sha256"],
            chunk_configuration=ChunkingConfiguration.model_validate_json(
                json.dumps(header["chunk_configuration"])
            ),
            access=access,
            created_at=header["created_at"],
            selection=EvidenceSelection(
                version_id=key.version_id,
                run_id=key.run_id,
                permitted_access=frozenset({access}),
                as_of=header["as_of"],
                review_confirmed=header["review_confirmed"],
            ),
            inputs=inputs,
            vectors=tuple(
                EmbeddingVector(
                    model_id=row["model_id"],
                    segment_id=row["segment_id"],
                    dimensions=row["dimensions"],
                    values=tuple(float(value) for value in row["embedding"]),
                )
                for row in entries
            ),
        )

    async def exact_distances(
        self,
        query: EmbeddingVector,
        *,
        generation_ids: frozenset[str],
        permitted_access: frozenset[AccessClassification],
        limit: int = 10,
    ) -> tuple[tuple[str, float], ...]:
        """Validation-only ranking within an explicit authorized generation set and model space."""
        if not 1 <= limit <= 100:
            raise EmbeddingError(EmbeddingIssue.INVALID_INPUT)
        if not generation_ids or not permitted_access:
            return ()
        distance = segments.c.embedding.cosine_distance(list(query.values))
        nearest = (
            select(segments.c.parent_chunk_id, func.min(distance).label("distance"))
            .join(generations, segments.c.generation_id == generations.c.generation_id)
            .where(
                generations.c.sealed,
                generations.c.generation_id.in_(generation_ids),
                generations.c.access.in_(tuple(access.value for access in permitted_access)),
                segments.c.model_id == query.model_id,
                segments.c.dimensions == query.dimensions,
            )
            .group_by(segments.c.parent_chunk_id)
            .subquery()
        )
        statement = (
            select(nearest.c.parent_chunk_id, nearest.c.distance)
            .order_by(nearest.c.distance, nearest.c.parent_chunk_id)
            .limit(limit)
        )
        async with transaction(self._sessions) as session:
            return tuple((row[0], float(row[1])) for row in await session.execute(statement))


class EmbeddingIndexer:
    def __init__(self, evidence: EvidencePreparation, store: EmbeddingStore) -> None:
        self._evidence = evidence
        self._store = store

    async def _chunks(
        self, selection: EvidenceSelection, configuration: ChunkingConfiguration
    ) -> ChunkSet:
        accepted = await self._evidence.prepare(selection)
        return await asyncio.to_thread(build_chunks, accepted, configuration)

    async def publish(
        self,
        selection: EvidenceSelection,
        configuration: ChunkingConfiguration,
        provider: OfflineEmbeddingProvider,
    ) -> str:
        chunks = await self._chunks(selection, configuration)
        inputs = await asyncio.to_thread(
            prepare_passages, chunks, provider.model, provider.tokenizer
        )
        vectors = await asyncio.to_thread(provider.embed_many, inputs)
        return await self._store.publish(chunks, provider.model, provider.config, inputs, vectors)

    async def reconstruct(
        self,
        generation_id: str,
        selection: EvidenceSelection,
        provider: OfflineEmbeddingProvider,
    ) -> tuple[ChunkSet, tuple[ModelInput, ...]]:
        stored = await self._store.load(generation_id)
        if stored is None:
            raise EmbeddingError(EmbeddingIssue.GENERATION_NOT_FOUND)
        if (
            (selection.version_id, selection.run_id, selection.as_of, selection.review_confirmed)
            != (
                stored.key.version_id,
                stored.key.run_id,
                stored.selection.as_of,
                stored.selection.review_confirmed,
            )
            or stored.access not in selection.permitted_access
            or stored.model != provider.model
            or stored.inference != provider.config
        ):
            raise EmbeddingError(EmbeddingIssue.GENERATION_CONFLICT)
        chunks = await self._chunks(selection, stored.chunk_configuration)
        inputs = await asyncio.to_thread(
            prepare_passages, chunks, provider.model, provider.tokenizer
        )
        if (
            chunks.chunk_set_id != stored.key.chunk_set_id
            or tuple(map(InputDescriptor.from_input, inputs)) != stored.inputs
        ):
            raise EmbeddingError(EmbeddingIssue.GENERATION_CONFLICT)
        return chunks, inputs
