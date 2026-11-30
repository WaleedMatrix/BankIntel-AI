"""SQLAlchemy bindings for immutable PostgreSQL text search generations."""

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR

from bankintel.database.base import Base

lexical_generations = Table(
    "lexical_generations",
    Base.metadata,
    Column("generation_id", String(64), primary_key=True),
    Column("version_id", String(64), ForeignKey("document_versions.version_id"), nullable=False),
    Column("run_id", Uuid, ForeignKey("extraction_runs.run_id"), nullable=False),
    Column("chunk_set_id", String(64), nullable=False),
    Column("evidence_sha256", String(64), nullable=False),
    Column("chunk_configuration", JSONB, nullable=False),
    Column("profile", JSONB, nullable=False),
    Column("profile_sha256", String(64), nullable=False),
    Column("access", String(16), nullable=False),
    Column("as_of", Date),
    Column("review_confirmed", Boolean, nullable=False),
    Column("expected_parents", Integer, nullable=False),
    Column("sealed", Boolean, nullable=False, server_default=text("false")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)

lexical_entries = Table(
    "lexical_entries",
    Base.metadata,
    Column(
        "generation_id",
        String(64),
        ForeignKey("lexical_generations.generation_id"),
        primary_key=True,
    ),
    Column("parent_chunk_id", String(64), primary_key=True),
    Column("ordinal", Integer, nullable=False),
    Column("fields_sha256", String(64), nullable=False),
    Column("search_vector", TSVECTOR, nullable=False),
    UniqueConstraint("generation_id", "ordinal", name="uq_lexical_entry_ordinal"),
)
Index("ix_lexical_entries_vector", lexical_entries.c.search_vector, postgresql_using="gin")
