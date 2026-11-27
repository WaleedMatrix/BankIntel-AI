"""Add durable ingestion jobs and attempt history."""

from alembic import op
from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Integer, String, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003_durable_ingestion"
down_revision = "0002_document_persistence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ingestion_jobs",
        Column("job_id", Uuid, primary_key=True),
        Column(
            "version_id", String(64), ForeignKey("document_versions.version_id"), nullable=False
        ),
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
    op.create_table(
        "ingestion_attempts",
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
    op.create_index(
        "ix_ingestion_runnable",
        "ingestion_jobs",
        ["available_at", "created_at", "job_id"],
        postgresql_where=text("status IN ('queued', 'retry_wait')"),
    )
    op.create_index(
        "ix_ingestion_expiring",
        "ingestion_jobs",
        ["leased_until", "job_id"],
        postgresql_where=text("status = 'running'"),
    )
    op.create_index("ix_ingestion_version", "ingestion_jobs", ["version_id"])
    op.create_index(
        "uq_ingestion_active_attempt",
        "ingestion_attempts",
        ["job_id"],
        unique=True,
        postgresql_where=text("finished_at IS NULL"),
    )
    op.execute("""
        CREATE FUNCTION guard_ingestion_job() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.status <> 'queued' THEN
                    RAISE EXCEPTION 'Initial ingestion status must be queued';
                END IF;
                RETURN NEW;
            END IF;
            IF ROW(NEW.job_id, NEW.version_id, NEW.request_key, NEW.configuration,
                   NEW.configuration_sha256, NEW.correlation_id, NEW.created_at,
                   NEW.scheduled_for, NEW.max_attempts)
               IS DISTINCT FROM
               ROW(OLD.job_id, OLD.version_id, OLD.request_key, OLD.configuration,
                   OLD.configuration_sha256, OLD.correlation_id, OLD.created_at,
                   OLD.scheduled_for, OLD.max_attempts) THEN
                RAISE EXCEPTION 'Immutable ingestion request';
            END IF;
            IF OLD.status IN ('queued', 'retry_wait') AND NEW.status = 'running'
               AND NEW.attempt_count = OLD.attempt_count + 1 THEN
                RETURN NEW;
            END IF;
            IF OLD.status = 'running' AND NEW.attempt_count = OLD.attempt_count THEN
                IF NEW.status = 'running' AND NEW.lease_token = OLD.lease_token
                   AND NEW.worker_id = OLD.worker_id AND NEW.leased_until >= OLD.leased_until THEN
                    RETURN NEW;
                END IF;
                IF NEW.status IN ('retry_wait', 'completed', 'failed') AND EXISTS (
                    SELECT 1 FROM ingestion_attempts a WHERE a.job_id = OLD.job_id
                    AND a.number = OLD.attempt_count AND a.token = OLD.lease_token
                    AND a.disposition = NEW.status AND a.failure IS NOT DISTINCT FROM NEW.failure
                    AND (NEW.status = 'retry_wait'
                         OR a.result_run_id IS NOT DISTINCT FROM NEW.result_run_id)
                ) THEN
                    RETURN NEW;
                END IF;
            END IF;
            RAISE EXCEPTION 'Invalid ingestion status transition';
        END $$;
        CREATE TRIGGER ingress_job_transition BEFORE INSERT OR UPDATE ON ingestion_jobs
        FOR EACH ROW EXECUTE FUNCTION guard_ingestion_job()
    """)
    op.execute("""
        CREATE FUNCTION guard_ingestion_attempt() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND OLD.finished_at IS NULL AND NEW.finished_at IS NOT NULL
               AND ROW(NEW.job_id, NEW.number, NEW.worker_id, NEW.token, NEW.started_at)
                   IS NOT DISTINCT FROM
                   ROW(OLD.job_id, OLD.number, OLD.worker_id, OLD.token, OLD.started_at)
               AND (NEW.result_run_id IS NULL OR EXISTS (
                    SELECT 1 FROM extraction_runs r JOIN ingestion_jobs j
                    ON j.version_id = r.version_id
                    WHERE j.job_id = NEW.job_id AND r.run_id = NEW.result_run_id
                    AND r.status = NEW.extraction_status AND r.sealed
               )) THEN
                RETURN NEW;
            END IF;
            IF TG_OP = 'INSERT' AND NEW.finished_at IS NULL AND EXISTS (
                SELECT 1 FROM ingestion_jobs j WHERE j.job_id = NEW.job_id
                AND j.status = 'running' AND j.attempt_count = NEW.number
                AND j.lease_token = NEW.token AND j.worker_id = NEW.worker_id
            ) THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'Immutable ingestion attempt';
        END $$;
        CREATE TRIGGER ingress_attempt_transition
        BEFORE INSERT OR UPDATE OR DELETE ON ingestion_attempts
        FOR EACH ROW EXECUTE FUNCTION guard_ingestion_attempt()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER ingress_job_transition ON ingestion_jobs")
    op.drop_table("ingestion_attempts")
    op.drop_table("ingestion_jobs")
    op.execute("DROP FUNCTION guard_ingestion_attempt()")
    op.execute("DROP FUNCTION guard_ingestion_job()")
