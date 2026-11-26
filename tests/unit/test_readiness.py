import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from bankintel.api.schemas.health import NotReadyResponse, ReadyResponse
from bankintel.core.config import Settings


def test_readiness_schemas_validate_database_status() -> None:
    assert ReadyResponse().model_dump() == {"status": "ready", "database": "available"}
    assert NotReadyResponse().model_dump() == {"status": "not_ready", "database": "unavailable"}
    with pytest.raises(ValidationError):
        ReadyResponse.model_validate({"status": "ready", "database": "unavailable"})


def test_liveness_does_not_use_database_and_readiness_sanitizes_failure() -> None:
    from bankintel.main import create_app

    @asynccontextmanager
    async def connection_failure() -> AsyncIterator[None]:
        raise SQLAlchemyError("sensitive driver detail")
        yield

    app = create_app(Settings(environment="test", _env_file=None))
    with TestClient(app) as client:
        connect = MagicMock(side_effect=connection_failure)
        app.state.database_engine = MagicMock(connect=connect)
        assert client.get("/health/live").status_code == 200
        connect.assert_not_called()
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json() == {"status": "not_ready", "database": "unavailable"}
        assert "sensitive driver detail" not in response.text


def test_readiness_cancels_a_stalled_query_and_exits_connection_context() -> None:
    from bankintel.main import create_app

    async def stalled_query(statement: object) -> None:
        await asyncio.Event().wait()

    disconnected = False

    @asynccontextmanager
    async def connect() -> AsyncIterator[MagicMock]:
        nonlocal disconnected
        try:
            yield MagicMock(execute=AsyncMock(side_effect=stalled_query))
        finally:
            disconnected = True

    app = create_app(Settings(environment="test", _env_file=None))
    with TestClient(app) as client:
        app.state.database_engine = MagicMock(connect=connect)
        app.state.database_probe_timeout = 0.05
        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "unavailable"}
    assert disconnected
