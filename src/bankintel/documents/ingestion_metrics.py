"""Read-only operational aggregates. The output carries no identifiers."""

from dataclasses import dataclass

from sqlalchemy import extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.documents.extraction import ExtractionStatus
from bankintel.documents.ingestion_contracts import FailureCode, JobStatus
from bankintel.documents.ingestion_schema import attempts, jobs
from bankintel.documents.persistence import transaction


@dataclass(frozen=True)
class Duration:
    samples: int
    mean_seconds: float | None


@dataclass(frozen=True)
class QueueMetrics:
    jobs: dict[JobStatus, int]
    attempts_per_job: dict[int, int]
    failure_codes: dict[FailureCode, int]
    extraction_outcomes: dict[ExtractionStatus, int]
    expired_leases: int
    waiting: Duration
    processing: Duration
    end_to_end: Duration


async def queue_metrics(sessions: async_sessionmaker[AsyncSession]) -> QueueMetrics:
    async with transaction(sessions) as session:
        await session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        states = await session.execute(select(jobs.c.status, func.count()).group_by(jobs.c.status))
        attempts_per_job = await session.execute(
            select(jobs.c.attempt_count, func.count()).group_by(jobs.c.attempt_count)
        )
        failure_rows = await session.execute(
            select(attempts.c.failure, func.count())
            .where(attempts.c.failure.is_not(None))
            .group_by(attempts.c.failure)
        )
        extraction_rows = await session.execute(
            select(attempts.c.extraction_status, func.count())
            .where(attempts.c.extraction_status.is_not(None))
            .group_by(attempts.c.extraction_status)
        )
        waiting, wait_mean, total, total_mean = (
            await session.execute(
                select(
                    func.count(jobs.c.started_at),
                    func.avg(extract("epoch", jobs.c.started_at - jobs.c.created_at)),
                    func.count(jobs.c.finished_at),
                    func.avg(extract("epoch", jobs.c.finished_at - jobs.c.created_at)),
                )
            )
        ).one()
        processing, process_mean = (
            await session.execute(
                select(
                    func.count(attempts.c.finished_at),
                    func.avg(extract("epoch", attempts.c.finished_at - attempts.c.started_at)),
                )
            )
        ).one()
        failures = {FailureCode(code): count for code, count in failure_rows}
        counts = dict.fromkeys(JobStatus, 0)
        counts.update({JobStatus(state): count for state, count in states})
        return QueueMetrics(
            jobs=counts,
            attempts_per_job={number: count for number, count in attempts_per_job},
            failure_codes=failures,
            extraction_outcomes={
                ExtractionStatus(state): count for state, count in extraction_rows
            },
            expired_leases=failures.get(FailureCode.LEASE_EXPIRED, 0),
            waiting=Duration(waiting, float(wait_mean) if wait_mean is not None else None),
            processing=Duration(
                processing, float(process_mean) if process_mean is not None else None
            ),
            end_to_end=Duration(total, float(total_mean) if total_mean is not None else None),
        )
