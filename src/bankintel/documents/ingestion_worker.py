"""Dedicated process entry point for the durable document queue."""

import argparse
import asyncio
import logging
import os
import signal
from collections.abc import Awaitable, Callable
from datetime import timedelta
from pathlib import Path
from types import FrameType
from uuid import uuid4

from bankintel.core.config import get_settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory
from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.ingestion_contracts import (
    Claim,
    Outcome,
    QueueError,
    RetryPolicy,
    WorkerSettings,
)
from bankintel.documents.ingestion_processor import IngestionProcessor, inspect_ocr
from bankintel.documents.ingestion_queue import IngestionQueue
from bankintel.documents.ocr_engine import OcrConfig
from bankintel.documents.persistence import PersistenceError, PersistenceIssue

_LOG = logging.getLogger(__name__)
Processor = Callable[[Claim], Awaitable[Outcome]]


class IngestionWorker:
    def __init__(
        self,
        queue: IngestionQueue,
        process: Processor,
        settings: WorkerSettings,
        retry: RetryPolicy,
    ) -> None:
        self._queue = queue
        self._process = process
        self._settings = settings
        self._retry = retry
        self._lease = timedelta(seconds=settings.lease_seconds)
        self._worker_id = uuid4()

    async def _handle(self, claim: Claim) -> None:
        work = asyncio.ensure_future(self._process(claim))
        owns_lease = True
        try:
            while not work.done() and owns_lease:
                done, _ = await asyncio.wait({work}, timeout=self._settings.lease_seconds / 3)
                if not done:
                    try:
                        await self._queue.renew(claim, self._lease)
                    except QueueError:
                        owns_lease = False
                        _LOG.info("event=ingestion_lease_lost")
                    except PersistenceError as error:
                        if error.issue is not PersistenceIssue.DATABASE_FAILURE:
                            raise
                        _LOG.warning("event=ingestion_heartbeat_unavailable")
            outcome = await work
            if owns_lease:
                finished = await self._queue.finalize(claim, outcome, self._retry)
                _LOG.info(
                    "event=ingestion_attempt_finished disposition=%s failure=%s extraction=%s",
                    finished.disposition,
                    finished.failure,
                    finished.extraction_status,
                )
        finally:
            if not work.done():
                work.cancel()
                await asyncio.gather(work, return_exceptions=True)

    async def _slot(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                job = await self._queue.claim(self._worker_id, self._lease, self._retry)
                if job is not None:
                    await self._handle(job)
                    continue
            except QueueError:
                _LOG.info("event=ingestion_fence_rejected")
            except PersistenceError as error:
                if error.issue is not PersistenceIssue.DATABASE_FAILURE:
                    raise
                _LOG.warning("event=ingestion_database_unavailable")
            try:
                await asyncio.wait_for(stop.wait(), self._settings.poll_seconds)
            except TimeoutError:
                pass

    async def run(self, stop: asyncio.Event) -> bool:
        slots = [asyncio.create_task(self._slot(stop)) for _ in range(self._settings.concurrency)]
        stopping = asyncio.create_task(stop.wait())
        try:
            await asyncio.wait([*slots, stopping], return_when=asyncio.FIRST_COMPLETED)
            stop.set()
            _, pending = await asyncio.wait(slots, timeout=self._settings.shutdown_seconds)
            if pending:
                _LOG.warning("event=ingestion_shutdown_timeout")
                return False
            await asyncio.gather(*slots)
            return True
        finally:
            stopping.cancel()
            for slot in slots:
                slot.cancel()
            await asyncio.gather(stopping, *slots, return_exceptions=True)


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-root", type=Path, required=True)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--poll-seconds", type=float, default=1)
    parser.add_argument("--lease-seconds", type=float, default=45)
    parser.add_argument("--shutdown-seconds", type=float, default=70)
    parser.add_argument("--retry-base-seconds", type=float, default=2)
    parser.add_argument("--retry-max-seconds", type=float, default=300)
    parser.add_argument("--retry-jitter-fraction", type=float, default=0.2)
    return parser.parse_args()


async def _serve(store: LocalArtifactStore, settings: WorkerSettings, retry: RetryPolicy) -> int:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()

    def request_stop(_signum: int, _frame: FrameType | None) -> None:
        loop.call_soon_threadsafe(stop.set)

    signals = (signal.SIGINT, signal.SIGTERM)
    previous = {signum: signal.signal(signum, request_stop) for signum in signals}
    engine = create_database_engine(get_settings())
    drained = True
    try:
        sessions = create_session_factory(engine)
        catalog = DocumentCatalog(sessions, store)
        queue = IngestionQueue(sessions, catalog)
        await asyncio.to_thread(store.check_ready)
        await queue.get(uuid4())
        ocr = await asyncio.to_thread(inspect_ocr, OcrConfig.from_environment())
        _LOG.info(
            "event=ingestion_worker_started concurrency=%s ocr_issue=%s",
            settings.concurrency,
            ocr.issue,
        )
        worker = IngestionWorker(
            queue,
            IngestionProcessor(catalog, ocr).process,
            settings,
            retry,
        )
        drained = await worker.run(stop)
    finally:
        await engine.dispose()
        for signum, handler in previous.items():
            signal.signal(signum, handler)
    if not drained:
        # Cancelling an await cannot stop a synchronous storage call in its executor thread.
        # No lease was released early. The next process recovers it after expiry.
        os._exit(2)
    _LOG.info("event=ingestion_worker_stopped")
    return 0


def main() -> int:
    args = _arguments()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        settings = WorkerSettings(
            concurrency=args.concurrency,
            poll_seconds=args.poll_seconds,
            lease_seconds=args.lease_seconds,
            shutdown_seconds=args.shutdown_seconds,
        )
        retry = RetryPolicy(
            base_seconds=args.retry_base_seconds,
            max_seconds=args.retry_max_seconds,
            jitter_fraction=args.retry_jitter_fraction,
        )
        store = LocalArtifactStore(args.artifact_root)
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            return runner.run(_serve(store, settings, retry))
    except Exception:
        _LOG.error("event=ingestion_worker_failed")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
