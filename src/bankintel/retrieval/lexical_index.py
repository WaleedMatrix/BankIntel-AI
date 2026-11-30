"""Publish immutable lexical derivatives from explicitly selected evidence."""

import asyncio
import json
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    RowMapping,
    cast,
    func,
    literal,
    literal_column,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import REGCONFIG, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.documents.identity import Contract, Sha256
from bankintel.documents.persistence import PersistenceError, transaction
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.contracts import ChunkingConfiguration, fingerprint
from bankintel.retrieval.evidence import EvidenceRejected, EvidenceSelection
from bankintel.retrieval.lexical_schema import lexical_entries, lexical_generations
from bankintel.retrieval.lexical_terms import LexicalFields, fields_for
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import (
    CandidateSelection,
    LexicalConfiguration,
    RetrievalError,
    RetrievalIssue,
    TrustedRetrievalScope,
)


class LexicalKey(Contract):
    version_id: Sha256
    run_id: UUID
    chunk_set_id: Sha256
    profile_sha256: Sha256

    @property
    def generation_id(self) -> str:
        return fingerprint("bankintel:lexical-generation:v1", self)


def search_vector(fields: LexicalFields, profile: LexicalConfiguration) -> ColumnElement[Any]:
    dictionary = cast(literal(profile.dictionary), REGCONFIG)
    vector: ColumnElement[Any] = func.to_tsvector(dictionary, "")
    for weight, content in fields.channels():
        vector = vector.op("||")(
            func.setweight(func.to_tsvector(dictionary, content), literal_column(f"'{weight}'"))
        )
    if profile.exact_references:
        reference = func.to_tsvector(
            cast(literal("simple"), REGCONFIG), " ".join(fields.reference_tokens())
        )
        vector = vector.op("||")(func.setweight(reference, literal_column("'A'")))
    return vector


def profile_from_row(row: RowMapping) -> LexicalConfiguration:
    return LexicalConfiguration.model_validate_json(json.dumps(row["profile"]))


class LexicalIndex:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], resolver: ScopeResolver) -> None:
        self._sessions = sessions
        self._resolver = resolver

    async def publish(
        self,
        selection: EvidenceSelection,
        chunking: ChunkingConfiguration,
        profile: LexicalConfiguration,
    ) -> str:
        target = CandidateSelection(
            version_id=selection.version_id,
            run_id=selection.run_id,
            review_confirmed=selection.review_confirmed,
        )
        try:
            scope = TrustedRetrievalScope(
                permitted_access=selection.permitted_access,
                targets=(target,),
                as_of=selection.as_of,
            )
            scoped = await self._resolver.resolve_one(scope, target)
            if scoped is None:
                raise RetrievalError(RetrievalIssue.NO_ELIGIBLE_EVIDENCE)
            chunks = await asyncio.to_thread(build_chunks, scoped.prepared, chunking)
            entries = [
                (chunk.chunk_id, fields_for(scoped.version.manifest, chunk))
                for chunk in chunks.payload.chunks
            ]
            if not 1 <= len(entries) <= 50_000:
                raise RetrievalError(RetrievalIssue.NO_ELIGIBLE_EVIDENCE)
            key = LexicalKey(
                version_id=selection.version_id,
                run_id=selection.run_id,
                chunk_set_id=chunks.chunk_set_id,
                profile_sha256=profile.sha256,
            )
            evidence = scoped.prepared.scope
            header = dict(
                generation_id=key.generation_id,
                version_id=key.version_id,
                run_id=key.run_id,
                chunk_set_id=key.chunk_set_id,
                evidence_sha256=chunks.payload.evidence_sha256,
                chunk_configuration=chunking.model_dump(mode="json"),
                profile=profile.model_dump(mode="json"),
                profile_sha256=profile.sha256,
                access=evidence.access.value,
                as_of=evidence.as_of,
                review_confirmed=evidence.review_confirmed,
                expected_parents=len(entries),
            )
            async with transaction(self._sessions) as session:
                created = await session.scalar(
                    insert(lexical_generations)
                    .values(**header)
                    .on_conflict_do_nothing(index_elements=[lexical_generations.c.generation_id])
                    .returning(lexical_generations.c.generation_id)
                )
                if created is None:
                    await self._verify_replay(session, key.generation_id, header, entries, profile)
                else:
                    # Every parent is inserted inside the same transaction.
                    for ordinal, (parent, fields) in enumerate(entries):
                        await session.execute(
                            insert(lexical_entries).values(
                                generation_id=key.generation_id,
                                parent_chunk_id=parent,
                                ordinal=ordinal,
                                fields_sha256=fields.sha256,
                                search_vector=search_vector(fields, profile),
                            )
                        )
                    await session.execute(
                        update(lexical_generations)
                        .where(lexical_generations.c.generation_id == key.generation_id)
                        .values(sealed=True)
                    )
            return key.generation_id
        except EvidenceRejected:
            raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH) from None
        except PersistenceError:
            raise RetrievalError(RetrievalIssue.DATABASE_FAILURE) from None

    @staticmethod
    async def _verify_replay(
        session: AsyncSession,
        generation: str,
        expected: dict[str, Any],
        entries: list[tuple[str, LexicalFields]],
        profile: LexicalConfiguration,
    ) -> None:
        existing = (
            (
                await session.execute(
                    select(lexical_generations).where(
                        lexical_generations.c.generation_id == generation
                    )
                )
            )
            .mappings()
            .one()
        )
        if not existing["sealed"] or any(existing[key] != value for key, value in expected.items()):
            raise RetrievalError(RetrievalIssue.CONFLICT)
        for ordinal, (parent, fields) in enumerate(entries):
            matched = await session.scalar(
                select(lexical_entries.c.parent_chunk_id).where(
                    lexical_entries.c.generation_id == generation,
                    lexical_entries.c.ordinal == ordinal,
                    lexical_entries.c.parent_chunk_id == parent,
                    lexical_entries.c.fields_sha256 == fields.sha256,
                    lexical_entries.c.search_vector == search_vector(fields, profile),
                )
            )
            if matched != parent:
                raise RetrievalError(RetrievalIssue.CONFLICT)
