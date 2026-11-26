from importlib.metadata import version
from typing import Literal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from bankintel.api.schemas.health import LivenessResponse
from bankintel.core.config import Settings


def test_application_factory_uses_injected_settings() -> None:
    from bankintel.main import app, create_app

    application = create_app(
        Settings(app_name="BankIntel Test", environment="test", debug=True, _env_file=None)
    )

    assert isinstance(app, FastAPI)
    assert application is not app
    assert application.title == "BankIntel Test"
    assert application.debug is True
    assert application.version == version("bankintel-ai")


def test_liveness_returns_service_metadata() -> None:
    from bankintel.main import create_app

    with TestClient(create_app(Settings(environment="test", _env_file=None))) as client:
        response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "BankIntel AI",
        "version": version("bankintel-ai"),
    }
    assert LivenessResponse.model_validate_json(response.content).status == "ok"


@pytest.mark.parametrize("environment", ["development", "test"])
def test_openapi_is_available(
    environment: Literal["development", "test"],
) -> None:
    from bankintel.main import create_app

    with TestClient(create_app(Settings(environment=environment, _env_file=None))) as client:
        assert client.get("/docs").status_code == 200
        assert client.get("/redoc").status_code == 200
        response = client.get("/openapi.json")

    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["version"] == version("bankintel-ai")
    response_schema = schema["paths"]["/health/live"]["get"]["responses"]["200"]
    assert response_schema["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/LivenessResponse"
    }


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_openapi_is_disabled(
    environment: Literal["staging", "production"],
) -> None:
    from bankintel.main import create_app

    settings = Settings(
        environment=environment,
        db_user="bankintel_service",
        db_password=SecretStr("synthetic-test-only-password"),
        _env_file=None,
    )
    with TestClient(create_app(settings)) as client:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == 404
        assert client.get("/health/live").status_code == 200
