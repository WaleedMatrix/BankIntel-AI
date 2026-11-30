"""SQLAlchemy bindings for model-space separated, immutable embedding generations."""

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from bankintel.database.base import Base

models = Table(
    "embedding_models",
    Base.metadata,
    Column("model_id", String(64), primary_key=True),
    Column("dimensions", Integer, nullable=False),
    Column("spec", JSONB, nullable=False),
    UniqueConstraint("model_id", "dimensions", name="uq_embedding_model_dimensions"),
)

generations = Table(
    "embedding_generations",
    Base.metadata,
    Column("generation_id", String(64), primary_key=True),
    Column("model_id", String(64), ForeignKey("embedding_models.model_id"), nullable=False),
    Column("version_id", String(64), ForeignKey("document_versions.version_id"), nullable=False),
    Column("run_id", Uuid, ForeignKey("extraction_runs.run_id"), nullable=False),
    Column("chunk_set_id", String(64), nullable=False),
    Column("evidence_sha256", String(64), nullable=False),
    Column("configuration_sha256", String(64), nullable=False),
    Column("chunk_configuration", JSONB, nullable=False),
    Column("inference_configuration", JSONB, nullable=False),
    Column("access", String(16), nullable=False),
    Column("as_of", Date),
    Column("review_confirmed", Boolean, nullable=False),
    Column("expected_segments", Integer, nullable=False),
    Column("sealed", Boolean, nullable=False, server_default=text("false")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    UniqueConstraint("generation_id", "model_id", name="uq_embedding_generation_model"),
)

segments = Table(
    "evidence_embeddings",
    Base.metadata,
    Column("generation_id", String(64), primary_key=True),
    Column("ordinal", Integer, primary_key=True),
    Column("model_id", String(64), nullable=False),
    Column("segment_id", String(64), nullable=False),
    Column("parent_chunk_id", String(64), nullable=False),
    Column("dimensions", Integer, nullable=False),
    Column("input_sha256", String(64), nullable=False),
    Column("descriptor", JSONB, nullable=False),
    Column("embedding", Vector(), nullable=False),
    ForeignKeyConstraint(
        ["generation_id", "model_id"],
        ["embedding_generations.generation_id", "embedding_generations.model_id"],
        name="fk_embedding_generation_space",
    ),
    ForeignKeyConstraint(
        ["model_id", "dimensions"],
        ["embedding_models.model_id", "embedding_models.dimensions"],
        name="fk_embedding_model_dimensions",
    ),
    UniqueConstraint("generation_id", "segment_id", name="uq_embedding_segment"),
)

Index("ix_embedding_generations_space", generations.c.model_id, generations.c.access)
