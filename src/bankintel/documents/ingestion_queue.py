"""PostgreSQL submission, leasing and atomic extraction finalization."""

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import RowMapping, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction import ExtractionStatus
from bankintel.documents.extraction_history import ExtractionConfiguration, ExtractionHistory
from bankintel.documents.ingestion_contracts import (
    Attempt,
    Claim,
    FailureCode,
    IngestionRequest,
    Job,
    JobStatus,
    Outcome,
    QueueError,
    QueueIssue,
    RetryPolicy,
)
from bankintel.documents.ingestion_schema import attempts, jobs
from bankintel.documents.persistence import PersistenceError, PersistenceIssue, transaction
from bankintel.documents.validation import AcceptedInput

_RUNNABLE = (JobStatus.QUEUED, JobStatus.RETRY_WAIT)


def _job(row: RowMapping) -> Job:
    configuration = ExtractionConfiguration.model_validate_json(json.dumps(row["configuration"]))
    if configuration.sha256 != row["configuration_sha256"]:
        raise PersistenceError(PersistenceIssue.DATABASE_FAILURE)
    return Job(
        job_id=row["job_id"],
        request=IngestionRequest(
            request_key=row["request_key"],
            version_id=row["version_id"],
            configuration=configuration,
            max_attempts=row["max_attempts"],
            scheduled_for=row["scheduled_for"],
            correlation_id=row["correlation_id"],
        ),
        status=JobStatus(row["status"]),
        created_at=row["created_at"].astimezone(UTC),
        available_at=row["available_at"].astimezone(UTC),
        attempt_count=row["attempt_count"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        result_run_id=row["result_run_id"],
        failure=FailureCode(row["failure"]) if row["failure"] else None,
    )


def _attempt(row: RowMapping) -> Attempt:
    return Attempt(
        job_id=row["job_id"],
        number=row["number"],
        worker_id=row["worker_id"],
        token=row["token"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        disposition=JobStatus(row["disposition"]) if row["disposition"] else None,
        failure=FailureCode(row["failure"]) if row["failure"] else None,
        result_run_id=row["result_run_id"],
        extraction_status=(
            ExtractionStatus(row["extraction_status"]) if row["extraction_status"] else None
        ),
    )


async def _now(session: AsyncSession) -> datetime:
    instant: datetime = (await session.execute(select(func.clock_timestamp()))).scalar_one()
    return instant.astimezone(UTC)


def _replay(row: RowMapping, request: IngestionRequest) -> Job:
    existing = _job(row)
    exclude = {"correlation_id"}
    if existing.request.model_dump(exclude=exclude) != request.model_dump(exclude=exclude):
        raise QueueError(QueueIssue.REQUEST_CONFLICT)
    return existing


async def _submit(session: AsyncSession, request: IngestionRequest) -> Job:
    now = await _now(session)
    row = (
        (
            await session.execute(
                insert(jobs)
                .values(
                    job_id=uuid4(),
                    version_id=request.version_id,
                    request_key=request.request_key,
                    configuration=request.configuration.model_dump(mode="json"),
                    configuration_sha256=request.configuration.sha256,
                    correlation_id=request.correlation_id,
                    status=JobStatus.QUEUED,
                    scheduled_for=request.scheduled_for,
                    created_at=now,
                    available_at=max(now, request.scheduled_for) if request.scheduled_for else now,
                    attempt_count=0,
                    max_attempts=request.max_attempts,
                )
                .on_conflict_do_nothing(index_elements=[jobs.c.request_key])
                .returning(jobs)
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is not None:
        return _job(row)
    return _replay(
        (await session.execute(select(jobs).where(jobs.c.request_key == request.request_key)))
        .mappings()
        .one(),
        request,
    )


async def _close_attempt(
    session: AsyncSession,
    row: RowMapping,
    outcome: Outcome,
    retry: RetryPolicy,
) -> Attempt:
    now = await _now(session)
    number: int = row["attempt_count"]
    token: UUID = row["lease_token"]
    failure = outcome.failure
    retrying = failure is not None and failure.retryable and number < row["max_attempts"]
    disposition = JobStatus.COMPLETED if failure is None else JobStatus.FAILED
    if retrying:
        disposition = JobStatus.RETRY_WAIT
    extraction = outcome.extraction
    run_id = extraction.run_id if extraction is not None else None
    finished = (
        (
            await session.execute(
                update(attempts)
                .where(attempts.c.token == token, attempts.c.finished_at.is_(None))
                .values(
                    finished_at=now,
                    disposition=disposition,
                    failure=failure,
                    result_run_id=run_id,
                    extraction_status=extraction.result.status if extraction else None,
                )
                .returning(attempts)
            )
        )
        .mappings()
        .one()
    )
    query = update(jobs).where(jobs.c.job_id == row["job_id"], jobs.c.lease_token == token)
    if failure is not FailureCode.LEASE_EXPIRED:
        query = query.where(jobs.c.leased_until > func.clock_timestamp())
    updated = await session.scalar(
        query.values(
            status=disposition,
            worker_id=None,
            lease_token=None,
            leased_until=None,
            available_at=now + retry.delay(number, token) if retrying else row["available_at"],
            finished_at=None if retrying else now,
            result_run_id=None if retrying else run_id,
            failure=failure,
        ).returning(jobs.c.job_id)
    )
    if updated is None:
        raise QueueError(QueueIssue.STALE_LEASE)
    return _attempt(finished)


async def _recover(session: AsyncSession, retry: RetryPolicy) -> int:
    rows = (
        (
            await session.execute(
                select(jobs)
                .where(jobs.c.status == JobStatus.RUNNING, jobs.c.leased_until <= func.now())
                .order_by(jobs.c.leased_until, jobs.c.job_id)
                .limit(16)
                .with_for_update(skip_locked=True)
            )
        )
        .mappings()
        .all()
    )
    for row in rows:
        await _close_attempt(session, row, Outcome(failure=FailureCode.LEASE_EXPIRED), retry)
    return len(rows)


def _validate_outcome(claim: Claim, outcome: Outcome) -> None:
    failure, extraction = outcome.failure, outcome.extraction
    if failure is FailureCode.LEASE_EXPIRED or (extraction is None and failure is None):
        raise QueueError(QueueIssue.RESULT_CONFLICT)
    if extraction is None:
        return
    if (
        extraction.run_id != claim.token
        or extraction.result.version.version_id != claim.job.request.version_id
        or extraction.configuration != claim.job.request.configuration
        or extraction.started_at != claim.started_at
        or (extraction.result.status is ExtractionStatus.FAILED and failure is None)
        or (extraction.result.status is ExtractionStatus.COMPLETE and failure is not None)
    ):
        raise QueueError(QueueIssue.RESULT_CONFLICT)


class IngestionQueue:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], catalog: DocumentCatalog
    ) -> None:
        self._sessions = sessions
        self._catalog = catalog
        self._history = ExtractionHistory(sessions)

    async def submit(self, request: IngestionRequest) -> Job:
        async with transaction(self._sessions) as session:
            existing = (
                (
                    await session.execute(
                        select(jobs).where(jobs.c.request_key == request.request_key)
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                return _replay(existing, request)
            version = await self._catalog.get_version_in(session, request.version_id)
            if version is None:
                raise PersistenceError(PersistenceIssue.VERSION_NOT_FOUND)
            await self._catalog.read_verified_artifact(version)
            return await _submit(session, request)

    async def register_and_submit(
        self, intake: AcceptedInput, content: bytes, request: IngestionRequest
    ) -> Job:
        if intake.manifest.version.version_id != request.version_id:
            raise QueueError(QueueIssue.REQUEST_CONFLICT)
        async with transaction(self._sessions) as session:
            await self._catalog.register_version_in(session, intake, content)
            return await _submit(session, request)

    async def claim(self, worker_id: UUID, lease: timedelta, retry: RetryPolicy) -> Claim | None:
        if not timedelta(seconds=3) <= lease <= timedelta(minutes=5):
            raise ValueError("Invalid ingestion lease duration")
        async with transaction(self._sessions) as session:
            await _recover(session, retry)
            row = (
                (
                    await session.execute(
                        select(jobs)
                        .where(jobs.c.status.in_(_RUNNABLE), jobs.c.available_at <= func.now())
                        .order_by(jobs.c.available_at, jobs.c.created_at, jobs.c.job_id)
                        .limit(1)
                        .with_for_update(skip_locked=True)
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return None
            now = await _now(session)
            token = uuid4()
            expires = now + lease
            number = row["attempt_count"] + 1
            assigned = (
                (
                    await session.execute(
                        update(jobs)
                        .where(jobs.c.job_id == row["job_id"])
                        .values(
                            status=JobStatus.RUNNING,
                            lease_token=token,
                            worker_id=worker_id,
                            leased_until=expires,
                            attempt_count=number,
                            started_at=row["started_at"] or now,
                            failure=None,
                        )
                        .returning(jobs)
                    )
                )
                .mappings()
                .one()
            )
            await session.execute(
                insert(attempts).values(
                    job_id=row["job_id"],
                    number=number,
                    token=token,
                    worker_id=worker_id,
                    started_at=now,
                )
            )
            return Claim(_job(assigned), worker_id, token, expires, now)

    async def renew(self, claim: Claim, lease: timedelta) -> datetime:
        if not timedelta(seconds=3) <= lease <= timedelta(minutes=5):
            raise ValueError("Invalid ingestion lease duration")
        async with transaction(self._sessions) as session:
            # Acquire the row lock before measuring elapsed lease time.
            row = (
                await session.execute(
                    select(jobs.c.leased_until)
                    .where(
                        jobs.c.job_id == claim.job.job_id,
                        jobs.c.lease_token == claim.token,
                        jobs.c.worker_id == claim.worker_id,
                    )
                    .with_for_update()
                )
            ).one_or_none()
            now = await _now(session)
            if row is None or row.leased_until <= now:
                raise QueueError(QueueIssue.STALE_LEASE)
            current_expiration: datetime = row.leased_until
            expiration = max(current_expiration, now + lease)
            renewed = await session.scalar(
                update(jobs)
                .where(
                    jobs.c.job_id == claim.job.job_id, jobs.c.leased_until > func.clock_timestamp()
                )
                .values(leased_until=expiration)
                .returning(jobs.c.job_id)
            )
            if renewed is None:
                raise QueueError(QueueIssue.STALE_LEASE)
            return expiration

    async def finalize(self, claim: Claim, outcome: Outcome, retry: RetryPolicy) -> Attempt:
        _validate_outcome(claim, outcome)
        async with transaction(self._sessions) as session:
            row = (
                (
                    await session.execute(
                        select(jobs).where(jobs.c.job_id == claim.job.job_id).with_for_update()
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise QueueError(QueueIssue.STALE_LEASE)
            prior = (
                (
                    await session.execute(
                        select(attempts).where(
                            attempts.c.job_id == claim.job.job_id,
                            attempts.c.token == claim.token,
                            attempts.c.worker_id == claim.worker_id,
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if prior is None or prior["failure"] == FailureCode.LEASE_EXPIRED:
                raise QueueError(QueueIssue.STALE_LEASE)
            extraction = outcome.extraction
            if prior["finished_at"] is not None:
                prior_run = prior["result_run_id"]
                if prior["failure"] != outcome.failure or prior_run != (
                    extraction.run_id if extraction else None
                ):
                    raise QueueError(QueueIssue.RESULT_CONFLICT)
                if extraction is not None:
                    await self._history.save_in(session, extraction)
                return _attempt(prior)
            if (
                row["lease_token"] != claim.token
                or row["worker_id"] != claim.worker_id
                or row["leased_until"] <= await _now(session)
            ):
                raise QueueError(QueueIssue.STALE_LEASE)
            if extraction is not None:
                await self._history.save_in(session, extraction)
            return await _close_attempt(session, row, outcome, retry)

    async def get(self, job_id: UUID) -> Job | None:
        async with transaction(self._sessions) as session:
            row = (
                (await session.execute(select(jobs).where(jobs.c.job_id == job_id)))
                .mappings()
                .one_or_none()
            )
            return _job(row) if row is not None else None

    async def history(self, job_id: UUID) -> tuple[Attempt, ...]:
        async with transaction(self._sessions) as session:
            rows = await session.execute(
                select(attempts).where(attempts.c.job_id == job_id).order_by(attempts.c.number)
            )
            return tuple(_attempt(row) for row in rows.mappings())
