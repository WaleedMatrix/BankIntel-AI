"""Evaluate permission-screened local PDFs using a disposable PostgreSQL database."""

import argparse
import asyncio
import json
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

import pypdfium2  # type: ignore[import-untyped]
from pydantic import Field
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.core.config import Settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory
from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.evidence_eligibility import evaluate_eligibility
from bankintel.documents.extraction import PageContent, QualityFlag
from bankintel.documents.extraction_history import (
    ExtractionAttempt,
    ExtractionConfiguration,
    ExtractionHistory,
)
from bankintel.documents.identity import Contract
from bankintel.documents.ingestion_contracts import (
    IngestionRequest,
    Job,
    JobStatus,
    RetryPolicy,
    WorkerSettings,
)
from bankintel.documents.ingestion_processor import IngestionProcessor, inspect_ocr
from bankintel.documents.ingestion_queue import IngestionQueue
from bankintel.documents.ingestion_schema import jobs
from bankintel.documents.ingestion_worker import IngestionWorker
from bankintel.documents.large_pdf import RangeMetrics
from bankintel.documents.manifest import IngestionManifest, Label, RightsStatus, SourceEntry
from bankintel.documents.ocr_engine import OcrConfig, OcrLimits
from bankintel.documents.pdf import PdfLimits
from bankintel.documents.pdf_ranges import PROFILE, ReviewedPdf
from bankintel.documents.persistence_schema import runs, versions
from bankintel.documents.validation import AcceptedInput, evaluate_manifest


class Case(Contract):
    manifest: IngestionManifest
    local_rights_ref: Label
    expected_job: Literal[JobStatus.COMPLETED, JobStatus.FAILED]
    physical_pages: Annotated[int, Field(ge=1)]
    required_table_pages: tuple[int, ...] = ()


class Corpus(Contract):
    sources: tuple[SourceEntry, ...]
    cases: tuple[Case, ...]


async def _wait(queue: IngestionQueue, submitted: list[Job]) -> list[Job]:
    while True:
        snapshot: list[Job] = []
        for original in submitted:
            finished = await queue.get(original.job_id)
            if finished is not None and finished.finished_at is not None:
                snapshot.append(finished)
        if len(snapshot) == len(submitted):
            return snapshot
        await asyncio.sleep(0.05)


def _summarize(attempt: ExtractionAttempt) -> dict[str, object]:
    result = attempt.result
    return {
        "extraction_status": result.status,
        "parser_page_count": result.page_count,
        "assessed_pages": len(result.pages),
        "native_text_pages": sum(
            bool(page.raw_text and page.raw_text.strip()) for page in result.pages
        ),
        "ocr_routed_pages": sum(page.ocr_required for page in result.pages),
        "ocr_recognized_pages": sum(
            page.ocr is not None and page.ocr.status == "recognized" for page in result.pages
        ),
        "blank_pages": sum(page.content is PageContent.BLANK for page in result.pages),
        "review_pages": sum(
            page.content is PageContent.REVIEW_REQUIRED
            or QualityFlag.LAYOUT_UNCERTAIN in page.quality_flags
            for page in result.pages
        ),
        "blocks": len(result.blocks),
        "tables": sum(block.table is not None for block in result.blocks),
        "table_cells": sum(
            len(row) for block in result.blocks if block.table for row in block.table.rows
        ),
        "native_failure_pages": [
            page.page_number for page in result.pages if page.content is PageContent.NATIVE_FAILURE
        ],
        "pages_with_errors": sorted(
            {error.page_number for error in result.errors if error.page_number}
        ),
        "warnings": dict(Counter(error.code for error in result.errors)),
        "flags": sorted(
            set(result.quality_flags).union(
                flag for page in result.pages for flag in page.quality_flags
            )
        ),
        "processing_seconds": (attempt.completed_at - attempt.started_at).total_seconds(),
    }


async def evaluate(
    corpus: Corpus,
    staging: Path,
    root: Path,
    sessions: async_sessionmaker[AsyncSession],
    *,
    reprocess: bool = False,
    reviewed_pdfs: Mapping[str, ReviewedPdf] | None = None,
    observe_attempt: Callable[[ExtractionAttempt], None] | None = None,
) -> dict[str, object]:
    async with sessions.begin() as session:
        marker = await session.scalar(text("SELECT current_setting('bankintel.disposable', true)"))
        if marker != "on":
            raise RuntimeError("Public evaluation requires a marked disposable database")
        count = await session.scalar(select(func.count()).select_from(versions))
        if count != (len(corpus.cases) if reprocess else 0):
            raise RuntimeError("Public evaluation catalog differs from the selected mode")
    catalog = DocumentCatalog(sessions, LocalArtifactStore(root))
    queue = IngestionQueue(sessions, catalog)
    from_history = ExtractionHistory(sessions)
    registry = {source.source_id: source for source in corpus.sources}
    engine = inspect_ocr(OcrConfig.from_environment())
    if engine.issue is not None and reviewed_pdfs is None:
        raise RuntimeError("Public evaluation requires the configured English OCR engine")
    for source in registry.values():
        await catalog.register_source(source)
    submitted: list[Job] = []
    prior: dict[str, list[ExtractionAttempt]] = {}
    by_case: dict[str, dict[str, object]] = {}
    for case in corpus.cases:
        manifest = case.manifest
        label = manifest.version.document.document_key
        if (
            label in by_case
            or manifest.rights.status is not RightsStatus.UNREVIEWED
            or manifest.provenance.kind != "public"
            or manifest.access != "public"
        ):
            raise RuntimeError("Invalid public evaluation case")
        summary: dict[str, object] = {"expected_job": case.expected_job}
        by_case[label] = summary
        intake = evaluate_manifest(manifest.model_dump_json().encode(), staging, registry, {})
        summary["intake"] = intake.outcome
        if not isinstance(intake, AcceptedInput):
            summary["intake_issue"] = intake.issue
            continue
        if reprocess:
            old = await catalog.get_version(manifest.version.version_id)
            if old is None or old.manifest != manifest:
                raise RuntimeError("Historical evaluation manifest differs")
            prior[label] = []
            for stored in await from_history.history(manifest.version.version_id):
                earlier = await from_history.get_run(stored.run_id)
                if earlier is None:
                    raise RuntimeError("Historical run disappeared")
                prior[label].append(earlier)
            if not prior[label]:
                raise RuntimeError("Expected original evaluation history")
        content = (staging / manifest.relative_path).read_bytes()
        reviewed = reviewed_pdfs is not None
        if reviewed and manifest.version.version_id not in (reviewed_pdfs or {}):
            raise RuntimeError("Expected an exact trusted profile selection")
        request = IngestionRequest(
            request_key=f"public-evaluation-{uuid4().hex}",
            version_id=manifest.version.version_id,
            configuration=ExtractionConfiguration(
                pdf=PdfLimits(),
                ocr=None if reviewed else OcrLimits(),
                required_table_pages=case.required_table_pages,
                native_profile=PROFILE if reviewed else None,
            ),
            max_attempts=1 if reviewed else 3,
        )
        job = await queue.register_and_submit(intake, content, request)
        if not reviewed:
            with pypdfium2.PdfDocument(content) as document:
                if len(document) != case.physical_pages:
                    raise RuntimeError("Physical page count differs from the reviewed inventory")
        summary["physical_pages"] = case.physical_pages
        if await queue.submit(request) != job:
            raise RuntimeError("Public job submission did not replay exactly")
        if await catalog.allows_redistribution(request.version_id):
            raise RuntimeError("Public evaluation must retain the redistribution block")
        submitted.append(job)

    range_metrics: list[RangeMetrics] = []
    processor = IngestionProcessor(
        catalog,
        engine,
        reviewed_pdfs=reviewed_pdfs,
        observe_range=range_metrics.append if reviewed_pdfs is not None else None,
    )
    stop = asyncio.Event()
    worker = IngestionWorker(
        queue, processor.process, WorkerSettings(concurrency=1, poll_seconds=0.05), RetryPolicy()
    )
    task = asyncio.create_task(worker.run(stop))
    try:
        finished = await asyncio.wait_for(_wait(queue, submitted), timeout=600)
    finally:
        stop.set()
        if not await task:
            raise RuntimeError("Public evaluation worker did not drain")

    retries = 0
    final_states: Counter[str] = Counter()
    for job in finished:
        record = await catalog.get_version(job.request.version_id)
        if record is None or job.result_run_id is None:
            raise RuntimeError("Public evaluation record or extraction is missing")
        label = record.manifest.version.document.document_key
        result = await from_history.get_run(job.result_run_id)
        if result is None or result.result.version != record.manifest.version:
            raise RuntimeError("Public extraction reconstruction failed")
        verified = await catalog.read_artifact(job.request.version_id)
        if verified != (staging / record.manifest.relative_path).read_bytes():
            raise RuntimeError("Public original comparison failed")
        if await queue.submit(job.request) != job:
            raise RuntimeError("Terminal public job did not replay exactly")
        history = await queue.history(job.job_id)
        if not history or history[-1].result_run_id != job.result_run_id:
            raise RuntimeError("Public ingestion history reconstruction failed")
        retries += len(history) - 1
        final_states[result.result.status] += 1
        old_runs = prior.get(label, [])
        for older in old_runs:
            if await from_history.get_run(older.run_id) != older:
                raise RuntimeError("Historical evaluation evidence changed")
        eligibility = evaluate_eligibility(
            record.manifest,
            result,
            selected_run_id=job.result_run_id,
            review_confirmed=reviewed_pdfs is None,
        )
        by_case[label].update(
            _summarize(result),
            job_status=job.status,
            artifact_integrity="verified",
            attempts=len(history),
            failure=job.failure,
            run_id=str(result.run_id),
            configuration_sha256=result.configuration.sha256,
            required_table_pages=result.configuration.required_table_pages,
            eligible_structured_tables=len(eligibility.structured_tables),
            evidence_issue=eligibility.issue,
            review_required=eligibility.review_required,
            historical_runs=[
                {
                    "run_id": str(run.run_id),
                    "configuration_sha256": run.configuration.sha256,
                    "extraction_status": run.result.status,
                }
                for run in old_runs
            ],
        )
        if reviewed_pdfs is not None:
            by_case[label]["ranges"] = [
                {**asdict(metric), "request": metric.request.model_dump(mode="json")}
                for metric in range_metrics
                if metric.request.reviewed.content_sha256 == record.manifest.content_sha256
            ]
        if observe_attempt is not None:
            observe_attempt(result)
    async with sessions() as session:
        stored_jobs = await session.scalar(select(func.count()).select_from(jobs))
        stored_versions = await session.scalar(select(func.count()).select_from(versions))
        stored_runs = await session.scalar(select(func.count()).select_from(runs))
    return {
        "documents": by_case,
        "submitted": len(submitted),
        "terminal": len(finished),
        "extraction_counts": dict(final_states),
        "retries": retries,
        "lost_jobs": len(submitted) - len(finished),
        "duplicate_jobs": int(stored_jobs or 0) - len(submitted) * (2 if reprocess else 1),
        "duplicate_versions": int(stored_versions or 0) - len(submitted),
        "duplicate_completions": len(finished) - len({job.result_run_id for job in finished}),
        "earlier_extraction_runs": int(stored_runs or 0) - len(finished),
        "preserved_prior_runs": sum(map(len, prior.values())),
    }


async def _run(corpus: Corpus, staging: Path, root: Path, reprocess: bool) -> dict[str, object]:
    engine = create_database_engine(Settings(environment="test", _env_file=None))
    try:
        return await evaluate(
            corpus, staging, root, create_session_factory(engine), reprocess=reprocess
        )
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("staging", type=Path)
    parser.add_argument("private_root", type=Path)
    parser.add_argument("--reprocess", action="store_true")
    args = parser.parse_args()
    corpus = Corpus.model_validate_json(args.manifest.read_bytes())
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        result = runner.run(_run(corpus, args.staging, args.private_root, args.reprocess))
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
