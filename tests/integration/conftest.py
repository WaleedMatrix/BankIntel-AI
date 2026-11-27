import os
import secrets
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from alembic.config import Config
from psycopg import sql
from pydantic import SecretStr

from bankintel.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]


def docker(*arguments: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *arguments], capture_output=True, text=True, timeout=120, env=env, check=False
    )


@pytest.fixture(scope="module")
def disposable_postgres(
    request: pytest.FixtureRequest,
) -> Iterator[tuple[str, int, str, str, SecretStr]]:
    if request.config.getoption("--database-service"):
        password = SecretStr(os.environ["TEST_POSTGRES_PASSWORD"])
        with psycopg.connect(
            host="db",
            port=5432,
            dbname="bankintel_test",
            user="bankintel_ci",
            password=password.get_secret_value(),
            connect_timeout=3,
            autocommit=True,
        ) as connection:
            marker = connection.execute("SELECT current_setting('bankintel.disposable', true)")
            assert marker.fetchone() == ("on",), (
                "Expected the disposable Compose PostgreSQL service"
            )
            name = f"bankintel_test_{secrets.token_hex(8)}"
            database = sql.Identifier(name)
            connection.execute(sql.SQL("CREATE DATABASE {}").format(database))
            try:
                yield "db", 5432, "bankintel_ci", name, password
            finally:
                connection.execute(sql.SQL("DROP DATABASE {}").format(database))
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
        yield host, int(port), "bankintel_test", "bankintel_test", password
    finally:
        stopped = docker("stop", container_id)
        assert stopped.returncode == 0, "Could not stop disposable PostgreSQL"


@pytest.fixture(scope="module")
def database_settings(disposable_postgres: tuple[str, int, str, str, SecretStr]) -> Settings:
    host, port, user, name, password = disposable_postgres
    return Settings(
        environment="test",
        db_host=host,
        db_port=port,
        db_user=user,
        db_name=name,
        db_password=password,
        _env_file=None,
    )


def alembic_config(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Config:
    assert settings.db_password is not None
    monkeypatch.setenv("BANKINTEL_DB_HOST", settings.db_host)
    monkeypatch.setenv("BANKINTEL_DB_PORT", str(settings.db_port))
    monkeypatch.setenv("BANKINTEL_DB_NAME", settings.db_name)
    monkeypatch.setenv("BANKINTEL_DB_USER", settings.db_user)
    monkeypatch.setenv("BANKINTEL_DB_PASSWORD", settings.db_password.get_secret_value())
    return Config(ROOT / "alembic.ini")
