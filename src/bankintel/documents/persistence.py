"""Common failure boundary for the document catalog and extraction history."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from enum import StrEnum

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class PersistenceIssue(StrEnum):
    SOURCE_CONFLICT = "source_conflict"
    UNKNOWN_SOURCE = "unknown_source"
    SOURCE_MISMATCH = "source_mismatch"
    VERSION_CONFLICT = "version_conflict"
    INVALID_SUPERSESSION = "invalid_supersession"
    UNSUPPORTED_MEDIA = "unsupported_media"
    VERSION_NOT_FOUND = "version_not_found"
    RIGHTS_MISMATCH = "rights_mismatch"
    RIGHTS_CONFLICT = "rights_conflict"
    RUN_CONFLICT = "run_conflict"
    DATABASE_FAILURE = "document_database_failure"


class PersistenceError(Exception):
    def __init__(self, issue: PersistenceIssue) -> None:
        self.issue = issue
        super().__init__(issue.value)


@asynccontextmanager
async def transaction(sessions: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    try:
        async with sessions.begin() as session:
            yield session
    except (SQLAlchemyError, ValidationError):
        raise PersistenceError(PersistenceIssue.DATABASE_FAILURE) from None
