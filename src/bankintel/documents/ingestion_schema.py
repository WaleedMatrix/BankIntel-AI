"""Relational queue and durable attempt history."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from bankintel.database.base import Base

jobs = Table(
    "ingestion_jobs",
    Base.metadata,
    Column("job_id", Uuid, primary_key=True),
    Column("version_id", String(64), ForeignKey("document_versions.version_id"), nullable=False),
    Column("request_key", String(128), nullable=False, unique=True),
    Column("configuration", JSONB, nullable=False),
    Column("configuration_sha256", String(64), nullable=False),
    Column("correlation_id", Uuid, nullable=False),
    Column("status", String(16), nullable=False),
    Column("scheduled_for", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("available_at", DateTime(timezone=True), nullable=False),
    Column("attempt_count", Integer, nullable=False),
    Column("max_attempts", Integer, nullable=False),
    Column("worker_id", Uuid),
    Column("lease_token", Uuid),
    Column("leased_until", DateTime(timezone=True)),
    Column("started_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    Column("result_run_id", Uuid, ForeignKey("extraction_runs.run_id"), unique=True),
    Column("failure", String(32)),
    CheckConstraint(
        "request_key ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'",
        name="ck_ingestion_request_key",
    ),
    CheckConstraint(
        "jsonb_typeof(configuration) = 'object' AND configuration_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_ingestion_configuration",
    ),
    CheckConstraint(
        "status IN ('queued', 'running', 'retry_wait', 'completed', 'failed')",
        name="ck_ingestion_status",
    ),
    CheckConstraint(
        "attempt_count BETWEEN 0 AND max_attempts AND max_attempts BETWEEN 1 AND 10 "
        "AND (status = 'queued') = (attempt_count = 0) AND (status <> 'retry_wait' OR "
        "attempt_count < max_attempts)",
        name="ck_ingestion_attempt_count",
    ),
    CheckConstraint(
        "(status = 'running' AND worker_id IS NOT NULL AND lease_token IS NOT NULL AND "
        "leased_until IS NOT NULL) OR (status <> 'running' AND worker_id IS NULL AND "
        "lease_token IS NULL AND leased_until IS NULL)",
        name="ck_ingestion_lease",
    ),
    CheckConstraint(
        "available_at >= created_at AND (started_at IS NULL OR started_at >= "
        "created_at) AND (attempt_count = 0) = (started_at IS NULL) AND (finished_at "
        "IS NULL OR finished_at >= started_at) AND (status IN ('completed', 'failed')) "
        "= (finished_at IS NOT NULL)",
        name="ck_ingestion_dates",
    ),
    CheckConstraint(
        "(status <> 'completed' OR result_run_id IS NOT NULL) AND (result_run_id IS "
        "NULL OR status IN ('completed', 'failed')) AND (status IN ('retry_wait', "
        "'failed')) = (failure IS NOT NULL)",
        name="ck_ingestion_result",
    ),
    CheckConstraint(
        "failure IS NULL OR failure IN ('lease_expired', 'artifact_unavailable', "
        "'artifact_integrity', 'unsupported_media', 'invalid_document', "
        "'resource_limit', 'ocr_unavailable', 'ocr_timeout', 'ocr_busy', "
        "'extraction_failed')",
        name="ck_ingestion_failure",
    ),
)

attempts = Table(
    "ingestion_attempts",
    Base.metadata,
    Column("job_id", Uuid, ForeignKey("ingestion_jobs.job_id"), primary_key=True),
    Column("number", Integer, primary_key=True),
    Column("worker_id", Uuid, nullable=False),
    Column("token", Uuid, nullable=False, unique=True),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    Column("disposition", String(16)),
    Column("failure", String(32)),
    Column("result_run_id", Uuid, ForeignKey("extraction_runs.run_id"), unique=True),
    Column("extraction_status", String(16)),
    CheckConstraint("number BETWEEN 1 AND 10", name="ck_ingestion_attempt_number"),
    CheckConstraint(
        "(finished_at IS NULL) = (disposition IS NULL) AND (finished_at IS NULL OR "
        "finished_at >= started_at) AND (disposition IS NULL OR disposition IN "
        "('retry_wait', 'failed', 'completed'))",
        name="ck_ingestion_attempt_finish",
    ),
    CheckConstraint(
        "(result_run_id IS NULL) = (extraction_status IS NULL) AND (result_run_id IS "
        "NULL OR (result_run_id = token AND finished_at IS NOT NULL AND "
        "extraction_status IN ('complete', 'partial', 'failed'))) AND (disposition IS "
        "DISTINCT FROM 'completed' OR extraction_status IN ('complete', 'partial') AND "
        "extraction_status IS NOT NULL) AND (failure IS NOT NULL) = "
        "coalesce(disposition IN ('retry_wait', 'failed'), false)",
        name="ck_ingestion_attempt_result",
    ),
    CheckConstraint(
        "failure IS NULL OR failure IN ('lease_expired', 'artifact_unavailable', "
        "'artifact_integrity', 'unsupported_media', 'invalid_document', "
        "'resource_limit', 'ocr_unavailable', 'ocr_timeout', 'ocr_busy', "
        "'extraction_failed')",
        name="ck_ingestion_attempt_failure",
    ),
)

Index(
    "ix_ingestion_runnable",
    jobs.c.available_at,
    jobs.c.created_at,
    jobs.c.job_id,
    postgresql_where=text("status IN ('queued', 'retry_wait')"),
)
Index(
    "ix_ingestion_expiring",
    jobs.c.leased_until,
    jobs.c.job_id,
    postgresql_where=text("status = 'running'"),
)
Index("ix_ingestion_version", jobs.c.version_id)
Index(
    "uq_ingestion_active_attempt",
    attempts.c.job_id,
    unique=True,
    postgresql_where=text("finished_at IS NULL"),
)
