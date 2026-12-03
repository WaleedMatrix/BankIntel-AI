"""Deterministic tests for queue bounds, ownership and workflow service failures."""

import asyncio
from collections.abc import AsyncIterator
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from bankintel.api.live_runs import LiveRun, LiveRuns
from bankintel.orchestration.contracts import (
    RunOutcome,
    RunSummary,
    WorkflowRequest,
    WorkflowResults,
)
from bankintel.orchestration.service import TrustedPrincipal, WorkflowError, WorkflowService

pytestmark = pytest.mark.anyio
OWNER = TrustedPrincipal("analyst", "local-synthetic")
OTHER = TrustedPrincipal("other", "local-synthetic")
REVIEWER = TrustedPrincipal("reviewer", "local-synthetic", human=True)
REQUEST = WorkflowRequest(objective="Inspect the synthetic policy.")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def queue() -> AsyncIterator[tuple[LiveRuns, Mock]]:
    service = Mock(spec=WorkflowService)
    runs = LiveRuns(service)
    try:
        yield runs, service
    finally:
        await runs.close()


async def until_terminal(run: LiveRun) -> None:
    async with asyncio.timeout(3):
        while run.phase in {"queued", "running"}:
            await asyncio.sleep(0.01)


async def test_queue_owner_visibility_and_missing_checkpoints(queue: tuple[LiveRuns, Mock]) -> None:
    runs, service = queue
    key = uuid4()
    run = runs.submit(OWNER, key, REQUEST, "research", None, None)
    assert runs.submit(OWNER, key, REQUEST, "research", None, None) is run
    other = runs.submit(OTHER, key, REQUEST, "research", None, None)
    assert other.id != run.id
    assert runs.visible(OWNER) == (run,)
    assert runs.visible(REVIEWER) == (run, other)
    assert runs.get(run.id, REVIEWER) is run
    for unknown in (run.id, uuid4()):
        with pytest.raises(HTTPException, match="workflow_unavailable"):
            runs.get(unknown, OTHER)
    assert run.phase == "queued"
    assert (await runs.outcome(run, OWNER)).summary.stage == "running"
    service.get_outcome.assert_not_awaited()
    entered, release = asyncio.Event(), asyncio.Event()

    async def start(
        request: WorkflowRequest, actor: TrustedPrincipal, *, run_id: UUID
    ) -> RunSummary:
        assert request == REQUEST and actor in {OWNER, OTHER}
        entered.set()
        await release.wait()
        return RunSummary(run_id=run_id, stage="review_required")

    service.start.side_effect = start
    service.get_outcome.side_effect = WorkflowError("run_unavailable")
    async with asyncio.timeout(3):
        await entered.wait()
    assert run.phase == "running"
    assert (await runs.outcome(run, OWNER)).summary.stage == "running"
    release.set()
    await until_terminal(run)
    assert run.phase == "finished"
    with pytest.raises(HTTPException, match="workflow_unavailable"):
        await runs.outcome(run, OWNER)
    expected = RunOutcome(
        summary=RunSummary(run_id=run.id, stage="review_required"), results=WorkflowResults()
    )
    service.get_outcome.side_effect = None
    service.get_outcome.return_value = expected
    assert await runs.outcome(run, REVIEWER) == expected
    service.get_outcome.assert_awaited_with(run.id, REVIEWER)


async def test_queue_and_retention_limits_are_enforced(queue: tuple[LiveRuns, Mock]) -> None:
    runs, service = queue
    service.start.side_effect = lambda request, actor, run_id: RunSummary(
        run_id=run_id, stage="review_required"
    )
    first = [runs.submit(OWNER, uuid4(), REQUEST, "research", None, None) for _ in range(3)]
    with pytest.raises(HTTPException, match="workflow_queue_full") as error:
        runs.submit(OWNER, uuid4(), REQUEST, "research", None, None)
    assert error.value.status_code == 429
    for run in first:
        await until_terminal(run)
    for _ in range(13):
        await until_terminal(runs.submit(OWNER, uuid4(), REQUEST, "research", None, None))
    with pytest.raises(HTTPException, match="workflow_retention_limit") as error:
        runs.submit(OWNER, uuid4(), REQUEST, "research", None, None)
    assert error.value.status_code == 503
    assert runs.submit(OWNER, first[0].key, REQUEST, "research", None, None) is first[0]


@pytest.mark.parametrize(
    ("errors", "calls", "phase"),
    [
        (["workflow_busy"], 2, "finished"),
        (["workflow_busy"] * 5, 5, "failed"),
        (["private service diagnostic"], 1, "failed"),
    ],
)
async def test_queue_retries_only_lock_contention_and_redacts_final_error(
    queue: tuple[LiveRuns, Mock], errors: list[str], calls: int, phase: str
) -> None:
    runs, service = queue
    run = runs.submit(OWNER, uuid4(), REQUEST, "research", None, None)
    service.start.side_effect = [
        *(WorkflowError(message) for message in errors),
        RunSummary(run_id=run.id, stage="review_required"),
    ]
    await until_terminal(run)
    assert run.phase == phase and service.start.await_count == calls
    assert run.summary is not None
    if phase == "failed":
        outcome = await runs.outcome(run, OWNER)
        assert outcome.summary.stage == "failed"
        assert outcome.summary.issue == "workflow_unavailable"
        service.get_outcome.assert_not_awaited()
    else:
        assert run.summary.stage == "review_required"
