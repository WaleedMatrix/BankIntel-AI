"""Capture only approved synthetic workflow projections from the Task 502 tests."""

import argparse
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import UUID

import pytest

from bankintel.orchestration.contracts import (
    ReviewSubmission,
    RunSummary,
    WorkflowRequest,
)
from bankintel.orchestration.service import TrustedPrincipal, WorkflowService
from scripts.export_frontend_demo import report_summary


def record(destination: Path, pytest_args: list[str]) -> int:
    traces: dict[UUID, dict[str, Any]] = {}
    grounding: dict[str, Any] = {}
    original_start = WorkflowService.start
    original_review = WorkflowService.submit_review

    async def start(
        service: WorkflowService, request: WorkflowRequest, actor: TrustedPrincipal
    ) -> RunSummary:
        summary = await original_start(service, request, actor)
        route = summary.routing
        assert route is not None
        agents = route.specialists
        kind = agents[0] if len(agents) == 1 else "integrated"
        outcome = await service.get_outcome(summary.run_id, actor)
        events = await service.get_trace(summary.run_id, actor)
        reports = [
            report_summary(result.result)
            for result in (outcome.results.financial_report, outcome.results.compliance_report)
            if result is not None
        ]
        traces[summary.run_id] = {
            "id": str(summary.run_id),
            "kind": kind,
            "objective": request.objective,
            "route": route.method,
            "agents": agents,
            "stage": summary.stage,
            "outcome": summary.stage,
            "elapsed": (events[-1].completed_at - events[0].started_at).total_seconds() * 1000,
            "calls": summary.tool_calls,
            "at": events[0].started_at.isoformat(),
            "steps": [
                {
                    "step": event.step,
                    "agent": event.agent,
                    "action": event.action,
                    "tool": event.tool,
                    "status": event.status,
                    "code": event.code,
                    "duration": event.duration_ms,
                    "started": event.started_at.isoformat(),
                    "completed": event.completed_at.isoformat(),
                    "execution": str(event.execution_id) if event.execution_id else None,
                    "review": event.review_required,
                }
                for event in events
            ],
            "digest": summary.challenge.draft_digest if summary.challenge else None,
            "reports": reports,
            "customer": "customer-01" if request.financial else None,
            "scenario": "compliance-00" if request.compliance else None,
        }
        if kind == "research" and outcome.results.answer and outcome.results.page:
            (claim,) = outcome.results.answer.result.claims
            raw = claim.citation.model_dump(mode="json")
            grounding.update({"value": claim.value, "citation": raw})
        return summary

    async def review(
        service: WorkflowService, submission: ReviewSubmission, actor: TrustedPrincipal
    ) -> RunSummary:
        summary = await original_review(service, submission, actor)
        traces[summary.run_id]["outcome"] = summary.stage
        return summary

    with (
        patch.object(WorkflowService, "start", start),
        patch.object(WorkflowService, "submit_review", review),
    ):
        result = pytest.main(
            [
                "tests/unit/test_workflows.py::test_banking_checkpoints",
                "tests/integration/test_agent_postgres.py::test_research_and_integrated",
                "--database",
                "--require-database",
                "--no-cov",
                *pytest_args,
            ]
        )
    if result == pytest.ExitCode.OK and len(traces) == 4 and grounding:
        destination.write_text(
            json.dumps({"workflows": list(traces.values()), "grounding": grounding}, indent=2)
            + "\n",
            encoding="utf-8",
        )
        return 0
    return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    arguments, extra = parser.parse_known_args()
    raise SystemExit(record(arguments.destination, extra))
