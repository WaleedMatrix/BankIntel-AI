import asyncio
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from bankintel.documents import ingestion_worker
from bankintel.documents.artifact_store import ArtifactError, LocalArtifactStore
from bankintel.documents.extraction import ExtractionErrorCode, ExtractionStatus
from bankintel.documents.extraction_history import ExtractionConfiguration
from bankintel.documents.identity import DocumentIdentity, DocumentVersionIdentity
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
from bankintel.documents.ingestion_processor import classify, inspect_ocr
from bankintel.documents.ingestion_queue import IngestionQueue
from bankintel.documents.ingestion_worker import IngestionWorker
from bankintel.documents.ocr_engine import OcrConfig
from bankintel.documents.pdf import PdfLimits, pdf_failure
from bankintel.documents.persistence import PersistenceError, PersistenceIssue

VERSION = DocumentVersionIdentity(
    document=DocumentIdentity(source_id="synthetic-test", document_key="report"),
    version_key="fixture-1",
)


def claim_fixture() -> Claim:
    now = datetime.now(UTC)
    job = Job(
        uuid4(),
        IngestionRequest(
            request_key="synthetic-job",
            version_id=VERSION.version_id,
            configuration=ExtractionConfiguration(pdf=PdfLimits()),
        ),
        JobStatus.RUNNING,
        now,
        now,
        1,
        now,
        None,
        None,
        None,
    )
    return Claim(job, uuid4(), uuid4(), now + timedelta(seconds=3), now)


def test_retry_is_bounded_and_deterministic() -> None:
    settings = RetryPolicy(base_seconds=2, max_seconds=5, jitter_fraction=0.2)
    token = UUID(int=65535)
    assert settings.delay(1, token) == timedelta(seconds=1.6)
    assert settings.delay(10, token) == timedelta(seconds=4)
    assert settings.delay(10, UUID(int=0)) == timedelta(seconds=5)
    assert settings.delay(2, token) == settings.delay(2, token)
    with pytest.raises(ValidationError):
        RetryPolicy(base_seconds=0)


@pytest.mark.parametrize(
    ("code", "failure", "retryable"),
    [
        (ExtractionErrorCode.INVALID_PDF, FailureCode.INVALID_DOCUMENT, False),
        (ExtractionErrorCode.ENCRYPTED_PDF, FailureCode.INVALID_DOCUMENT, False),
        (ExtractionErrorCode.OBJECT_LIMIT, FailureCode.RESOURCE_LIMIT, False),
        (ExtractionErrorCode.OCR_TIMEOUT, FailureCode.OCR_TIMEOUT, False),
        (ExtractionErrorCode.OCR_LANGUAGE_UNAVAILABLE, FailureCode.OCR_UNAVAILABLE, False),
        (ExtractionErrorCode.OCR_ENGINE_UNAVAILABLE, FailureCode.OCR_UNAVAILABLE, False),
        (ExtractionErrorCode.OCR_TASK_LIMIT, FailureCode.RESOURCE_LIMIT, False),
        (ExtractionErrorCode.OCR_PAGE_LIMIT, FailureCode.RESOURCE_LIMIT, False),
        (ExtractionErrorCode.OCR_RASTER_LIMIT, FailureCode.RESOURCE_LIMIT, False),
        (ExtractionErrorCode.OCR_SLOT_BUSY, FailureCode.OCR_BUSY, True),
        (ExtractionErrorCode.OCR_NO_TEXT, FailureCode.EXTRACTION_FAILED, False),
    ],
)
def test_failure_classification(
    code: ExtractionErrorCode, failure: FailureCode, retryable: bool
) -> None:
    outcome = classify(pdf_failure(VERSION, code))
    assert outcome is failure
    assert outcome.retryable is retryable


def test_ocr_preflight_reports_safe_unavailable_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executable = tmp_path / ("tesseract.exe" if os.name == "nt" else "tesseract")
    executable.touch(mode=0o700)
    data = tmp_path / "eng.traineddata"
    config = OcrConfig(executable, tmp_path)
    assert inspect_ocr(OcrConfig()).issue is ExtractionErrorCode.OCR_ENGINE_UNAVAILABLE
    assert inspect_ocr(config).issue is ExtractionErrorCode.OCR_LANGUAGE_UNAVAILABLE
    data.write_bytes(b"SYNTHETIC model")

    def malformed(*_args: object, **_options: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess([], 0, stdout=b"SYNTHETIC invalid engine banner")

    monkeypatch.setattr(subprocess, "run", malformed)
    unrecognized = inspect_ocr(config)
    assert unrecognized.issue is ExtractionErrorCode.OCR_ENGINE_UNAVAILABLE
    assert unrecognized.identity is None

    def missing_model(*_args: object, **_options: object) -> subprocess.CompletedProcess[bytes]:
        data.unlink()
        return subprocess.CompletedProcess([], 0, stdout=b"tesseract 5.3.0\n")

    monkeypatch.setattr(subprocess, "run", missing_model)
    assert inspect_ocr(config).issue is ExtractionErrorCode.OCR_LANGUAGE_UNAVAILABLE


@pytest.mark.parametrize("stale", [False, True])
def test_heartbeat_retains_slot_and_honors_fencing(stale: bool) -> None:
    async def check() -> None:
        queue = AsyncMock(spec=IngestionQueue)
        claim = claim_fixture()
        queue.claim.return_value = claim
        stop = asyncio.Event()
        renewal = asyncio.Event()

        async def renew(*_args: object) -> datetime:
            stop.set()
            renewal.set()
            if stale:
                raise QueueError(QueueIssue.STALE_LEASE)
            raise PersistenceError(PersistenceIssue.DATABASE_FAILURE)

        async def process(_claim: Claim) -> Outcome:
            await renewal.wait()
            return Outcome(failure=FailureCode.INVALID_DOCUMENT)

        queue.renew.side_effect = renew
        queue.finalize.return_value = AsyncMock(
            disposition=JobStatus.FAILED,
            failure=FailureCode.INVALID_DOCUMENT,
            extraction_status=ExtractionStatus.FAILED,
        )
        worker = IngestionWorker(
            queue, process, WorkerSettings(concurrency=1, lease_seconds=3), RetryPolicy()
        )
        assert await asyncio.wait_for(worker.run(stop), timeout=4)
        queue.claim.assert_awaited_once()
        queue.renew.assert_awaited_once()
        assert queue.finalize.await_count == (0 if stale else 1)

    asyncio.run(check())


def test_shutdown_timeout_cancels_active_work() -> None:
    async def check() -> None:
        stop = asyncio.Event()
        cancelled = asyncio.Event()
        queue = AsyncMock(spec=IngestionQueue)
        queue.claim.return_value = claim_fixture()

        async def stalled(_claim: Claim) -> Outcome:
            stop.set()
            try:
                await asyncio.Future()
            finally:
                cancelled.set()
            raise AssertionError("Stalled work unexpectedly resumed")

        worker = IngestionWorker(
            queue, stalled, WorkerSettings(concurrency=1, shutdown_seconds=0.03), RetryPolicy()
        )
        assert not await asyncio.wait_for(worker.run(stop), timeout=2)
        assert cancelled.is_set()
        queue.finalize.assert_not_awaited()

    asyncio.run(check())


def test_worker_retry_poll_uses_database_failure_without_disclosing_details() -> None:
    async def check() -> None:
        stop = asyncio.Event()
        queue = AsyncMock(spec=IngestionQueue)
        calls = 0

        async def claim(*_args: object) -> None:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise PersistenceError(PersistenceIssue.DATABASE_FAILURE)
            if calls == 2:
                raise QueueError(QueueIssue.STALE_LEASE)
            stop.set()

        queue.claim.side_effect = claim
        worker = IngestionWorker(
            queue, AsyncMock(), WorkerSettings(concurrency=1, poll_seconds=0.01), RetryPolicy()
        )
        assert await asyncio.wait_for(worker.run(stop), timeout=2)
        assert calls == 3

    asyncio.run(check())


def test_worker_startup_and_safe_configuration_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = AsyncMock()
    read = AsyncMock(return_value=None)
    run = AsyncMock(return_value=True)
    monkeypatch.setattr(ingestion_worker, "create_database_engine", lambda _settings: engine)
    monkeypatch.setattr(ingestion_worker, "create_session_factory", lambda _engine: AsyncMock())
    monkeypatch.setattr(ingestion_worker.IngestionQueue, "get", read)
    monkeypatch.setattr(ingestion_worker.IngestionWorker, "run", run)
    monkeypatch.setattr(sys, "argv", ["worker", "--artifact-root", str(tmp_path)])
    assert ingestion_worker.main() == 0
    engine.dispose.assert_awaited_once()
    read.assert_awaited_once()
    run.assert_awaited_once()
    monkeypatch.setattr(
        sys, "argv", ["worker", "--artifact-root", str(tmp_path), "--concurrency", "0"]
    )
    assert ingestion_worker.main() == 1
    with pytest.raises(ArtifactError, match="artifact_io"):
        LocalArtifactStore(tmp_path / "absent").check_ready()
