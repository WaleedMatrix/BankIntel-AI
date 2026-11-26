from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from bankintel.core.config import Settings


def create_database_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url(),
        connect_args={"connect_timeout": settings.db_connect_timeout},
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout,
        pool_pre_ping=True,
        hide_parameters=True,
    )
