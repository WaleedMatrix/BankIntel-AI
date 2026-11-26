import asyncio
import os
import secrets
import socket
import subprocess
import time
from collections.abc import Coroutine, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TypeVar

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from bankintel.core.config import Settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory, get_session

pytestmark = pytest.mark.database
ROOT = Path(__file__).resolve().parents[2]
Result = TypeVar("Result")


def run_async(coroutine: Coroutine[None, None, Result]) -> Result:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        return runner.run(coroutine)


def docker(*arguments: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *arguments], capture_output=True, text=True, timeout=120, env=env, check=False
    )


@pytest.fixture(scope="module")
def disposable_postgres(
    request: pytest.FixtureRequest,
) -> Iterator[tuple[str, int, str, SecretStr]]:
    if request.config.getoption("--database-service"):
        password = SecretStr(os.environ["TEST_POSTGRES_PASSWORD"])
        with psycopg.connect(
            host="db",
            port=5432,
            dbname="bankintel_test",
            user="bankintel_ci",
            password=password.get_secret_value(),
            connect_timeout=3,
        ) as connection:
            marker = connection.execute("SELECT current_setting('bankintel.disposable', true)")
            assert marker.fetchone() == ("on",), (
                "Expected the disposable Compose PostgreSQL service"
            )
        yield "db", 5432, "bankintel_ci", password
        return

    try:
        daemon = docker("info", "--format", "{{.OSType}}")
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pytest.skip("Docker CLI or daemon unavailable")
    if daemon.returncode != 0 or daemon.stdout.strip() != "linux":
        pytest.skip("Docker Linux daemon unavailable")

    image = next(
        line.split(": ", 1)[1]
        for line in (ROOT / "docker-compose.yml").read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("image: ")
    )
    password = SecretStr(f"{secrets.token_urlsafe(24)}#@/%+")
    container = docker(
        "run",
        "--detach",
        "--rm",
        "--tmpfs",
        "/var/lib/postgresql/data",
        "--publish",
        "127.0.0.1::5432",
        "--env",
        "POSTGRES_DB=bankintel_test",
        "--env",
        "POSTGRES_USER=bankintel_test",
        "--env",
        "POSTGRES_PASSWORD",
        image,
        env={**os.environ, "POSTGRES_PASSWORD": password.get_secret_value()},
    )
    assert container.returncode == 0, "Could not launch disposable PostgreSQL"
    container_id = container.stdout.strip()
    try:
        binding = docker("port", container_id, "5432/tcp")
        assert binding.returncode == 0
        host, _, port = binding.stdout.strip().rpartition(":")
        assert host == "127.0.0.1"
        deadline = time.monotonic() + 30
        while True:
            try:
                with psycopg.connect(
                    host=host,
                    port=int(port),
                    dbname="bankintel_test",
                    user="bankintel_test",
                    password=password.get_secret_value(),
                    connect_timeout=2,
                ):
                    break
            except psycopg.OperationalError:
                if time.monotonic() >= deadline:
                    pytest.fail("Disposable PostgreSQL did not accept test connections")
                time.sleep(0.25)
        yield host, int(port), "bankintel_test", password
    finally:
        stopped = docker("stop", container_id)
        assert stopped.returncode == 0, "Could not stop disposable PostgreSQL"


@pytest.fixture
def database_settings(disposable_postgres: tuple[str, int, str, SecretStr]) -> Settings:
    host, port, user, password = disposable_postgres
    return Settings(
        environment="test",
        db_host=host,
        db_port=port,
        db_user=user,
        db_name="bankintel_test",
        db_password=password,
        _env_file=None,
    )


def test_postgresql_connectivity_and_select_one(database_settings: Settings) -> None:
    async def check() -> None:
        engine = create_database_engine(database_settings)
        try:
            async with engine.connect() as connection:
                assert await connection.scalar(text("SELECT 1")) == 1
        finally:
            await engine.dispose()

    run_async(check())


def test_async_session_commit_and_rollback(database_settings: Settings) -> None:
    async def check() -> None:
        engine = create_database_engine(database_settings)
        application = FastAPI()
        application.state.session_factory = create_session_factory(engine)
        request = Request({"type": "http", "app": application})
        request_session = asynccontextmanager(get_session)
        try:
            async with request_session(request) as session:
                async with session.begin():
                    await session.execute(text("CREATE TABLE session_probe (id integer)"))
                    await session.execute(text("INSERT INTO session_probe VALUES (1)"))
            assert not session.in_transaction()

            with pytest.raises(RuntimeError, match="abort test transaction"):
                async with request_session(request) as failed_session:
                    await failed_session.execute(text("INSERT INTO session_probe VALUES (2)"))
                    raise RuntimeError("abort test transaction")
            assert not failed_session.in_transaction()

            async with request_session(request) as verification_session:
                rows = await verification_session.scalars(text("SELECT id FROM session_probe"))
                assert rows.all() == [1]
                await verification_session.execute(text("DROP TABLE session_probe"))
                await verification_session.commit()
        finally:
            await engine.dispose()

    run_async(check())


def test_alembic_upgrade_downgrade_and_vector_similarity(
    database_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert database_settings.db_password is not None
    monkeypatch.setenv("BANKINTEL_DB_HOST", database_settings.db_host)
    monkeypatch.setenv("BANKINTEL_DB_PORT", str(database_settings.db_port))
    monkeypatch.setenv("BANKINTEL_DB_NAME", database_settings.db_name)
    monkeypatch.setenv("BANKINTEL_DB_USER", database_settings.db_user)
    monkeypatch.setenv("BANKINTEL_DB_PASSWORD", database_settings.db_password.get_secret_value())
    config = Config(ROOT / "alembic.ini")

    async def inspect(expected_revision: str | None) -> None:
        engine = create_database_engine(database_settings)
        try:
            async with engine.connect() as connection:
                revision = await connection.scalar(text("SELECT version_num FROM alembic_version"))
                assert revision == expected_revision
                extension = await connection.scalar(
                    text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
                )
                assert extension == "0.8.7"
                distance = await connection.scalar(
                    text("SELECT '[1,0,0]'::vector <=> '[0,1,0]'::vector")
                )
                assert distance == pytest.approx(1.0)
        finally:
            await engine.dispose()

    command.upgrade(config, "head")
    run_async(inspect("0001_enable_vector"))
    command.downgrade(config, "base")
    run_async(inspect(None))
    command.upgrade(config, "head")
    run_async(inspect("0001_enable_vector"))


def test_readiness_with_working_postgresql(database_settings: Settings) -> None:
    from bankintel.main import create_app

    loop_options = {"loop_factory": asyncio.SelectorEventLoop}
    with TestClient(create_app(database_settings), backend_options=loop_options) as client:
        response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "available"}


def test_readiness_with_unreachable_postgresql() -> None:
    from bankintel.main import create_app

    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        settings = Settings(environment="test", db_port=reserved.getsockname()[1], _env_file=None)
        loop_options = {"loop_factory": asyncio.SelectorEventLoop}
        with TestClient(create_app(settings), backend_options=loop_options) as client:
            response = client.get("/health/ready")
            assert response.status_code == 503
            assert response.json() == {"status": "not_ready", "database": "unavailable"}
            assert client.get("/health/live").status_code == 200
