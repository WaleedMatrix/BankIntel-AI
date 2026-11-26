from typing import Literal

import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import make_url
from sqlalchemy.pool import AsyncAdaptedQueuePool

from bankintel.core.config import Settings
from bankintel.database.engine import create_database_engine


@pytest.mark.parametrize(
    ("variable", "value", "field"),
    [
        ("BANKINTEL_DB_PORT", "65536", "db_port"),
        ("BANKINTEL_DB_CONNECT_TIMEOUT", "0", "db_connect_timeout"),
        ("BANKINTEL_DB_POOL_SIZE", "0", "db_pool_size"),
        ("BANKINTEL_DB_MAX_OVERFLOW", "-1", "db_max_overflow"),
        ("BANKINTEL_DB_POOL_TIMEOUT", "inf", "db_pool_timeout"),
    ],
)
def test_database_setting_bounds(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str, field: str
) -> None:
    monkeypatch.setenv(variable, value)
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)
    assert error.value.errors()[0]["loc"] == (field,)


def test_database_url_preserves_special_characters_and_masks_password() -> None:
    password = "test /#@:word%?+"
    settings = Settings(db_password=SecretStr(password), _env_file=None)

    url = settings.database_url()
    assert url.drivername == "postgresql+psycopg"
    assert (url.host, url.port, url.database) == ("127.0.0.1", 5433, "bankintel")
    assert make_url(url.render_as_string(hide_password=False)).password == password
    for display in (repr(settings), settings.model_dump_json(), repr(url), str(url)):
        assert password not in display


@pytest.mark.parametrize(
    ("user", "password", "message"),
    [
        ("bankintel", "synthetic-test-only-password", "dedicated database username"),
        ("postgres", "synthetic-test-only-password", "dedicated database username"),
        ("bankintel_service", None, "database password"),
        ("bankintel_service", "local-only", "database password"),
    ],
)
def test_production_rejects_development_credentials(
    user: str, password: str | None, message: str
) -> None:
    with pytest.raises(ValidationError, match=message) as error:
        Settings(
            environment="production",
            db_user=user,
            db_password=SecretStr(password) if password is not None else None,
            _env_file=None,
        )
    if password is not None:
        assert password not in str(error.value)


@pytest.mark.parametrize("anyio_backend", ["asyncio"])
@pytest.mark.anyio
async def test_engine_configures_pool_without_connecting(
    anyio_backend: Literal["asyncio"],
) -> None:
    engine = create_database_engine(
        Settings(db_pool_size=2, db_max_overflow=1, db_pool_timeout=0.5, _env_file=None)
    )
    try:
        pool = engine.pool
        assert isinstance(pool, AsyncAdaptedQueuePool)
        assert pool.size() == 2
        assert pool.timeout() == 0.5
        assert pool._max_overflow == 1
        assert pool._pre_ping
        assert pool.checkedin() == 0
        assert engine.sync_engine.hide_parameters
    finally:
        await engine.dispose()
