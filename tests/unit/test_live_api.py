"""Exercise the actual live API against a synthetic, database-free workspace."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from mcp import Client
from pydantic import SecretStr

from bankintel.api import live_auth, live_workspace
from bankintel.api.live_auth import COOKIE, SESSION_SECONDS, Role
from bankintel.core.config import Settings
from bankintel.documents.manifest import AccessClassification as Access
from bankintel.documents.manifest import (
    IngestionManifest,
    PublicProvenance,
    RightsReview,
    RightsStatus,
)
from bankintel.main import create_app
from bankintel.mcp_tools.contracts import OperatorProfile
from bankintel.mcp_tools.server import create_server
from bankintel.orchestration.agents import ToolClient
from bankintel.retrieval.search_contracts import CandidateSelection
from scripts.chunking_fixtures import fixture, text_block
from tests.unit.test_mcp_tools import profile

pytestmark = pytest.mark.anyio
PREFIX = "/api/v1/live"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def operator(tmp_path: Path) -> Settings:
    original = tmp_path / "operator.json"
    original.write_text(profile().model_dump_json(), encoding="utf-8")
    return Settings(
        environment="test",
        live_profile=original,
        live_artifacts=tmp_path / "artifacts",
        live_analyst_secret=SecretStr(uuid4().hex),
        live_reviewer_secret=SecretStr(uuid4().hex),
    )


@pytest.fixture
async def application(
    operator: Settings, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[FastAPI]:
    app = create_app(operator)

    @asynccontextmanager
    async def connect(
        frozen: Path, artifacts: Path, **configuration: object
    ) -> AsyncIterator[ToolClient]:
        assert frozen != operator.live_profile
        assert artifacts == operator.live_artifacts
        assert configuration["generation_root"] is None
        assert configuration["environment"] == {
            "BANKINTEL_ENVIRONMENT": "test",
            "BANKINTEL_DB_HOST": operator.db_host,
            "BANKINTEL_DB_PORT": str(operator.db_port),
            "BANKINTEL_DB_NAME": operator.db_name,
            "BANKINTEL_DB_USER": operator.db_user,
        }
        live = app.state.live_workspace
        assert OperatorProfile.model_validate_json(frozen.read_bytes()) == live.profile
        traces: list[str] = []
        async with Client(create_server(live.tools, traces.append)) as tool:
            yield tool

    monkeypatch.setattr(live_workspace, "local_mcp", connect)
    async with app.router.lifespan_context(app):
        yield app


@asynccontextmanager
async def browser(app: FastAPI, operator: Settings) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url=operator.live_origin,
        headers={"Origin": operator.live_origin},
    ) as client:
        yield client


async def sign_in(client: AsyncClient, operator: Settings, role: Role) -> str:
    secret = operator.live_analyst_secret if role == "analyst" else operator.live_reviewer_secret
    assert secret is not None
    response = await client.post(
        f"{PREFIX}/session", json={"username": role, "passphrase": secret.get_secret_value()}
    )
    assert response.status_code == 200
    assert response.json() == {"username": role, "reviewer": role == "reviewer"}
    assert response.headers["cache-control"] == "no-store"
    header = response.headers["set-cookie"]
    assert all(value in header for value in ("HttpOnly", "SameSite=strict", f"Path={PREFIX}"))
    return response.cookies[COOKIE]


async def test_sessions_enforce_origin_role_expiration_and_logout(
    operator: Settings, application: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 100.0
    monkeypatch.setattr(live_auth, "monotonic", lambda: now)
    async with browser(application, operator) as client:
        for endpoint in ("session", "workspace"):
            response = await client.get(f"{PREFIX}/{endpoint}")
            assert response.status_code == 401
            assert response.json() == {"detail": "sign_in_required"}
        assert (
            await client.post(
                f"{PREFIX}/session",
                headers={"Origin": "http://other.test"},
                json={"username": "analyst", "passphrase": uuid4().hex},
            )
        ).status_code == 403
        wrong = await client.post(
            f"{PREFIX}/session", json={"username": "analyst", "passphrase": uuid4().hex}
        )
        assert wrong.status_code == 401
        token = await sign_in(client, operator, "analyst")
        client.cookies.set(COOKIE, uuid4().hex, path=PREFIX)
        assert (await client.get(f"{PREFIX}/session")).status_code == 401
        client.cookies.clear()
        client.cookies.set(COOKIE, token, path=PREFIX)
        assert (await client.get(f"{PREFIX}/session")).json()["reviewer"] is False
        assert (
            await client.delete(f"{PREFIX}/session", headers={"Origin": "null"})
        ).status_code == 403
        assert (await client.delete(f"{PREFIX}/session")).status_code == 204
        client.cookies.set(COOKIE, token, path=PREFIX)
        assert (await client.get(f"{PREFIX}/session")).status_code == 401
        await sign_in(client, operator, "reviewer")
        now += SESSION_SECONDS
        assert (await client.get(f"{PREFIX}/session")).status_code == 401
        await sign_in(client, operator, "reviewer")


async def test_authentication_rate_and_session_capacity(
    operator: Settings, application: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 100.0
    monkeypatch.setattr(live_auth, "monotonic", lambda: now)
    async with browser(application, operator) as client:
        for _ in range(12):
            response = await client.post(
                f"{PREFIX}/session", json={"username": "reviewer", "passphrase": uuid4().hex}
            )
            assert response.status_code == 401
        response = await client.post(
            f"{PREFIX}/session", json={"username": "reviewer", "passphrase": uuid4().hex}
        )
        assert response.status_code == 429
        assert response.json() == {"detail": "sign_in_limited"}
        now += 60
        for _ in range(32):
            await sign_in(client, operator, "analyst")
        assert operator.live_analyst_secret is not None
        response = await client.post(
            f"{PREFIX}/session",
            json={
                "username": "analyst",
                "passphrase": operator.live_analyst_secret.get_secret_value(),
            },
        )
        assert response.status_code == 503
        assert response.json() == {"detail": "session_capacity"}


async def test_inventory_and_workflow_routes(operator: Settings, application: FastAPI) -> None:
    async with browser(application, operator) as client:
        await sign_in(client, operator, "analyst")
        response = await client.get(f"{PREFIX}/workspace")
        assert response.status_code == 200
        workspace = response.json()
        assert workspace["modelConfigured"] is False
        assert workspace["schema"] == 1 and workspace["toolCount"] == 8
        assert workspace["documents"] == workspace["workflows"] == []
        (customer,) = workspace["customers"]
        assert len(customer["ratios"]) == 8
        assert len(customer["periods"]) == 2
        assert customer["report"]["review"] is True
        assert all(isinstance(ratio["display"], str) for ratio in customer["ratios"])
        (scenario,) = workspace["scenarios"]
        assert scenario["status"] == "aligned" and scenario["policy"]["evidence"]
        assert scenario["fields"] and scenario["report"]["evidence"]
        form = {"key": str(uuid4()), "mode": "financial", "objective": "Inspect synthetic ratios"}
        for body, code, detail in (
            ({**form, "role": "reviewer"}, 422, "invalid_request"),
            ({**form, "key": "bad"}, 422, "invalid_request"),
            ({**form, "mode": "grounded"}, 503, "model_unavailable"),
            ({**form, "customer": "unselected"}, 404, "financial_selection_unavailable"),
            (
                {**form, "mode": "compliance", "scenario": "unselected"},
                404,
                "policy_selection_unavailable",
            ),
        ):
            response = await client.post(f"{PREFIX}/workflows", json=body)
            assert response.status_code == code
            assert response.json() == {"detail": detail}
            assert response.headers["cache-control"] == "no-store"
        assert (await client.get(f"{PREFIX}/workflows/{uuid4()}")).status_code == 404
        assert (await client.get(f"{PREFIX}/workflows/invalid")).status_code == 422
        assert (
            await client.get(f"{PREFIX}/documents/{'a' * 64}/{uuid4()}/pages/0")
        ).status_code == 422
        denied = await client.get(f"{PREFIX}/documents/{'a' * 64}/{uuid4()}/pages/1")
        assert denied.status_code == 404
        assert denied.json() == {"detail": "evidence_unavailable"}


async def test_review_uses_exact_checkpoint_and_authenticated_role(
    operator: Settings, application: FastAPI
) -> None:
    async with (
        browser(application, operator) as analyst,
        browser(application, operator) as reviewer,
    ):
        await sign_in(analyst, operator, "analyst")
        await sign_in(reviewer, operator, "reviewer")
        form = {"key": str(uuid4()), "mode": "financial", "objective": "Check financial ratios"}
        started = await analyst.post(f"{PREFIX}/workflows", json=form)
        assert started.status_code == 202
        run_id = started.json()["id"]
        assert (await analyst.post(f"{PREFIX}/workflows", json=form)).json()["id"] == run_id
        conflict = await analyst.post(f"{PREFIX}/workflows", json={**form, "mode": "research"})
        assert conflict.status_code == 409
        assert conflict.json() == {"detail": "idempotency_conflict"}
        path = f"{PREFIX}/workflows/{run_id}"
        premature = {
            "run_id": str(uuid4()),
            "draft_digest": "a" * 64,
            "checkpoint_id": "wrong",
            "interrupt_id": "wrong",
            "decision": "approve",
        }
        assert (await reviewer.post(f"{path}/review", json=premature)).status_code == 409
        async with asyncio.timeout(25):
            while (pending := (await reviewer.get(path)).json())["stage"] in {"queued", "running"}:
                await asyncio.sleep(0.02)
        assert pending["stage"] == "review_required" and pending["calls"] == 3
        assert pending["steps"] and pending["reports"][0]["review"]
        assert (await analyst.get(path)).json()["challenge"] is None
        approval = {**pending["challenge"], "decision": "approve"}
        assert approval["draft_digest"] == pending["digest"]
        assert (await analyst.post(f"{path}/review", json=approval)).status_code == 403
        stale = await reviewer.post(f"{path}/review", json={**approval, "draft_digest": "a" * 64})
        assert stale.status_code == 409 and stale.json() == {"detail": "review_stale_or_invalid"}
        assert (
            await reviewer.post(f"{path}/review", json={**approval, "decision": "reject"})
        ).status_code == 422
        result = await reviewer.post(
            f"{path}/review",
            json={**approval, "decision": "reject", "reason": "Reconcile the synthetic statement."},
        )
        assert result.status_code == 200
        reviewed = result.json()
        assert reviewed["stage"] == "rejected"
        assert reviewed["receipt"]["reviewer"] == "reviewer"
        assert reviewed["receipt"]["draft_digest"] == pending["digest"]
        assert reviewed["challenge"] is None and reviewed["digest"] == pending["digest"]
        assert (await reviewer.post(f"{path}/review", json=approval)).status_code == 409


async def test_document_inventory_and_page_enforce_scope(
    operator: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    allowed = fixture(
        "live-allowed", (text_block("Synthetic reserve floor: 2.50%."),), access=Access.PUBLIC
    )
    internal = fixture(
        "live-internal", (text_block("Synthetic withheld sentinel."),), access=Access.INTERNAL
    )
    public = fixture(
        "live-inventory-only", (text_block("Inventory-only sentinel."),), access=Access.PUBLIC
    )
    stale = fixture("live-missing-run", (text_block("Stale sentence."),), access=Access.PUBLIC)
    public_record = replace(
        public.record,
        manifest=IngestionManifest.model_validate(
            {
                **public.record.manifest.model_dump(),
                "rights": RightsReview(status=RightsStatus.UNREVIEWED),
                "provenance": PublicProvenance(
                    kind="public",
                    source_url="https://example.test/inventory",
                    retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
                ),
            }
        ),
    )
    targets = tuple(
        CandidateSelection(version_id=item.selection.version_id, run_id=item.selection.run_id)
        for item in (allowed, internal, public, stale)
    )
    selected = profile()
    selected = selected.model_copy(
        update={
            "retrieval": selected.retrieval.model_copy(
                update={"targets": targets, "permitted_access": frozenset({Access.PUBLIC})}
            )
        }
    )
    assert operator.live_profile is not None
    operator.live_profile.write_text(selected.model_dump_json(), encoding="utf-8")
    app = create_app(operator)
    async with app.router.lifespan_context(app):
        live = app.state.live_workspace
        versions = {
            target.version_id: record
            for target, record in zip(
                targets, (allowed.record, internal.record, public_record, stale.record), strict=True
            )
        }
        valid_runs = {
            allowed.selection.run_id: allowed.attempt,
            public.selection.run_id: public.attempt,
        }
        monkeypatch.setattr(live.catalog, "get_version", AsyncMock(side_effect=versions.get))
        monkeypatch.setattr(live.history, "get_run", AsyncMock(side_effect=valid_runs.get))
        monkeypatch.setattr(live.catalog, "successors", AsyncMock(return_value=()))
        verified_read = AsyncMock()
        monkeypatch.setattr(live.catalog, "read_verified_artifact", verified_read)
        async with browser(app, operator) as client:
            await sign_in(client, operator, "analyst")
            response = await client.get(f"{PREFIX}/workspace")
            assert response.status_code == 200
            entries = response.json()["documents"]
            assert [(entry["kind"], entry["eligibility"]) for entry in entries] == [
                ("Synthetic document", "eligible"),
                ("Inventory metadata", "withheld"),
            ]
            assert [entry["version"] for entry in entries] == [
                allowed.selection.version_id,
                public.selection.version_id,
            ]
            assert all(entry["pages"] == [] for entry in entries)
            assert "sentinel" not in response.text
            for item, page, expected in (
                (allowed, 1, 200),
                (allowed, 2, 404),
                (internal, 1, 404),
                (public, 1, 404),
            ):
                response = await client.get(
                    f"{PREFIX}/documents/{item.selection.version_id}/{item.selection.run_id}/pages/{page}"
                )
                assert response.status_code == expected
                if expected == 200:
                    body = response.json()
                    assert body["page_number"] == 1
                    assert body["blocks"][0]["block"]["text"] == "Synthetic reserve floor: 2.50%."
                else:
                    assert response.json() == {"detail": "evidence_unavailable"}
            verified_read.assert_awaited_once_with(allowed.record)


async def test_lifespan_freezes_the_profile_and_stops_the_background_worker(
    operator: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    freeze = live_workspace.LiveWorkspace.__init__
    seen: list[Path] = []

    def capture(
        self: live_workspace.LiveWorkspace, config: Settings, sessions: object, frozen: Path
    ) -> None:
        seen.append(frozen)
        freeze(self, config, sessions, frozen)

    monkeypatch.setattr(live_workspace.LiveWorkspace, "__init__", capture)
    app = create_app(operator)
    async with app.router.lifespan_context(app):
        live = app.state.live_workspace
        (frozen,) = seen
        assert frozen != operator.live_profile and frozen.is_file()
        assert operator.live_profile is not None
        operator.live_profile.write_text("{}", encoding="utf-8")
        assert OperatorProfile.model_validate_json(frozen.read_bytes()) == live.profile
        worker = live.runs._worker
        assert not worker.done()
    assert worker.cancelled()
    assert not frozen.parent.exists()


async def test_lifespan_rejects_oversized_operator_input(operator: Settings) -> None:
    assert operator.live_profile is not None
    operator.live_profile.write_bytes(b" " * 2_097_153)
    app = create_app(operator)
    with pytest.raises(ValueError, match="operator_file_limit"):
        async with app.router.lifespan_context(app):
            pytest.fail("An oversized operator profile must not start live services")
    assert not hasattr(app.state, "live_workspace")
