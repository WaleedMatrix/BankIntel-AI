"""Run the fixed synthetic ingestion batch with one and two worker slots."""

import argparse
import asyncio
import statistics
import subprocess
import sys
import tracemalloc
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction import ExtractionStatus
from bankintel.documents.extraction_history import ExtractionConfiguration, ExtractionHistory
from bankintel.documents.identity import DocumentIdentity, DocumentVersionIdentity
from bankintel.documents.ingestion_contracts import (
    Claim,
    FailureCode,
    IngestionRequest,
    Job,
    JobStatus,
    Outcome,
    RetryPolicy,
    WorkerSettings,
)
from bankintel.documents.ingestion_metrics import queue_metrics
from bankintel.documents.ingestion_processor import IngestionProcessor, OcrRuntime
from bankintel.documents.ingestion_queue import IngestionQueue
from bankintel.documents.ingestion_worker import IngestionWorker
from bankintel.documents.manifest import SourceEntry, SourceKind
from bankintel.documents.ocr_engine import OcrLimits
from bankintel.documents.pdf import PdfLimits
from bankintel.documents.persistence_schema import runs, versions
from bankintel.documents.validation import AcceptedInput
from scripts import evaluate_native_pdfs, evaluate_ocr

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Case:
    label: str
    fixture: str
    corpus: str = "native"
    use_ocr: bool = False
    expected: ExtractionStatus = ExtractionStatus.COMPLETE


CASES = (
    Case("regulatory", "circular"),
    Case("multi_native", "policy"),
    Case("ruled_table", "statement"),
    Case("scanned", "clean", "ocr", True),
    Case("mixed", "multi", "ocr", True),
    Case("revision", "circular"),
    Case("partial", "mixed", expected=ExtractionStatus.PARTIAL),
    Case("invalid", "truncated", expected=ExtractionStatus.FAILED),
    Case("retryable", "columns"),
)


def _fixture(case: Case, prefix: str) -> tuple[AcceptedInput, bytes]:
    if case.corpus == "native":
        native = next(
            item for item in evaluate_native_pdfs.annotations() if item.name == case.fixture
        )
        intake, content = evaluate_native_pdfs.load_fixture(native)
    else:
        intake, content = evaluate_ocr.load_fixture(case.fixture)
    original = intake.manifest
    doc = DocumentIdentity(
        source_id=f"{prefix}-{original.version.document.source_id}",
        document_key=original.version.document.document_key,
    )
    version = DocumentVersionIdentity(
        document=doc,
        version_key="fixture-2" if case.label == "revision" else original.version.version_key,
    )
    manifest = original.model_copy(
        update={
            "version": version,
            "supersedes": original.version.version_key if case.label == "revision" else None,
        }
    )
    return AcceptedInput(outcome="accepted", manifest=manifest), content


async def _terminal(queue: IngestionQueue, requests: dict[str, Job]) -> dict[str, Job]:
    pending = dict(requests)
    terminal: dict[str, Job] = {}
    while pending:
        for label, job in tuple(pending.items()):
            current = await queue.get(job.job_id)
            assert current is not None
            if current.finished_at is not None:
                terminal[label] = current
                del pending[label]
        if pending:
            await asyncio.sleep(0.05)
    return terminal


async def run_batch(
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
    runtime: OcrRuntime,
    concurrency: int,
) -> dict[str, object]:
    store = LocalArtifactStore(root)
    catalog = DocumentCatalog(sessions, store)
    queue = IngestionQueue(sessions, catalog)
    retry = RetryPolicy(base_seconds=0.05, jitter_fraction=0.0)
    batch: dict[str, Job] = {}
    prefix = f"synthetic-{uuid4().hex[:8]}"
    processor = IngestionProcessor(catalog, runtime)
    retry_content: bytes = b""
    retry_digest = ""
    tracemalloc.start()
    try:
        intake_start = perf_counter()
        for case in CASES:
            intake, content = _fixture(case, prefix)
            manifest = intake.manifest
            await catalog.register_source(
                SourceEntry(
                    source_id=manifest.version.document.source_id,
                    institution=manifest.institution,
                    kind=SourceKind.SYNTHETIC,
                )
            )
            request = IngestionRequest(
                request_key=f"{prefix}-{case.label}",
                version_id=manifest.version.version_id,
                configuration=ExtractionConfiguration(
                    pdf=PdfLimits(), ocr=OcrLimits() if case.use_ocr else None
                ),
            )
            batch[case.label] = await queue.register_and_submit(intake, content, request)
            if case.label == "retryable":
                retry_content, retry_digest = content, manifest.content_sha256
        assert await queue.submit(batch["regulatory"].request) == batch["regulatory"]
        # Simulate a temporarily unavailable original inside the disposable artifact directory.
        # Restore only from the verified fixture bytes after the first failed read.
        assert retry_digest
        (root / retry_digest[:2] / retry_digest).unlink()
        stop = asyncio.Event()

        async def process(claim: Claim) -> Outcome:
            outcome = await processor.process(claim)
            if claim.job.job_id == batch["retryable"].job_id and claim.job.attempt_count == 1:
                assert outcome == Outcome(failure=FailureCode.ARTIFACT_UNAVAILABLE)
                await asyncio.to_thread(store.publish, retry_digest, retry_content)
            return outcome

        worker = IngestionWorker(
            queue, process, WorkerSettings(concurrency=concurrency, poll_seconds=0.03), retry
        )
        work_start = perf_counter()
        running = asyncio.create_task(worker.run(stop))
        try:
            terminal = await asyncio.wait_for(_terminal(queue, batch), timeout=60)
        finally:
            stop.set()
            assert await running
        elapsed = perf_counter() - work_start
        total_elapsed = perf_counter() - intake_start
        _, memory = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    fresh = IngestionQueue(sessions, DocumentCatalog(sessions, store))
    extraction = ExtractionHistory(sessions)
    outcomes: dict[str, dict[str, str | float | int]] = {}
    waits: list[float] = []
    durations: list[float] = []
    for case in CASES:
        job = terminal[case.label]
        assert await fresh.get(job.job_id) == job
        assert job.result_run_id is not None and job.finished_at is not None and job.started_at
        evidence = await extraction.get_run(job.result_run_id)
        assert evidence is not None, case.label
        assert evidence.result.status is case.expected, (
            case.label,
            evidence.result.status,
            tuple(error.code for error in evidence.result.errors),
        )
        assert evidence.result.version.version_id == job.request.version_id
        assert job.status is (
            JobStatus.FAILED if case.expected is ExtractionStatus.FAILED else JobStatus.COMPLETED
        )
        history = await fresh.history(job.job_id)
        assert len(history) == (2 if case.label == "retryable" else 1)
        assert history[-1].result_run_id == job.result_run_id
        if case.label == "retryable":
            assert history[0].failure is FailureCode.ARTIFACT_UNAVAILABLE
            assert history[0].disposition is JobStatus.RETRY_WAIT
        waiting = (job.started_at - job.created_at).total_seconds()
        duration = (job.finished_at - job.created_at).total_seconds()
        waits.append(waiting)
        durations.append(duration)
        outcomes[case.label] = {
            "expected_extraction": case.expected.value,
            "actual_extraction": evidence.result.status.value,
            "job": job.status.value,
            "attempts": len(history),
            "wait_seconds": waiting,
            "end_to_end_seconds": duration,
        }
    ids = {job.request.version_id for job in terminal.values()}
    async with sessions() as session:
        version_count = await session.scalar(
            select(func.count()).select_from(versions).where(versions.c.version_id.in_(ids))
        )
        run_count = await session.scalar(
            select(func.count()).select_from(runs).where(runs.c.version_id.in_(ids))
        )
    assert version_count == run_count == len(CASES) == len(ids)
    metrics = await queue_metrics(sessions)
    return {
        "worker_slots": concurrency,
        "submitted": len(batch),
        "terminal": len(terminal),
        "completed": sum(job.status is JobStatus.COMPLETED for job in terminal.values()),
        "failed": sum(job.status is JobStatus.FAILED for job in terminal.values()),
        "replayed_submissions": 1,
        "processing_seconds": elapsed,
        "batch_seconds_including_intake": total_elapsed,
        "throughput_per_second": len(batch) / elapsed,
        "mean_queue_wait_seconds": statistics.mean(waits),
        "mean_end_to_end_seconds": statistics.mean(durations),
        "max_end_to_end_seconds": max(durations),
        "mean_processing_attempt_seconds": metrics.processing.mean_seconds,
        "processing_attempts": metrics.processing.samples,
        "retry_recovered": 1,
        "duplicate_versions": version_count - len(ids),
        "duplicate_runs": run_count - len(batch),
        "lost_jobs": len(batch) - len(terminal),
        "peak_traced_parent_bytes": memory,
        "cases": outcomes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-service", action="store_true")
    args = parser.parse_args()
    options = ["--database-service"] if args.database_service else []
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--database",
            "--require-database",
            *options,
            "-q",
            "-s",
            "tests/integration/test_ingestion.py",
            "-k",
            "benchmark_batch",
        ],
        cwd=ROOT,
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
