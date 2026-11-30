"""Write once and reconstruct extraction evidence from physical page and block rows."""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)
from sqlalchemy import RowMapping, Select, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.documents.extraction import (
    ContentBlock,
    ExtractionResult,
    ExtractionStatus,
    PageAssessment,
)
from bankintel.documents.identity import Contract, DocumentIdentity, DocumentVersionIdentity
from bankintel.documents.manifest import Label
from bankintel.documents.ocr_engine import OcrLimits
from bankintel.documents.pdf import PdfLimits
from bankintel.documents.pdf_ranges import MAX_PAGES, PROFILE
from bankintel.documents.persistence import PersistenceError, PersistenceIssue, transaction
from bankintel.documents.persistence_schema import blocks, documents, pages, runs, versions


class EngineVersion(Contract):
    name: Label
    version: Label


class OcrVersion(EngineVersion):
    language_data: Label


class ExtractionConfiguration(Contract):
    pdf: PdfLimits
    ocr: OcrLimits | None = None
    native_profile: Literal["reviewed-native-ranges-v1"] | None = None
    required_table_pages: tuple[Annotated[int, Field(ge=1, le=100)], ...] = ()

    @model_validator(mode="after")
    def validate_required_pages(self) -> Self:
        if self.native_profile is not None and (self.ocr is not None or self.pdf != PdfLimits()):
            raise ValueError("The reviewed native profile uses fixed limits and no OCR")
        if self.required_table_pages != tuple(sorted(set(self.required_table_pages))):
            raise ValueError("Required table pages must be unique and increasing")
        return self

    @model_serializer(mode="wrap")
    def serialize_configuration(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        snapshot: dict[str, Any] = handler(self)
        if not self.required_table_pages:
            # Old job and run fingerprints cover exactly the original fields.
            snapshot.pop("required_table_pages", None)
        if self.native_profile is None:
            snapshot.pop("native_profile", None)
        return snapshot

    @property
    def sha256(self) -> str:
        snapshot = json.dumps(
            self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        return hashlib.sha256(snapshot.encode("utf-8")).hexdigest()


class ExtractionAttempt(Contract):
    run_id: UUID
    schema_version: Literal[1] = 1
    parser: EngineVersion
    ocr: OcrVersion | None = None
    configuration: ExtractionConfiguration
    started_at: AwareDatetime
    completed_at: AwareDatetime
    result: ExtractionResult

    @model_validator(mode="after")
    def validate_attempt(self) -> Self:
        if self.completed_at < self.started_at:
            raise ValueError("Completion precedes extraction start")
        limit = MAX_PAGES if self.configuration.native_profile == PROFILE else 100
        if (self.result.page_count or 0) > limit or max(
            _page_numbers(self.result), default=0
        ) > limit:
            raise ValueError("Physical page count exceeds the stored result limit")
        return self


@dataclass(frozen=True)
class RunSummary:
    run_id: UUID
    status: ExtractionStatus
    started_at: datetime
    completed_at: datetime
    configuration_sha256: str


@dataclass(frozen=True)
class PhysicalPage:
    page_number: int
    assessment: PageAssessment | None


def _page_numbers(result: ExtractionResult) -> set[int]:
    numbers = set(range(1, (result.page_count or 0) + 1))
    numbers.update(block.source_page.page_number for block in result.blocks)
    numbers.update(error.page_number for error in result.errors if error.page_number is not None)
    return numbers


def _header_query() -> Select[tuple[Any, ...]]:
    return (
        select(runs, versions.c.version_key, documents.c.source_id, documents.c.document_key)
        .select_from(
            runs.join(versions, runs.c.version_id == versions.c.version_id).join(
                documents, versions.c.document_id == documents.c.document_id
            )
        )
        .where(runs.c.sealed.is_(True))
    )


def _block_data(row: RowMapping) -> dict[str, object]:
    return {
        "source_page": {"page_number": row["page_number"], "region": row["region"]},
        "section_path": row["section_path"],
        "block_type": row["block_type"],
        "method": row["method"],
        "text": row["body"],
        "table": row["table_data"],
        "quality_flags": row["quality_flags"],
        "confidence": row["confidence"],
    }


def _block_values(run_id: UUID, i: int, block: ContentBlock) -> dict[str, object]:
    payload = block.model_dump(mode="json")
    return {
        "run_id": run_id,
        "ordinal": i,
        "page_number": block.source_page.page_number,
        "block_type": payload["block_type"],
        "method": payload["method"],
        "body": payload["text"],
        "section_path": payload["section_path"],
        "region": payload["source_page"]["region"],
        "table_data": payload["table"],
        "quality_flags": payload["quality_flags"],
        "confidence": payload["confidence"],
    }


async def _block_rows(session: AsyncSession, run_id: UUID) -> tuple[RowMapping, ...]:
    rows = (
        await session.execute(
            select(blocks).where(blocks.c.run_id == run_id).order_by(blocks.c.ordinal)
        )
    ).mappings()
    return tuple(rows)


async def _read_run(session: AsyncSession, run_id: UUID) -> ExtractionAttempt | None:
    row = (
        (await session.execute(_header_query().where(runs.c.run_id == run_id)))
        .mappings()
        .one_or_none()
    )
    if row is None:
        return None

    assessments = (
        await session.scalars(
            select(pages.c.assessment)
            .where(pages.c.run_id == run_id, pages.c.assessment.is_not(None))
            .order_by(pages.c.page_number)
        )
    ).all()
    block_data = [_block_data(block) for block in await _block_rows(session, run_id)]
    identity = DocumentVersionIdentity(
        document=DocumentIdentity(source_id=row["source_id"], document_key=row["document_key"]),
        version_key=row["version_key"],
    )
    attempt = ExtractionAttempt.model_validate_json(
        json.dumps(
            {
                "run_id": str(run_id),
                "schema_version": row["schema_version"],
                "parser": {"name": row["parser_name"], "version": row["parser_version"]},
                "ocr": None
                if row["ocr_name"] is None
                else {
                    "name": row["ocr_name"],
                    "version": row["ocr_version"],
                    "language_data": row["language_data"],
                },
                "configuration": row["config"],
                "started_at": row["started_at"].astimezone(UTC).isoformat(),
                "completed_at": row["completed_at"].astimezone(UTC).isoformat(),
                "result": {
                    "version": identity.model_dump(mode="json"),
                    "page_count": row["page_count"],
                    "status": row["status"],
                    "blocks": block_data,
                    "errors": row["errors"],
                    "pages": assessments,
                    "quality_flags": row["quality_flags"],
                },
            }
        )
    )
    if attempt.configuration.sha256 != row["config_sha256"]:
        raise PersistenceError(PersistenceIssue.DATABASE_FAILURE)
    return attempt


def _run_values(attempt: ExtractionAttempt) -> dict[str, object]:
    return {
        "run_id": attempt.run_id,
        "version_id": attempt.result.version.version_id,
        "schema_version": attempt.schema_version,
        "parser_name": attempt.parser.name,
        "parser_version": attempt.parser.version,
        "ocr_name": attempt.ocr.name if attempt.ocr else None,
        "ocr_version": attempt.ocr.version if attempt.ocr else None,
        "language_data": attempt.ocr.language_data if attempt.ocr else None,
        "config": attempt.configuration.model_dump(mode="json"),
        "config_sha256": attempt.configuration.sha256,
        "started_at": attempt.started_at.astimezone(UTC),
        "completed_at": attempt.completed_at.astimezone(UTC),
        "status": attempt.result.status.value,
        "page_count": attempt.result.page_count,
        "errors": [error.model_dump(mode="json") for error in attempt.result.errors],
        "quality_flags": [flag.value for flag in attempt.result.quality_flags],
    }


class ExtractionHistory:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def save(self, attempt: ExtractionAttempt) -> ExtractionAttempt:
        """Publish a complete historical attempt or replay exactly the original run."""
        async with transaction(self._sessions) as session:
            return await self.save_in(session, attempt)

    async def save_in(self, session: AsyncSession, attempt: ExtractionAttempt) -> ExtractionAttempt:
        version_id = attempt.result.version.version_id
        if (
            await session.scalar(
                select(versions.c.version_id).where(versions.c.version_id == version_id)
            )
            is None
        ):
            raise PersistenceError(PersistenceIssue.VERSION_NOT_FOUND)
        new = await session.scalar(
            insert(runs)
            .values(**_run_values(attempt))
            .on_conflict_do_nothing(index_elements=[runs.c.run_id])
            .returning(runs.c.run_id)
        )
        if new is None:
            existing = await _read_run(session, attempt.run_id)
            if existing is None or existing != attempt:
                raise PersistenceError(PersistenceIssue.RUN_CONFLICT)
            return existing

        assessments = {
            page.page_number: page.model_dump(mode="json") for page in attempt.result.pages
        }
        page_records = [
            {
                "run_id": attempt.run_id,
                "page_number": number,
                "assessment": assessments.get(number),
            }
            for number in sorted(_page_numbers(attempt.result))
        ]
        if page_records:
            await session.execute(insert(pages), page_records)
        if attempt.result.blocks:
            await session.execute(
                insert(blocks),
                [
                    _block_values(attempt.run_id, i, block)
                    for i, block in enumerate(attempt.result.blocks)
                ],
            )
        await session.execute(
            update(runs).where(runs.c.run_id == attempt.run_id).values(sealed=True)
        )
        stored = await _read_run(session, attempt.run_id)
        if stored is None:
            raise PersistenceError(PersistenceIssue.DATABASE_FAILURE)
        return stored

    async def get_run(self, run_id: UUID) -> ExtractionAttempt | None:
        async with transaction(self._sessions) as session:
            return await _read_run(session, run_id)

    async def history(self, version_id: str) -> tuple[RunSummary, ...]:
        async with transaction(self._sessions) as session:
            rows = (
                await session.execute(
                    select(
                        runs.c.run_id,
                        runs.c.status,
                        runs.c.started_at,
                        runs.c.completed_at,
                        runs.c.config_sha256,
                    )
                    .where(runs.c.version_id == version_id, runs.c.sealed.is_(True))
                    .order_by(runs.c.completed_at, runs.c.run_id)
                )
            ).mappings()
            return tuple(
                RunSummary(
                    row["run_id"],
                    ExtractionStatus(row["status"]),
                    row["started_at"].astimezone(UTC),
                    row["completed_at"].astimezone(UTC),
                    row["config_sha256"],
                )
                for row in rows
            )

    async def get_page(self, run_id: UUID, number: int) -> PhysicalPage | None:
        async with transaction(self._sessions) as session:
            row = (
                (
                    await session.execute(
                        select(pages).where(pages.c.run_id == run_id, pages.c.page_number == number)
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return None
            assessment = (
                PageAssessment.model_validate_json(json.dumps(row["assessment"]))
                if row["assessment"] is not None
                else None
            )
            return PhysicalPage(number, assessment)

    async def ordered_blocks(self, run_id: UUID) -> tuple[ContentBlock, ...]:
        async with transaction(self._sessions) as session:
            return tuple(
                ContentBlock.model_validate_json(json.dumps(_block_data(row)))
                for row in await _block_rows(session, run_id)
            )
