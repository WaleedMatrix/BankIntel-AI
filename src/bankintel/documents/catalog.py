"""Durable source, manifest and rights registration for trusted internal callers."""

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal

from sqlalchemy import RowMapping, Select, and_, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.documents.artifact_store import (
    ArtifactError,
    ArtifactIssue,
    LocalArtifactStore,
    StoredArtifact,
)
from bankintel.documents.identity import DocumentIdentity, DocumentVersionIdentity
from bankintel.documents.manifest import (
    DateFact,
    IngestionManifest,
    Label,
    MediaType,
    RedistributionApproval,
    RightsStatus,
    SourceEntry,
)
from bankintel.documents.persistence import PersistenceError, PersistenceIssue, transaction
from bankintel.documents.persistence_schema import artifacts, documents, rights, sources, versions
from bankintel.documents.validation import AcceptedInput, same_version_metadata


@dataclass(frozen=True)
class VersionRecord:
    manifest: IngestionManifest
    artifact: StoredArtifact
    accepted_at: datetime
    predecessor_id: str | None


@dataclass(frozen=True)
class ArtifactReconciliation:
    orphan_candidates: tuple[str, ...]
    missing_referenced: tuple[str, ...]
    unreadable: tuple[str, ...]


class TrustedRightsDecision(RedistributionApproval):
    status: Literal[RightsStatus.APPROVED, RightsStatus.DENIED]
    reviewer_ref: Label


def _source(row: RowMapping) -> SourceEntry:
    return SourceEntry.model_validate_json(
        json.dumps({key: row[key] for key in ("source_id", "kind", "institution", "public_origin")})
    )


def _identity(row: RowMapping) -> DocumentIdentity:
    return DocumentIdentity(source_id=row["source_id"], document_key=row["document_key"])


def _version_query() -> Select[tuple[Any, ...]]:
    predecessor = versions.alias("predecessor")
    return select(
        versions,
        documents.c.source_id,
        documents.c.document_key,
        artifacts.c.size_bytes,
        predecessor.c.version_key.label("predecessor_key"),
    ).select_from(
        versions.join(documents, versions.c.document_id == documents.c.document_id)
        .join(artifacts, versions.c.artifact_sha256 == artifacts.c.sha256)
        .outerjoin(predecessor, versions.c.predecessor_id == predecessor.c.version_id)
    )


def _record(row: RowMapping) -> VersionRecord:
    def fact(state: str, value: str) -> dict[str, str | None]:
        day: date | None = row[value]
        return {"state": row[state], "value": day.isoformat() if day is not None else None}

    identity = DocumentVersionIdentity(document=_identity(row), version_key=row["version_key"])
    manifest = IngestionManifest.model_validate_json(
        json.dumps(
            {
                "schema_version": row["schema_version"],
                "version": identity.model_dump(mode="json"),
                "title": row["title"],
                "institution": row["institution"],
                "provenance": row["provenance"],
                "access": row["access"],
                "rights": {
                    "status": row["claimed_rights"],
                    "decision_ref": row["claimed_decision_ref"],
                },
                "dates": {
                    "published": fact("publication_state", "publication_date"),
                    "effective_from": fact("start_state", "effective_from"),
                    "effective_until": fact("end_state", "effective_until"),
                },
                "lifecycle": row["lifecycle"],
                "supersedes": row["predecessor_key"],
                "relative_path": row["staging_path"],
                "media_type": row["media_type"],
                "content_sha256": row["artifact_sha256"],
            }
        )
    )
    return VersionRecord(
        manifest=manifest,
        artifact=StoredArtifact(row["artifact_sha256"], row["size_bytes"]),
        accepted_at=row["accepted_at"].astimezone(UTC),
        predecessor_id=row["predecessor_id"],
    )


async def _version(session: AsyncSession, version_id: str) -> VersionRecord | None:
    row = (
        (await session.execute(_version_query().where(versions.c.version_id == version_id)))
        .mappings()
        .one_or_none()
    )
    return _record(row) if row is not None else None


class DocumentCatalog:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], store: LocalArtifactStore
    ) -> None:
        self._sessions = sessions
        self._store = store

    async def register_source(self, entry: SourceEntry) -> SourceEntry:
        async with transaction(self._sessions) as session:
            await session.execute(
                insert(sources)
                .values(**entry.model_dump(mode="json"))
                .on_conflict_do_nothing(index_elements=[sources.c.source_id])
            )
            row = (
                (
                    await session.execute(
                        select(sources).where(sources.c.source_id == entry.source_id)
                    )
                )
                .mappings()
                .one()
            )
            registered = _source(row)
            if registered != entry:
                raise PersistenceError(PersistenceIssue.SOURCE_CONFLICT)
            return registered

    async def get_source(self, source_id: str) -> SourceEntry | None:
        async with transaction(self._sessions) as session:
            row = (
                (await session.execute(select(sources).where(sources.c.source_id == source_id)))
                .mappings()
                .one_or_none()
            )
            return _source(row) if row is not None else None

    async def get_document(self, document_id: str) -> DocumentIdentity | None:
        async with transaction(self._sessions) as session:
            row = (
                (
                    await session.execute(
                        select(documents).where(documents.c.document_id == document_id)
                    )
                )
                .mappings()
                .one_or_none()
            )
            return _identity(row) if row is not None else None

    async def get_version(self, version_id: str) -> VersionRecord | None:
        async with transaction(self._sessions) as session:
            return await self.get_version_in(session, version_id)

    async def get_version_in(self, session: AsyncSession, version_id: str) -> VersionRecord | None:
        return await _version(session, version_id)

    async def register_version(self, intake: AcceptedInput, content: bytes) -> VersionRecord:
        """Register a verified snapshot with protected lineage and first-record semantics."""
        async with transaction(self._sessions) as session:
            return await self.register_version_in(session, intake, content)

    async def register_version_in(
        self, session: AsyncSession, intake: AcceptedInput, content: bytes
    ) -> VersionRecord:
        manifest = intake.manifest
        if manifest.media_type not in {MediaType.PDF, MediaType.TEXT}:
            raise PersistenceError(PersistenceIssue.UNSUPPORTED_MEDIA)
        identity = manifest.version
        document = identity.document
        source_row = (
            (
                await session.execute(
                    select(sources).where(sources.c.source_id == document.source_id)
                )
            )
            .mappings()
            .one_or_none()
        )
        if source_row is None:
            raise PersistenceError(PersistenceIssue.UNKNOWN_SOURCE)
        if not manifest.matches_source(_source(source_row)):
            raise PersistenceError(PersistenceIssue.SOURCE_MISMATCH)

        await session.execute(
            insert(documents)
            .values(
                document_id=document.document_id,
                source_id=document.source_id,
                document_key=document.document_key,
            )
            .on_conflict_do_nothing(index_elements=[documents.c.document_id])
        )
        # Serialize all version changes for this logical document, including its first version.
        (
            await session.execute(
                select(documents.c.document_id)
                .where(documents.c.document_id == document.document_id)
                .with_for_update()
            )
        ).scalar_one()
        previous = await _version(session, identity.version_id)
        if previous is not None:
            if not same_version_metadata(previous.manifest, manifest):
                raise PersistenceError(PersistenceIssue.VERSION_CONFLICT)
            artifact = await asyncio.to_thread(
                self._store.publish, manifest.content_sha256, content
            )
            if previous.artifact != artifact:
                raise ArtifactError(ArtifactIssue.INTEGRITY)
            return previous

        predecessor_id: str | None = None
        if manifest.supersedes is not None:
            predecessor_id = DocumentVersionIdentity(
                document=document, version_key=manifest.supersedes
            ).version_id
            valid = await session.scalar(
                select(versions.c.version_id).where(
                    versions.c.version_id == predecessor_id,
                    versions.c.document_id == document.document_id,
                )
            )
            if valid is None:
                raise PersistenceError(PersistenceIssue.INVALID_SUPERSESSION)
        elif (
            await session.scalar(
                select(versions.c.version_id).where(
                    versions.c.document_id == document.document_id,
                    versions.c.predecessor_id.is_(None),
                )
            )
            is not None
        ):
            raise PersistenceError(PersistenceIssue.INVALID_SUPERSESSION)

        artifact = await asyncio.to_thread(self._store.publish, manifest.content_sha256, content)
        await session.execute(
            insert(artifacts)
            .values(sha256=artifact.sha256, size_bytes=artifact.size_bytes)
            .on_conflict_do_nothing(index_elements=[artifacts.c.sha256])
        )
        actual_size = await session.scalar(
            select(artifacts.c.size_bytes).where(artifacts.c.sha256 == artifact.sha256)
        )
        if actual_size != artifact.size_bytes:
            raise ArtifactError(ArtifactIssue.INTEGRITY)
        await session.execute(insert(versions).values(**_version_values(manifest, predecessor_id)))
        recorded = await _version(session, identity.version_id)
        if recorded is None:
            raise PersistenceError(PersistenceIssue.DATABASE_FAILURE)
        return recorded

    async def version_history(self, document_id: str) -> tuple[VersionRecord, ...]:
        async with transaction(self._sessions) as session:
            rows = (
                await session.execute(
                    _version_query()
                    .where(versions.c.document_id == document_id)
                    .order_by(versions.c.accepted_at, versions.c.version_id)
                )
            ).mappings()
            return tuple(_record(row) for row in rows)

    async def successors(self, version_id: str) -> tuple[VersionRecord, ...]:
        async with transaction(self._sessions) as session:
            rows = (
                await session.execute(
                    _version_query()
                    .where(versions.c.predecessor_id == version_id)
                    .order_by(versions.c.accepted_at, versions.c.version_id)
                )
            ).mappings()
            return tuple(_record(row) for row in rows)

    async def effective_candidates(self, document_id: str, on: date) -> tuple[VersionRecord, ...]:
        """Return review candidates using declared bounds. End dates are exclusive."""
        successor = versions.alias("dated_successor")
        superseded_by_date = (
            select(successor.c.version_id)
            .where(
                successor.c.predecessor_id == versions.c.version_id,
                successor.c.effective_from <= on,
            )
            .exists()
        )
        statement = (
            _version_query()
            .where(
                versions.c.document_id == document_id,
                versions.c.lifecycle == "active",
                versions.c.effective_from <= on,
                or_(
                    versions.c.end_state == "not_applicable",
                    and_(versions.c.end_state == "known", versions.c.effective_until > on),
                ),
                ~superseded_by_date,
            )
            .order_by(versions.c.effective_from, versions.c.version_id)
        )
        async with transaction(self._sessions) as session:
            rows = (await session.execute(statement)).mappings()
            return tuple(_record(row) for row in rows)

    async def read_artifact(self, version_id: str) -> bytes:
        record = await self.get_version(version_id)
        if record is None:
            raise PersistenceError(PersistenceIssue.VERSION_NOT_FOUND)
        return await self.read_verified_artifact(record)

    async def read_verified_artifact(self, record: VersionRecord) -> bytes:
        content = await asyncio.to_thread(self._store.read, record.artifact.sha256)
        if len(content) != record.artifact.size_bytes:
            raise ArtifactError(ArtifactIssue.INTEGRITY)
        return content

    async def orphan_candidates(self) -> tuple[str, ...]:
        published = await asyncio.to_thread(self._store.published_keys)
        async with transaction(self._sessions) as session:
            referenced = set(
                (await session.scalars(select(versions.c.artifact_sha256).distinct())).all()
            )
            return tuple(key for key in published if key not in referenced)

    async def reconcile_artifacts(self) -> ArtifactReconciliation:
        published = await asyncio.to_thread(self._store.published_keys)
        async with transaction(self._sessions) as session:
            referenced = dict(
                (digest, size)
                for digest, size in (
                    await session.execute(
                        select(artifacts.c.sha256, artifacts.c.size_bytes)
                        .join(versions, versions.c.artifact_sha256 == artifacts.c.sha256)
                        .distinct()
                    )
                )
            )

        def inspect() -> ArtifactReconciliation:
            orphans: list[str] = []
            missing: list[str] = []
            unreadable: list[str] = []
            for key in sorted(set(published) | referenced.keys()):
                try:
                    content = self._store.read(key)
                except ArtifactError as error:
                    if error.issue is ArtifactIssue.NOT_FOUND and key in referenced:
                        missing.append(key)
                    else:
                        unreadable.append(key)
                    continue
                if key not in referenced:
                    orphans.append(key)
                elif len(content) != referenced[key]:
                    unreadable.append(key)
            return ArtifactReconciliation(tuple(orphans), tuple(missing), tuple(unreadable))

        return await asyncio.to_thread(inspect)

    async def record_trusted_decision(self, decision: TrustedRightsDecision) -> int:
        version_id = decision.version.version_id
        async with transaction(self._sessions) as session:
            digest = await session.scalar(
                select(versions.c.artifact_sha256)
                .where(versions.c.version_id == version_id)
                .with_for_update()
            )
            if digest != decision.content_sha256:
                raise PersistenceError(PersistenceIssue.RIGHTS_MISMATCH)

            fields = decision.model_dump(mode="json", exclude={"version"})
            existing = (
                (
                    await session.execute(
                        select(rights).where(
                            rights.c.version_id == version_id,
                            rights.c.decision_ref == decision.decision_ref,
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                if any(existing[key] != value for key, value in fields.items()):
                    raise PersistenceError(PersistenceIssue.RIGHTS_CONFLICT)
                return int(existing["decision_id"])
            return int(
                (
                    await session.execute(
                        insert(rights)
                        .values(version_id=version_id, **fields)
                        .returning(rights.c.decision_id)
                    )
                ).scalar_one()
            )

    async def allows_redistribution(self, version_id: str) -> bool:
        async with transaction(self._sessions) as session:
            record = await _version(session, version_id)
            if record is None:
                return False
            decision = (
                (
                    await session.execute(
                        select(rights)
                        .where(rights.c.version_id == version_id)
                        .order_by(rights.c.decision_id.desc())
                        .limit(1)
                    )
                )
                .mappings()
                .one_or_none()
            )
            if decision is None or decision["status"] != RightsStatus.APPROVED:
                return False
            return record.manifest.allows_redistribution(
                RedistributionApproval(
                    version=record.manifest.version,
                    content_sha256=decision["content_sha256"],
                    decision_ref=decision["decision_ref"],
                )
            )


def _version_values(manifest: IngestionManifest, predecessor_id: str | None) -> dict[str, object]:
    def date_fields(fact: DateFact, state: str, value: str) -> dict[str, object]:
        return {state: fact.state.value, value: fact.value}

    return {
        "version_id": manifest.version.version_id,
        "document_id": manifest.version.document.document_id,
        "version_key": manifest.version.version_key,
        "predecessor_id": predecessor_id,
        "artifact_sha256": manifest.content_sha256,
        "schema_version": manifest.schema_version,
        "title": manifest.title,
        "institution": manifest.institution,
        "provenance": manifest.provenance.model_dump(mode="json"),
        "access": manifest.access.value,
        "claimed_rights": manifest.rights.status.value,
        "claimed_decision_ref": manifest.rights.decision_ref,
        **date_fields(manifest.dates.published, "publication_state", "publication_date"),
        **date_fields(manifest.dates.effective_from, "start_state", "effective_from"),
        **date_fields(manifest.dates.effective_until, "end_state", "effective_until"),
        "lifecycle": manifest.lifecycle.value,
        "staging_path": manifest.relative_path,
        "media_type": manifest.media_type,
    }
