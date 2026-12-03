"""Compose the scoped Task 602 workspace from server-selected services."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.api.live_auth import SessionAuthority
from bankintel.api.live_runs import LiveRun, LiveRuns
from bankintel.api.live_views import customer_view, date_label, report_summary, scenario_view
from bankintel.banking.compliance import ComparisonRequest, TrustedComplianceScope, obligation_key
from bankintel.banking.evidence import AnalysisEvidenceUnavailable, SyntheticSource
from bankintel.banking.financial_risk import TrustedRiskScope
from bankintel.banking.parties import CustomerType
from bankintel.banking.ratio_contracts import TrustedFinancialScope
from bankintel.banking.requirements import RegulatoryObligation
from bankintel.core.config import Settings
from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.mcp_tools.contracts import DocumentPage, OperatorProfile, PageInput
from bankintel.mcp_tools.services import BankingTools
from bankintel.orchestration.agents import ToolClient
from bankintel.orchestration.contracts import TraceEvent
from bankintel.orchestration.mcp import local_mcp
from bankintel.orchestration.service import TrustedPrincipal, WorkflowError, WorkflowService
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.service import RetrievalService


class LiveWorkspace:
    def __init__(
        self, config: Settings, sessions: async_sessionmaker[AsyncSession], frozen_profile: Path
    ) -> None:
        profile_path, artifacts = config.live_profile, config.live_artifacts
        assert profile_path is not None and artifacts is not None
        with profile_path.open("rb") as source:
            payload = source.read(2_097_153)
        if len(payload) > 2_097_152:
            raise ValueError("operator_file_limit")
        self.profile = OperatorProfile.model_validate_json(payload)
        for selected in self.profile.financial:
            for snapshot in (selected.current, selected.opening):
                if snapshot is None:
                    continue
                statement = snapshot.statement
                if not all(
                    isinstance(item, SyntheticSource)
                    for item in (
                        statement.source,
                        snapshot.period.source,
                        *(line.value.evidence for line in statement.lines),
                    )
                ):
                    raise ValueError("operator_profile_non_synthetic")
        frozen_profile.write_text(self.profile.model_dump_json(), encoding="utf-8")
        self.auth = SessionAuthority(config)
        self.model_configured = config.live_models is not None
        self.history = ExtractionHistory(sessions)
        self.catalog = DocumentCatalog(sessions, LocalArtifactStore(artifacts.resolve()))
        self.resolver = ScopeResolver(self.catalog, self.history)
        self.tools = BankingTools(
            self.profile,
            self.catalog,
            self.resolver,
            RetrievalService(sessions, self.resolver),
            None,
        )
        connection = {
            "BANKINTEL_ENVIRONMENT": config.environment,
            "BANKINTEL_DB_HOST": config.db_host,
            "BANKINTEL_DB_PORT": str(config.db_port),
            "BANKINTEL_DB_NAME": config.db_name,
            "BANKINTEL_DB_USER": config.db_user,
        }
        if config.db_password is not None:
            connection["BANKINTEL_DB_PASSWORD"] = config.db_password.get_secret_value()

        @asynccontextmanager
        async def connect() -> AsyncIterator[ToolClient]:
            async with local_mcp(
                frozen_profile,
                artifacts,
                generation_root=config.live_models,
                environment=connection,
            ) as client:
                yield client

        self.runs = LiveRuns(
            WorkflowService(connect, scope_ref="local-synthetic", reviewers=frozenset({"reviewer"}))
        )

    def banking(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        access = self.profile.retrieval.permitted_access
        financial = TrustedRiskScope(TrustedFinancialScope(access), self.profile.financial)
        compliance = TrustedComplianceScope(access, self.profile.obligations, self.profile.policies)
        customers: list[dict[str, Any]] = []
        scenarios: list[dict[str, Any]] = []
        for selected in financial.selections:
            try:
                customers.append(customer_view(selected, financial))
            except AnalysisEvidenceUnavailable:
                continue
        for obligation in compliance.obligations:
            if not isinstance(obligation, RegulatoryObligation):
                continue
            for selection in compliance.policies:
                policy = selection.requirement
                if policy.terms.subject != obligation.terms.subject:
                    continue
                request = ComparisonRequest(
                    obligation_id=obligation_key(obligation),
                    as_of=date(2026, 6, 1),
                    category=CustomerType.SMALL_BUSINESS,
                )
                exact = TrustedComplianceScope(access, (obligation,), (selection,))
                try:
                    scenarios.append(
                        scenario_view(
                            request,
                            exact,
                            obligation,
                            policy,
                            f"{obligation.version.logical.key}--{policy.version.logical.key}",
                            "scoped",
                        )
                    )
                except AnalysisEvidenceUnavailable:
                    continue
        return customers, scenarios

    async def documents(self) -> list[dict[str, Any]]:
        scope = self.profile.retrieval
        documents: list[dict[str, Any]] = []
        for target in scope.targets:
            version = await self.catalog.get_version(target.version_id)
            if version is None or version.manifest.access not in scope.permitted_access:
                continue
            manifest = version.manifest
            synthetic = manifest.provenance.kind == "synthetic"
            if not synthetic and manifest.access.value != "public":
                continue
            run = await self.history.get_run(target.run_id)
            if run is None or run.result.version != manifest.version:
                continue
            resolved = await self.resolver.resolve_one(scope, target) if synthetic else None
            documents.append(
                {
                    "id": f"{target.version_id}:{target.run_id}",
                    "title": manifest.title,
                    "kind": "Synthetic document" if synthetic else "Inventory metadata",
                    "origin": manifest.institution,
                    "classification": manifest.access.value.title(),
                    "version": target.version_id,
                    "status": run.result.status,
                    "eligibility": "eligible" if resolved is not None else "withheld",
                    "count": run.result.page_count,
                    "source": str(target.run_id),
                    "pages": [],
                    "lineage": manifest.version.document.document_id,
                    "effective": date_label(manifest.dates.effective_from),
                    "limitations": [flag.value for flag in run.result.quality_flags],
                }
            )
        return documents

    async def page(self, request: PageInput) -> DocumentPage:
        from uuid import uuid4

        try:
            result, _ = await self.tools.page(request, uuid4())
        except AnalysisEvidenceUnavailable:
            raise HTTPException(404, "evidence_unavailable") from None
        return result

    async def workflow(self, run: LiveRun, actor: TrustedPrincipal) -> dict[str, Any]:
        outcome = await self.runs.outcome(run, actor)
        summary = outcome.summary
        active = run.phase in {"queued", "running"}
        events: tuple[TraceEvent, ...] = ()
        if run.phase in {"running", "finished"}:
            try:
                events = await self.runs.service.get_trace(run.id, actor)
            except WorkflowError:
                if run.phase == "finished":
                    raise HTTPException(404, "workflow_unavailable") from None
        results = outcome.results
        receipt = summary.review
        return {
            "id": str(run.id),
            "kind": "research" if run.kind == "grounded" else run.kind,
            "objective": run.request.objective,
            "route": summary.routing.method if summary.routing else "pending",
            "agents": summary.routing.specialists if summary.routing else [],
            "stage": run.phase if active else summary.stage,
            "outcome": summary.stage,
            "elapsed": (events[-1].completed_at - run.created_at).total_seconds() * 1000
            if events
            else 0,
            "calls": summary.tool_calls,
            "at": run.created_at,
            "steps": [
                {
                    "step": e.step,
                    "agent": e.agent,
                    "action": e.action,
                    "tool": e.tool,
                    "status": e.status,
                    "code": e.code,
                    "duration": e.duration_ms,
                    "started": e.started_at,
                    "completed": e.completed_at,
                    "execution": e.execution_id,
                    "review": e.review_required,
                }
                for e in events
            ],
            "digest": summary.challenge.draft_digest
            if summary.challenge and not active
            else (receipt.draft_digest if receipt else None),
            "challenge": summary.challenge if actor.human and not active else None,
            "receipt": receipt,
            "issue": summary.issue,
            "limitations": summary.limitations,
            "answer": results.answer.result.model_dump(mode="json") if results.answer else None,
            "reports": [
                report_summary(value.result)
                for value in (
                    results.financial_report,
                    results.compliance_report,
                )
                if value is not None
            ],
            "customer": run.customer,
            "scenario": run.scenario,
        }

    async def snapshot(self, actor: TrustedPrincipal) -> dict[str, Any]:
        customers, scenarios = await asyncio.to_thread(self.banking)
        return {
            "schema": 1,
            "customers": customers,
            "scenarios": scenarios,
            "documents": await self.documents(),
            "workflows": [await self.workflow(run, actor) for run in self.runs.visible(actor)],
            "citation": None,
            "toolCount": 8,
        }
