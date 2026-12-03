"""Exercise the local API against disposable PostgreSQL and the real MCP launcher."""

import asyncio
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.core.config import Settings
from bankintel.main import create_app
from scripts.prepare_live_workspace import prepare
from tests.integration.test_document_persistence import anyio_backend, migrated_database, sessions

pytestmark = [pytest.mark.anyio, pytest.mark.database]
_FIXTURES = (anyio_backend, migrated_database, sessions)
PREFIX = "/api/v1/live"


async def finish(client: AsyncClient, run_id: str) -> dict[str, object]:
    async with asyncio.timeout(45):
        while True:
            response = await client.get(f"{PREFIX}/workflows/{run_id}")
            assert response.status_code == 200, response.text
            run: dict[str, object] = response.json()
            if run["stage"] not in ("queued", "running"):
                return run
            await asyncio.sleep(0.2)


async def test_local_workspace(
    sessions: async_sessionmaker[AsyncSession], migrated_database: Settings, tmp_path: Path
) -> None:
    artifacts = tmp_path / "artifacts"
    selected = await prepare(sessions, artifacts)
    profile = tmp_path / "profile.json"
    profile.write_text(selected.profile.model_dump_json(), encoding="utf-8")
    credentials = {"analyst": uuid4().hex, "reviewer": uuid4().hex}
    configured = migrated_database.model_copy(
        update={
            "live_profile": profile,
            "live_artifacts": artifacts,
            "live_analyst_secret": SecretStr(credentials["analyst"]),
            "live_reviewer_secret": SecretStr(credentials["reviewer"]),
        }
    )
    app = create_app(configured)
    origin = configured.live_origin
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url=origin, headers={"Origin": origin}) as analyst,
        AsyncClient(transport=transport, base_url=origin, headers={"Origin": origin}) as reviewer,
    ):
        assert (await analyst.get(f"{PREFIX}/workspace")).status_code == 401
        denied = await analyst.post(
            f"{PREFIX}/session",
            headers={"Origin": "http://example.test"},
            json={"username": "analyst", "passphrase": credentials["analyst"]},
        )
        assert denied.status_code == 403
        for name, client in (("analyst", analyst), ("reviewer", reviewer)):
            response = await client.post(
                f"{PREFIX}/session", json={"username": name, "passphrase": credentials[name]}
            )
            assert response.status_code == 200
            assert "HttpOnly" in response.headers["set-cookie"]
            assert response.headers["cache-control"] == "no-store"
            assert (await client.get(f"{PREFIX}/session")).json()["reviewer"] == (
                name == "reviewer"
            )
        data = (await analyst.get(f"{PREFIX}/workspace")).json()
        assert len(data["documents"]) == len(data["customers"]) == len(data["scenarios"]) == 1
        assert len(data["customers"][0]["ratios"]) == 8
        entry = data["documents"][0]
        physical = f"{PREFIX}/documents/{entry['version']}/{entry['source']}/pages/1"
        assert "2.50%" in (await analyst.get(physical)).text
        assert (
            await analyst.get(physical.replace(entry["source"], str(uuid4())))
        ).status_code == 404
        withheld = selected.withheld
        private = await analyst.get(
            f"{PREFIX}/documents/{withheld.version_id}/{withheld.run_id}/pages/1"
        )
        assert private.status_code == 404 and "sentinel" not in private.text
        assert isinstance(data["customers"][0]["ratios"][0]["display"], str)
        form = {
            "mode": "grounded",
            "objective": "What is the Cedar reserve floor?",
            "key": str(uuid4()),
        }
        assert (await analyst.post(f"{PREFIX}/workflows", json=form)).status_code == 503
        assert (
            await analyst.post(f"{PREFIX}/workflows", json={**form, "role": "reviewer"})
        ).status_code == 422
        form["mode"] = "integrated"
        started = await analyst.post(f"{PREFIX}/workflows", json=form)
        assert started.status_code == 202, started.text
        run_id = started.json()["id"]
        assert (await analyst.post(f"{PREFIX}/workflows", json=form)).json()["id"] == run_id
        conflict = await analyst.post(f"{PREFIX}/workflows", json={**form, "mode": "financial"})
        assert conflict.status_code == 409
        run = await finish(analyst, run_id)
        assert run["stage"] == "review_required" and run["challenge"] is None
        assert "model_unavailable" in str(run["limitations"])
        path = f"{PREFIX}/workflows/{run_id}"
        challenge = (await reviewer.get(path)).json()["challenge"]
        approval = {**challenge, "decision": "approve"}
        assert (await analyst.post(f"{path}/review", json=approval)).status_code == 403
        wrong = await reviewer.post(f"{path}/review", json={**approval, "draft_digest": "a" * 64})
        assert wrong.status_code == 409
        approved = await reviewer.post(f"{path}/review", json=approval)
        assert approved.status_code == 200, approved.text
        assert approved.json()["stage"] == "approved"
        assert (await reviewer.post(f"{path}/review", json=approval)).status_code == 409
        assert (await analyst.delete(f"{PREFIX}/session")).status_code == 204
        assert (await analyst.get(path)).status_code == 401
    restarted = create_app(configured.model_copy(update={"live_models": tmp_path / "missing"}))
    async with (
        restarted.router.lifespan_context(restarted),
        AsyncClient(
            transport=ASGITransport(app=restarted), base_url=origin, headers={"Origin": origin}
        ) as client,
    ):
        await client.post(
            f"{PREFIX}/session",
            json={"username": "reviewer", "passphrase": credentials["reviewer"]},
        )
        assert (await client.get(path)).status_code == 404
        failed = await client.post(f"{PREFIX}/workflows", json={**form, "mode": "grounded"})
        assert failed.status_code == 202, failed.text
        terminal = await finish(client, failed.json()["id"])
        assert terminal["stage"] == "failed"
        assert terminal["issue"] == "workflow_execution_failed"
