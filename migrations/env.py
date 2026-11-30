import asyncio

from alembic import context
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from bankintel.core.config import get_settings
from bankintel.database.base import Base
from bankintel.documents import (
    ingestion_schema,  # noqa: F401 -- register queue metadata
    persistence_schema,  # noqa: F401 -- register document metadata
)
from bankintel.embeddings import schema  # noqa: F401 -- register embedding metadata
from bankintel.retrieval import lexical_schema  # noqa: F401 -- register lexical metadata


def run_migrations_offline() -> None:
    context.configure(dialect_name="postgresql", target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    settings = get_settings()
    engine = create_async_engine(
        settings.database_url(),
        poolclass=NullPool,
        connect_args={"connect_timeout": settings.db_connect_timeout},
        hide_parameters=True,
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(run_migrations_online())
