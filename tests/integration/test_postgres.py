import asyncio
import socket
from collections.abc import Coroutine
from contextlib import asynccontextmanager
from typing import TypeVar

import pytest
from alembic import command
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import text

from bankintel.core.config import Settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory, get_session
from tests.integration.conftest import alembic_config

pytestmark = pytest.mark.database
Result = TypeVar("Result")


def run_async(coroutine: Coroutine[None, None, Result]) -> Result:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        return runner.run(coroutine)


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
    config = alembic_config(database_settings, monkeypatch)

    async def inspect(expected_revision: str | None) -> None:
        engine = create_database_engine(database_settings)
        try:
            async with engine.connect() as connection:
                revision = await connection.scalar(text("SELECT version_num FROM alembic_version"))
                assert revision == expected_revision
                document_table = await connection.scalar(
                    text("SELECT to_regclass('public.document_versions')::text")
                )
                assert document_table == (
                    "document_versions"
                    if expected_revision
                    in {
                        "0002_document_persistence",
                        "0003_durable_ingestion",
                        "0004_versioned_embeddings",
                        "0005_lexical_retrieval",
                        "0006_reviewed_pdf_ranges",
                    }
                    else None
                )
                queue_table = await connection.scalar(
                    text("SELECT to_regclass('public.ingestion_jobs')::text")
                )
                assert queue_table == (
                    "ingestion_jobs"
                    if expected_revision
                    in {
                        "0003_durable_ingestion",
                        "0004_versioned_embeddings",
                        "0005_lexical_retrieval",
                        "0006_reviewed_pdf_ranges",
                    }
                    else None
                )
                embeddings_table = await connection.scalar(
                    text("SELECT to_regclass('public.evidence_embeddings')::text")
                )
                assert embeddings_table == (
                    "evidence_embeddings"
                    if expected_revision
                    in {
                        "0004_versioned_embeddings",
                        "0005_lexical_retrieval",
                        "0006_reviewed_pdf_ranges",
                    }
                    else None
                )
                lexical_index = await connection.scalar(
                    text("SELECT to_regclass('public.ix_lexical_entries_vector')::text")
                )
                assert lexical_index == (
                    "ix_lexical_entries_vector"
                    if expected_revision in {"0005_lexical_retrieval", "0006_reviewed_pdf_ranges"}
                    else None
                )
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

    command.upgrade(config, "0001_enable_vector")
    run_async(inspect("0001_enable_vector"))
    command.upgrade(config, "0002_document_persistence")
    run_async(inspect("0002_document_persistence"))
    command.upgrade(config, "head")
    run_async(inspect("0006_reviewed_pdf_ranges"))
    command.downgrade(config, "0005_lexical_retrieval")
    run_async(inspect("0005_lexical_retrieval"))
    command.downgrade(config, "0004_versioned_embeddings")
    run_async(inspect("0004_versioned_embeddings"))
    command.downgrade(config, "0003_durable_ingestion")
    run_async(inspect("0003_durable_ingestion"))
    command.downgrade(config, "0002_document_persistence")
    run_async(inspect("0002_document_persistence"))
    command.downgrade(config, "0001_enable_vector")
    run_async(inspect("0001_enable_vector"))
    command.downgrade(config, "base")
    run_async(inspect(None))
    command.upgrade(config, "head")
    run_async(inspect("0006_reviewed_pdf_ranges"))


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
