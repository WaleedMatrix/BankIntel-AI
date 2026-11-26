from pathlib import Path

import pytest
from pydantic import ValidationError

from bankintel.core.config import Settings, get_settings

APP_SETTINGS = {"app_name", "environment", "debug", "api_version", "log_level"}


def test_default_settings() -> None:
    assert Settings(_env_file=None).model_dump(include=APP_SETTINGS) == {
        "app_name": "BankIntel AI",
        "environment": "development",
        "debug": False,
        "api_version": "v1",
        "log_level": "INFO",
    }


def test_environment_variable_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BANKINTEL_APP_NAME", "BankIntel Test")
    monkeypatch.setenv("BANKINTEL_ENVIRONMENT", "staging")
    monkeypatch.setenv("BANKINTEL_DEBUG", "true")
    monkeypatch.setenv("BANKINTEL_API_VERSION", "v2")
    monkeypatch.setenv("BANKINTEL_LOG_LEVEL", "WARNING")

    assert Settings(_env_file=None).model_dump(include=APP_SETTINGS) == {
        "app_name": "BankIntel Test",
        "environment": "staging",
        "debug": True,
        "api_version": "v2",
        "log_level": "WARNING",
    }


def test_environment_takes_precedence_over_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    Path(".env").write_text(
        "BANKINTEL_ENVIRONMENT=test\nBANKINTEL_LOG_LEVEL=WARNING\n", encoding="utf-8"
    )
    monkeypatch.setenv("BANKINTEL_LOG_LEVEL", "ERROR")

    settings = Settings()

    assert settings.environment == "test"
    assert settings.log_level == "ERROR"


@pytest.mark.parametrize(
    ("variable", "value", "field"),
    [
        ("BANKINTEL_ENVIRONMENT", "preview", "environment"),
        ("BANKINTEL_LOG_LEVEL", "VERBOSE", "log_level"),
    ],
)
def test_invalid_setting_is_rejected(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str, field: str
) -> None:
    monkeypatch.setenv(variable, value)

    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)

    assert error.value.errors()[0]["loc"] == (field,)


def test_production_rejects_debug() -> None:
    with pytest.raises(ValidationError, match="Debug mode cannot be enabled in production"):
        Settings(environment="production", debug=True, _env_file=None)


def test_settings_accessor_caches_validated_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setenv("BANKINTEL_LOG_LEVEL", "ERROR")

    assert get_settings() is settings
    assert settings.log_level == "INFO"
