import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import func, literal, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.documents import ingestion_queue, ocr
from bankintel.documents.artifact_store import ArtifactError, LocalArtifactStore
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction import (
    BlockType,
    ContentBlock,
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
from bankintel.documents.ingestion_contracts import (
    Claim,
    FailureCode,
    IngestionRequest,
    Job,
    JobStatus,
    Outcome,
    QueueError,
    QueueIssue,
    RetryPolicy,
    WorkerSettings,
)
from bankintel.documents.ingestion_metrics import queue_metrics
from bankintel.documents.ingestion_processor import IngestionProcessor, inspect_ocr
from bankintel.documents.ingestion_queue import IngestionQueue
from bankintel.documents.ingestion_schema import jobs
from bankintel.documents.ingestion_worker import IngestionWorker
from bankintel.documents.ocr_engine import OcrConfig, OcrLimits
from bankintel.documents.pdf import PdfLimits
from bankintel.documents.pdf_ranges import PROFILE, ReviewedPdf
from bankintel.documents.persistence import PersistenceError
from scripts import evaluate_native_pdfs, evaluate_ocr
from scripts.benchmark_ingestion import run_batch
from scripts.generate_pdf_fixtures import _pdf, _text
from tests.integration.test_document_persistence import (
    admitted,
    anyio_backend,
    engine_config,
    migrated_database,
    root,
    sessions,
    trusted_source,
)

pytestmark = [pytest.mark.database, pytest.mark.anyio]
# Imported fixtures share the same disposable PostgreSQL and artifact lifecycle as Task 204.
__all__ = ["anyio_backend", "engine_config", "migrated_database", "root", "sessions"]
LEASE = timedelta(seconds=3)
RETRY = RetryPolicy(base_seconds=0.001, jitter_fraction=0.0)
LIMITS = ExtractionConfiguration(pdf=PdfLimits())


async def test_reviewed_native_profile_requires_worker_scope_and_seals_original_pages(
    queue: IngestionQueue, sessions: async_sessionmaker[AsyncSession], root: Path
) -> None:
    catalog = DocumentCatalog(sessions, LocalArtifactStore(root))
    data = _pdf(
        [(_text(50, 710, f"Synthetic evidence for page {n}."), False) for n in range(1, 102)]
    )
    source = await catalog.register_source(trusted_source())
    intake, _ = admitted(source, content=data, path="large.pdf")
    manifest = intake.manifest.model_copy(update={"media_type": "application/pdf"})
    intake = intake.model_copy(update={"manifest": manifest})
    request = IngestionRequest(
        request_key=uuid4().hex,
        version_id=manifest.version.version_id,
        configuration=ExtractionConfiguration(pdf=PdfLimits(), native_profile=PROFILE),
        max_attempts=1,
    )
    runtime = inspect_ocr(OcrConfig())
    await queue.register_and_submit(intake, data, request)
    claim = await queue.claim(uuid4(), timedelta(seconds=90), RETRY)
    assert claim is not None
    denied = await IngestionProcessor(catalog, runtime).process(claim)
    assert denied.extraction is not None
    assert denied.extraction.result.errors[0].code is ExtractionErrorCode.PROFILE_NOT_AUTHORIZED
    assert (await queue.finalize(claim, denied, RETRY)).disposition is JobStatus.FAILED

    authorized = request.model_copy(update={"request_key": uuid4().hex})
    job = await queue.submit(authorized)
    claim = await queue.claim(uuid4(), timedelta(seconds=90), RETRY)
    assert claim is not None and claim.job.job_id == job.job_id
    allowed = IngestionProcessor(
        catalog,
        runtime,
        reviewed_pdfs={
            request.version_id: ReviewedPdf(content_sha256=manifest.content_sha256, page_count=101)
        },
    )
    outcome = await allowed.process(claim)
    assert outcome.extraction is not None
    assert outcome.extraction.result.status is ExtractionStatus.COMPLETE
    assert outcome.extraction.result.blocks[-1].source_page.page_number == 101
    finalized = await queue.finalize(claim, outcome, RETRY)
    assert finalized.disposition is JobStatus.COMPLETED
    assert await queue.finalize(claim, outcome, RETRY) == finalized
    assert (await queue.submit(authorized)).result_run_id == claim.token
    history = ExtractionHistory(sessions)
    assert await history.get_run(claim.token) == outcome.extraction
    assert len(await history.history(request.version_id)) == 2


async def test_expected_table_without_structure_preserves_text(
    queue: IngestionQueue, sessions: async_sessionmaker[AsyncSession], root: Path
) -> None:
    catalog = DocumentCatalog(sessions, LocalArtifactStore(root))
    case = next(case for case in evaluate_native_pdfs.annotations() if case.name == "columns")
    _, data = evaluate_native_pdfs.load_fixture(case)
    source = await catalog.register_source(trusted_source())
    intake, _ = admitted(source, content=data, path="columns.pdf")
    intake = intake.model_copy(
        update={"manifest": intake.manifest.model_copy(update={"media_type": "application/pdf"})}
    )
    baseline = IngestionRequest(
        request_key=uuid4().hex,
        version_id=intake.manifest.version.version_id,
        configuration=ExtractionConfiguration(pdf=PdfLimits()),
    )
    await queue.register_and_submit(intake, data, baseline)
    processor = IngestionProcessor(catalog, inspect_ocr(OcrConfig()))
    first = await queue.claim(uuid4(), timedelta(seconds=30), RETRY)
    assert first is not None
    original = await processor.process(first)
    assert original.extraction is not None
    assert original.extraction.result.status is ExtractionStatus.COMPLETE
    await queue.finalize(first, original, RETRY)
    configuration = ExtractionConfiguration(pdf=PdfLimits(), required_table_pages=(1,))
    job = await queue.submit(
        baseline.model_copy(update={"request_key": uuid4().hex, "configuration": configuration})
    )
    claim = await queue.claim(uuid4(), timedelta(seconds=30), RETRY)
    assert claim is not None and claim.job.job_id == job.job_id
    outcome = await processor.process(claim)
    assert outcome.extraction is not None
    result = outcome.extraction.result
    assert result.status is ExtractionStatus.PARTIAL
    assert result.blocks and all(block.table is None for block in result.blocks)
    assert result.errors[0].page_number == 1
    assert result.blocks == original.extraction.result.blocks
    assert original.extraction.configuration.sha256 != outcome.extraction.configuration.sha256
    assert (await queue.finalize(claim, outcome, RETRY)).disposition == JobStatus.COMPLETED
    assert await ExtractionHistory(sessions).get_run(claim.token) == outcome.extraction
    assert await ExtractionHistory(sessions).get_run(first.token) == original.extraction


@pytest.mark.parametrize("mode", ["page_budget", "raster_budget", "configuration", "contention"])
async def test_ocr_job_disposition_and_retained_partial_evidence(
    mode: str,
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
    engine_config: OcrConfig,
) -> None:
    catalog = DocumentCatalog(sessions, LocalArtifactStore(root))
    _, data = evaluate_ocr.load_fixture("multi")
    source = await catalog.register_source(trusted_source())
    intake, _ = admitted(source, content=data, path="mixed.pdf")
    intake = intake.model_copy(
        update={"manifest": intake.manifest.model_copy(update={"media_type": "application/pdf"})}
    )
    limits = {
        "page_budget": OcrLimits(max_pages=1),
        "raster_budget": OcrLimits(max_pixels=1),
    }.get(mode, OcrLimits())
    runtime = inspect_ocr(OcrConfig() if mode == "configuration" else engine_config)
    if mode != "configuration":
        assert runtime.issue is None
    worker = IngestionProcessor(catalog, runtime)
    job = await queue.register_and_submit(
        intake,
        data,
        IngestionRequest(
            request_key=uuid4().hex,
            version_id=intake.manifest.version.version_id,
            configuration=ExtractionConfiguration(pdf=PdfLimits(), ocr=limits),
            max_attempts=2,
        ),
    )
    claim = await queue.claim(uuid4(), timedelta(seconds=30), RETRY)
    assert claim is not None and claim.job.job_id == job.job_id
    if mode == "contention":
        with ocr._SLOTS, ocr._SLOTS:
            outcome = await worker.process(claim)
    else:
        outcome = await worker.process(claim)
    assert outcome.extraction is not None
    result = outcome.extraction.result
    assert result.status is ExtractionStatus.PARTIAL and result.blocks
    expected = {
        "page_budget": (ExtractionErrorCode.OCR_PAGE_LIMIT, JobStatus.COMPLETED, None),
        "raster_budget": (ExtractionErrorCode.OCR_RASTER_LIMIT, JobStatus.COMPLETED, None),
        "configuration": (
            ExtractionErrorCode.OCR_ENGINE_UNAVAILABLE,
            JobStatus.FAILED,
            FailureCode.OCR_UNAVAILABLE,
        ),
        "contention": (
            ExtractionErrorCode.OCR_SLOT_BUSY,
            JobStatus.RETRY_WAIT,
            FailureCode.OCR_BUSY,
        ),
    }[mode]
    code, disposition, reason = expected
    assert code in {error.code for error in result.errors}
    closed = await queue.finalize(claim, outcome, RETRY)
    assert (closed.disposition, closed.failure) == (disposition, reason)
    assert await ExtractionHistory(sessions).get_run(claim.token) == outcome.extraction
    if mode == "contention":
        await asyncio.sleep(0.02)
        new = await queue.claim(uuid4(), timedelta(seconds=30), RETRY)
        assert new is not None and new.token != claim.token
        with ocr._SLOTS, ocr._SLOTS:
            exhausted = await worker.process(new)
        closed = await queue.finalize(new, exhausted, RETRY)
        assert (closed.disposition, closed.failure) == (JobStatus.FAILED, FailureCode.OCR_BUSY)
        assert len(await queue.history(job.job_id)) == 2
    assert await queue.claim(uuid4(), timedelta(seconds=30), RETRY) is None


@pytest.fixture
async def queue(
    sessions: async_sessionmaker[AsyncSession], root: Path
) -> AsyncIterator[IngestionQueue]:
    catalog = DocumentCatalog(sessions, LocalArtifactStore(root))
    try:
        yield IngestionQueue(sessions, catalog)
    finally:
        async with sessions.begin() as session:
            await session.execute(text("TRUNCATE ingestion_attempts, ingestion_jobs"))


async def queued(
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
    max_attempts: int = 3,
) -> Job:
    catalog = DocumentCatalog(sessions, LocalArtifactStore(root))
    intake, data = admitted(await catalog.register_source(trusted_source()))
    request = IngestionRequest(
        request_key=uuid4().hex,
        version_id=intake.manifest.version.version_id,
        configuration=LIMITS,
        max_attempts=max_attempts,
    )
    return await queue.register_and_submit(intake, data, request)


async def claim_one(queue: IngestionQueue) -> Claim:
    claim = await queue.claim(uuid4(), LEASE, RETRY)
    assert claim is not None
    return claim


async def success(claim: Claim, sessions: async_sessionmaker[AsyncSession], root: Path) -> Outcome:
    catalog = DocumentCatalog(sessions, LocalArtifactStore(root))
    version = await catalog.get_version(claim.job.request.version_id)
    assert version is not None
    result = ExtractionResult(
        version=version.manifest.version,
        page_count=1,
        status=ExtractionStatus.COMPLETE,
        errors=(),
        blocks=(
            ContentBlock(
                text="SYNTHETIC evidence",
                source_page=SourcePage(page_number=1),
                block_type=BlockType.PARAGRAPH,
                method=ExtractionMethod.MANUAL,
                section_path=(),
            ),
        ),
    )
    return Outcome(
        ExtractionAttempt(
            run_id=claim.token,
            parser=EngineVersion(name="synthetic", version="1"),
            configuration=claim.job.request.configuration,
            started_at=claim.started_at,
            completed_at=claim.started_at,
            result=result,
        )
    )


async def wait_for_expiration(sessions: async_sessionmaker[AsyncSession], claim: Claim) -> None:
    async with sessions.begin() as session:
        seconds = await session.scalar(
            select(func.extract("epoch", jobs.c.leased_until - func.clock_timestamp())).where(
                jobs.c.job_id == claim.job.job_id
            )
        )
        assert seconds is not None
        await session.execute(select(func.pg_sleep(max(0.0, float(seconds)) + 0.01)))


async def test_submission_replay_and_reprocessing(
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
) -> None:
    submitted = await queued(queue, sessions, root)
    assert submitted.status is JobStatus.QUEUED
    assert (
        await queue.submit(submitted.request.model_copy(update={"correlation_id": uuid4()}))
    ) == submitted
    assert await queue.get(uuid4()) is None
    conflicting = submitted.request.model_copy(update={"max_attempts": 5})
    with pytest.raises(QueueError, match=QueueIssue.REQUEST_CONFLICT):
        await queue.submit(conflicting)
    first = await claim_one(queue)
    outcome = await success(first, sessions, root)
    assert (await queue.finalize(first, outcome, RETRY)).job_id == submitted.job_id

    reprocessing = await queue.submit(
        submitted.request.model_copy(update={"request_key": uuid4().hex})
    )
    assert reprocessing.job_id != submitted.job_id
    second = await claim_one(queue)
    permanent = Outcome(failure=FailureCode.INVALID_DOCUMENT)
    assert (await queue.finalize(second, permanent, RETRY)).disposition is JobStatus.FAILED
    assert await ExtractionHistory(sessions).get_run(first.token) == outcome.extraction


@pytest.mark.parametrize("conflicting", [False, True])
async def test_concurrent_submissions(
    conflicting: bool,
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
) -> None:
    catalog = DocumentCatalog(sessions, LocalArtifactStore(root))
    intake, data = admitted(await catalog.register_source(trusted_source()))
    record = await catalog.register_version(intake, data)
    request = IngestionRequest(
        request_key=uuid4().hex,
        version_id=record.manifest.version.version_id,
        configuration=LIMITS,
    )
    other = request.model_copy(update={"max_attempts": 2}) if conflicting else request
    start = asyncio.Event()

    async def submit(value: IngestionRequest) -> Job:
        await start.wait()
        return await queue.submit(value)

    calls = [asyncio.create_task(submit(value)) for value in (request, other)]
    start.set()
    collected = await asyncio.gather(*calls, return_exceptions=True)
    accepted = [item for item in collected if isinstance(item, Job)]
    rejected = [item for item in collected if isinstance(item, QueueError)]
    assert len({item.job_id for item in accepted}) == 1
    assert len(accepted) == 2 - int(conflicting)
    assert [item.issue for item in rejected] == (
        [QueueIssue.REQUEST_CONFLICT] if conflicting else []
    )


async def test_atomic_registration_rolls_back_on_conflicting_request(
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
) -> None:
    prior = await queued(queue, sessions, root)
    catalog = DocumentCatalog(sessions, LocalArtifactStore(root))
    source = await catalog.register_source(trusted_source())
    new, data = admitted(source)
    request = prior.request.model_copy(update={"version_id": new.manifest.version.version_id})
    with pytest.raises(QueueError, match=QueueIssue.REQUEST_CONFLICT):
        await queue.register_and_submit(new, data, request)
    assert await catalog.get_version(request.version_id) is None
    assert (await catalog.reconcile_artifacts()).orphan_candidates == (new.manifest.content_sha256,)
    assert await queue.get(prior.job_id) == prior
    with pytest.raises(QueueError, match=QueueIssue.REQUEST_CONFLICT):
        await queue.register_and_submit(new, data, prior.request)
    with pytest.raises(PersistenceError, match="version_not_found"):
        await queue.submit(request.model_copy(update={"request_key": uuid4().hex}))


async def test_competing_claims_ownership_and_renewal(
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
) -> None:
    job = await queued(queue, sessions, root)
    claimed = await asyncio.gather(*(queue.claim(uuid4(), LEASE, RETRY) for _ in range(4)))
    owners = [claim for claim in claimed if claim is not None]
    assert len(owners) == 1 and owners[0].job.job_id == job.job_id
    claim = owners[0]
    assert await queue.renew(claim, timedelta(seconds=5)) > claim.leased_until
    with pytest.raises(QueueError, match=QueueIssue.STALE_LEASE):
        await queue.renew(replace(claim, worker_id=uuid4()), LEASE)
    other = await queued(queue, sessions, root)
    claim2 = await claim_one(queue)
    assert claim2.job.job_id == other.job_id
    assert claim2.token != claim.token
    assert (await queue.history(claim2.job.job_id))[0].finished_at is None


async def test_claim_skips_a_locked_earlier_job(
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
) -> None:
    earlier = await queued(queue, sessions, root)
    later = await queued(queue, sessions, root)
    async with sessions.begin() as blocker:
        await blocker.execute(
            select(jobs.c.job_id).where(jobs.c.job_id == earlier.job_id).with_for_update()
        )
        other = await asyncio.wait_for(claim_one(queue), timeout=2)
        assert other.job.job_id == later.job_id
    assert (await claim_one(queue)).job.job_id == earlier.job_id


async def test_expiration_recovers_interruption_and_fences_old_worker(
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
) -> None:
    job = await queued(queue, sessions, root)
    old = await claim_one(queue)
    outcome = await success(old, sessions, root)
    await wait_for_expiration(sessions, old)
    with pytest.raises(QueueError, match=QueueIssue.STALE_LEASE):
        await queue.renew(old, LEASE)
    with pytest.raises(QueueError, match=QueueIssue.STALE_LEASE):
        await queue.finalize(old, outcome, RETRY)
    assert await ExtractionHistory(sessions).get_run(old.token) is None
    assert await queue.claim(uuid4(), LEASE, RetryPolicy(base_seconds=0.1)) is None
    snapshot = await queue.get(job.job_id)
    assert snapshot is not None and snapshot.status is JobStatus.RETRY_WAIT
    assert snapshot.failure is FailureCode.LEASE_EXPIRED
    async with sessions.begin() as session:
        await session.execute(select(func.pg_sleep(0.12)))
    new = await claim_one(queue)
    assert new.token != old.token
    assert new.job.attempt_count == 2
    with pytest.raises(QueueError, match=QueueIssue.STALE_LEASE):
        await queue.finalize(old, outcome, RETRY)
    assert (await queue.finalize(new, await success(new, sessions, root), RETRY)).disposition == (
        JobStatus.COMPLETED
    )
    history = await queue.history(job.job_id)
    assert [attempt.failure for attempt in history] == [FailureCode.LEASE_EXPIRED, None]
    assert history[0].result_run_id is None and history[1].result_run_id == new.token
    metrics = await queue_metrics(sessions)
    assert metrics.expired_leases == 1 and metrics.attempts_per_job == {2: 1}
    assert metrics.jobs[JobStatus.COMPLETED] == 1
    assert metrics.waiting.samples == 1 and metrics.processing.samples == 2
    assert metrics.end_to_end.samples == 1
    assert metrics.extraction_outcomes == {ExtractionStatus.COMPLETE: 1}


async def test_finalization_rollback_and_acknowledgment_replay(
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
) -> None:
    job = await queued(queue, sessions, root)
    claimed = await claim_one(queue)
    outcome = await success(claimed, sessions, root)
    async with sessions.begin() as session:
        await session.execute(
            text(
                "ALTER TABLE ingestion_jobs ADD CONSTRAINT forced_rollback "
                "CHECK (status <> 'completed') NOT VALID"
            )
        )
    try:
        with pytest.raises(PersistenceError, match="document_database_failure"):
            await queue.finalize(claimed, outcome, RETRY)
    finally:
        async with sessions.begin() as session:
            await session.execute(
                text("ALTER TABLE ingestion_jobs DROP CONSTRAINT forced_rollback")
            )
    assert await ExtractionHistory(sessions).get_run(claimed.token) is None
    assert (await queue.history(job.job_id))[0].disposition is None
    assert (await queue.get(job.job_id)) == claimed.job
    replays = await asyncio.gather(
        queue.finalize(claimed, outcome, RETRY), queue.finalize(claimed, outcome, RETRY)
    )
    assert replays[0] == replays[1]
    assert len(await queue.history(job.job_id)) == 1
    assert len(await ExtractionHistory(sessions).history(job.request.version_id)) == 1
    with pytest.raises(QueueError, match=QueueIssue.RESULT_CONFLICT):
        await queue.finalize(claimed, Outcome(failure=FailureCode.INVALID_DOCUMENT), RETRY)
    assert outcome.extraction is not None
    with pytest.raises(PersistenceError, match="run_conflict"):
        await queue.finalize(
            claimed,
            Outcome(
                outcome.extraction.model_copy(
                    update={"completed_at": claimed.started_at + timedelta(milliseconds=1)}
                )
            ),
            RETRY,
        )
    with pytest.raises(QueueError, match=QueueIssue.RESULT_CONFLICT):
        await queue.finalize(claimed, Outcome(), RETRY)


async def test_retry_scheduling_and_exhaustion(
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job = await queued(queue, sessions, root, max_attempts=2)
    failure = Outcome(failure=FailureCode.ARTIFACT_UNAVAILABLE)
    first = await claim_one(queue)
    attempt = await queue.finalize(first, failure, RetryPolicy(base_seconds=0.1, jitter_fraction=0))
    waiting = await queue.get(job.job_id)
    assert waiting is not None and waiting.status is JobStatus.RETRY_WAIT
    assert waiting.available_at == attempt.finished_at + timedelta(seconds=0.1)
    # Control the SQL readiness instant while retaining the real lease clock.
    ready_at = waiting.available_at - timedelta(microseconds=1)
    monkeypatch.setattr(
        ingestion_queue,
        "func",
        SimpleNamespace(now=lambda: literal(ready_at), clock_timestamp=func.clock_timestamp),
    )
    assert await queue.claim(uuid4(), LEASE, RETRY) is None
    ready_at = waiting.available_at
    second = await claim_one(queue)
    exhausted = await queue.finalize(second, failure, RETRY)
    assert exhausted.disposition is JobStatus.FAILED and exhausted.number == 2
    assert await queue.claim(uuid4(), LEASE, RETRY) is None


async def test_artifact_integrity_and_missing_reconciliation(
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
) -> None:
    job = await queued(queue, sessions, root)
    catalog = DocumentCatalog(sessions, LocalArtifactStore(root))
    record = await catalog.get_version(job.request.version_id)
    assert record is not None
    digest = record.artifact.sha256
    path = root / digest[:2] / digest
    path.write_bytes(b"SYNTHETIC changed bytes")
    with pytest.raises(ArtifactError, match="artifact_integrity"):
        await queue.submit(job.request.model_copy(update={"request_key": uuid4().hex}))
    assert (await catalog.reconcile_artifacts()).unreadable == (digest,)
    claim = await claim_one(queue)
    worker = IngestionProcessor(catalog, inspect_ocr(OcrConfig()))
    outcome = await worker.process(claim)
    assert outcome == Outcome(failure=FailureCode.ARTIFACT_INTEGRITY)
    assert (await queue.finalize(claim, outcome, RETRY)).disposition is JobStatus.FAILED
    path.unlink()
    assert (await catalog.reconcile_artifacts()).missing_referenced == (digest,)


async def test_graceful_shutdown_drains_claim_and_leaves_queued_job(
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
) -> None:
    first_job = await queued(queue, sessions, root)
    second_job = await queued(queue, sessions, root)
    started = asyncio.Event()
    release = asyncio.Event()
    stop = asyncio.Event()

    async def processor(claim: Claim) -> Outcome:
        started.set()
        await release.wait()
        return await success(claim, sessions, root)

    worker = IngestionWorker(queue, processor, WorkerSettings(concurrency=1), RETRY)
    running = asyncio.create_task(worker.run(stop))
    await asyncio.wait_for(started.wait(), 5)
    stop.set()
    release.set()
    assert await asyncio.wait_for(running, 5)
    first = await queue.get(first_job.job_id)
    second = await queue.get(second_job.job_id)
    assert first is not None and first.status is JobStatus.COMPLETED
    assert second is not None and second.status is JobStatus.QUEUED


async def test_schedule_and_unsupported_plain_text(
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
) -> None:
    job = await queued(queue, sessions, root)
    catalog = DocumentCatalog(sessions, LocalArtifactStore(root))
    future = await queue.submit(
        job.request.model_copy(
            update={
                "request_key": uuid4().hex,
                "scheduled_for": datetime.now(UTC) + timedelta(days=1),
            }
        )
    )
    claim = await claim_one(queue)
    assert claim.job.job_id == job.job_id
    processor = IngestionProcessor(catalog, inspect_ocr(OcrConfig()))
    discarded = await processor.process(claim)
    assert discarded.failure is FailureCode.UNSUPPORTED_MEDIA and discarded.extraction is not None
    assert (await queue.finalize(claim, discarded, RETRY)).disposition is JobStatus.FAILED
    assert await ExtractionHistory(sessions).get_run(claim.token) == discarded.extraction
    assert await queue.claim(uuid4(), LEASE, RETRY) is None
    assert (await queue.get(future.job_id)) == future


@pytest.mark.parametrize("concurrency", [1, 2])
async def test_benchmark_batch(
    concurrency: int,
    queue: IngestionQueue,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
    engine_config: OcrConfig,
) -> None:
    runtime = inspect_ocr(engine_config)
    assert runtime.issue is None and runtime.identity is not None, "Required OCR is unavailable"
    measurement = await run_batch(sessions, root, runtime, concurrency)
    print("INGESTION_BENCHMARK " + json.dumps(measurement, sort_keys=True))
    assert measurement["submitted"] == measurement["terminal"] == 9
    assert measurement["completed"] == 8 and measurement["failed"] == 1
