"""Bounded queue and ownership for the existing in-process workflow service."""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException

from bankintel.orchestration.contracts import (
    RunOutcome,
    RunSummary,
    WorkflowRequest,
    WorkflowResults,
)
from bankintel.orchestration.service import TrustedPrincipal, WorkflowError, WorkflowService

RunKind = Literal["grounded", "research", "financial", "compliance", "integrated"]


@dataclass
class LiveRun:
    id: UUID
    owner: TrustedPrincipal
    key: UUID
    request: WorkflowRequest
    kind: RunKind
    customer: str | None
    scenario: str | None
    created_at: datetime
    phase: Literal["queued", "running", "finished", "failed"] = "queued"
    summary: RunSummary | None = None


class LiveRuns:
    def __init__(self, service: WorkflowService) -> None:
        self.service = service
        self.runs: dict[UUID, LiveRun] = {}
        self._queue: asyncio.Queue[LiveRun] = asyncio.Queue(maxsize=3)
        self._worker = asyncio.create_task(self._work())

    def submit(
        self,
        owner: TrustedPrincipal,
        key: UUID,
        request: WorkflowRequest,
        kind: RunKind,
        customer: str | None,
        scenario: str | None,
    ) -> LiveRun:
        for run in self.runs.values():
            if run.owner == owner and run.key == key:
                if (run.kind, run.request, run.customer, run.scenario) != (
                    kind,
                    request,
                    customer,
                    scenario,
                ):
                    raise HTTPException(409, "idempotency_conflict")
                return run
        if len(self.runs) >= 16:
            raise HTTPException(503, "workflow_retention_limit")
        if self._queue.full():
            raise HTTPException(429, "workflow_queue_full")
        run = LiveRun(uuid4(), owner, key, request, kind, customer, scenario, datetime.now(UTC))
        self.runs[run.id] = run
        self._queue.put_nowait(run)
        return run

    def visible(self, actor: TrustedPrincipal) -> tuple[LiveRun, ...]:
        return tuple(run for run in self.runs.values() if actor.human or run.owner == actor)

    def get(self, identity: UUID, actor: TrustedPrincipal) -> LiveRun:
        run = self.runs.get(identity)
        if run is None or (run.owner != actor and not actor.human):
            raise HTTPException(404, "workflow_unavailable")
        return run

    async def outcome(self, run: LiveRun, actor: TrustedPrincipal) -> RunOutcome:
        if run.phase in {"queued", "failed"}:
            return RunOutcome(
                summary=run.summary or RunSummary(run_id=run.id, stage="running"),
                results=WorkflowResults(),
            )
        try:
            return await self.service.get_outcome(run.id, actor)
        except WorkflowError:
            if run.phase != "running":
                raise HTTPException(404, "workflow_unavailable") from None
            return RunOutcome(
                summary=RunSummary(run_id=run.id, stage="running"), results=WorkflowResults()
            )

    async def close(self) -> None:
        self._worker.cancel()
        await asyncio.gather(self._worker, return_exceptions=True)

    async def _work(self) -> None:
        while True:
            run = await self._queue.get()
            run.phase = "running"
            try:
                # A reviewer can just have acquired the workflow lock.
                for attempt in range(5):
                    try:
                        run.summary = await self.service.start(
                            run.request, run.owner, run_id=run.id
                        )
                        break
                    except WorkflowError as error:
                        if str(error) != "workflow_busy" or attempt == 4:
                            raise
                        await asyncio.sleep(0.1)
                run.phase = "finished"
            except Exception:
                run.summary = RunSummary(
                    run_id=run.id, stage="failed", issue="workflow_unavailable"
                )
                run.phase = "failed"
            finally:
                self._queue.task_done()
