"""Add versioned document persistence and sealed extraction history."""

from alembic import op
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0002_document_persistence"
down_revision: str | None = "0001_enable_vector"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "document_sources",
        Column("source_id", String(80), primary_key=True),
        Column("kind", String(16), nullable=False),
        Column("institution", String(300), nullable=False),
        Column("public_origin", String(2083)),
        Column(
            "registered_at", DateTime(timezone=True), nullable=False, server_default=text("now()")
        ),
        CheckConstraint("source_id ~ '^[a-z0-9][a-z0-9_-]{0,79}$'", name="ck_doc_source_key"),
        CheckConstraint(
            "(kind = 'public' AND public_origin IS NOT NULL AND public_origin LIKE 'https://%') "
            "OR (kind = 'synthetic' AND public_origin IS NULL)",
            name="ck_doc_source_origin",
        ),
        CheckConstraint("length(btrim(institution)) > 0", name="ck_doc_source_institution"),
    )
    op.create_table(
        "documents",
        Column("document_id", String(64), primary_key=True),
        Column("source_id", String(80), ForeignKey("document_sources.source_id"), nullable=False),
        Column("document_key", String(80), nullable=False),
        Column(
            "registered_at", DateTime(timezone=True), nullable=False, server_default=text("now()")
        ),
        UniqueConstraint("source_id", "document_key", name="uq_document_source_key"),
        CheckConstraint("document_key ~ '^[a-z0-9][a-z0-9_-]{0,79}$'", name="ck_document_key"),
        CheckConstraint(
            "document_id = encode(sha256(convert_to("
            "'bankintel:document:v1:' || source_id || ':' || document_key, 'UTF8')), 'hex')",
            name="ck_document_identity",
        ),
    )
    op.create_table(
        "document_artifacts",
        Column("sha256", String(64), primary_key=True),
        Column("size_bytes", Integer, nullable=False),
        Column(
            "registered_at", DateTime(timezone=True), nullable=False, server_default=text("now()")
        ),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="ck_artifact_digest"),
        CheckConstraint("size_bytes BETWEEN 1 AND 20971520", name="ck_artifact_size"),
    )
    op.create_table(
        "document_versions",
        Column("version_id", String(64), primary_key=True),
        Column("document_id", String(64), ForeignKey("documents.document_id"), nullable=False),
        Column("version_key", String(80), nullable=False),
        Column("predecessor_id", String(64)),
        Column(
            "artifact_sha256", String(64), ForeignKey("document_artifacts.sha256"), nullable=False
        ),
        Column("schema_version", Integer, nullable=False),
        Column("title", String(300), nullable=False),
        Column("institution", String(300), nullable=False),
        Column("provenance", JSONB, nullable=False),
        Column("access", String(16), nullable=False),
        Column("claimed_rights", String(16), nullable=False),
        Column("claimed_decision_ref", String(300)),
        Column("publication_state", String(16), nullable=False),
        Column("publication_date", Date),
        Column("start_state", String(16), nullable=False),
        Column("effective_from", Date),
        Column("end_state", String(16), nullable=False),
        Column("effective_until", Date),
        Column("lifecycle", String(16), nullable=False),
        Column("staging_path", String(1024), nullable=False),
        Column("media_type", String(127), nullable=False),
        Column(
            "accepted_at", DateTime(timezone=True), nullable=False, server_default=text("now()")
        ),
        UniqueConstraint("document_id", "version_key", name="uq_document_version_key"),
        UniqueConstraint("document_id", "version_id", name="uq_document_version_pair"),
        UniqueConstraint("version_id", "artifact_sha256", name="uq_document_version_artifact"),
        ForeignKeyConstraint(
            ["document_id", "predecessor_id"],
            ["document_versions.document_id", "document_versions.version_id"],
            name="fk_version_same_document_predecessor",
        ),
        CheckConstraint("version_key ~ '^[a-z0-9][a-z0-9_-]{0,79}$'", name="ck_version_key"),
        CheckConstraint(
            "version_id = encode(sha256(convert_to("
            "'bankintel:version:v1:' || document_id || ':' || version_key, 'UTF8')), 'hex')",
            name="ck_version_identity",
        ),
        CheckConstraint("predecessor_id <> version_id", name="ck_version_predecessor"),
        CheckConstraint("schema_version = 1", name="ck_manifest_schema"),
        CheckConstraint("access IN ('public', 'internal')", name="ck_version_access"),
        CheckConstraint(
            "jsonb_typeof(provenance) = 'object' AND "
            "coalesce(provenance->>'kind' IN ('public', 'synthetic'), false)",
            name="ck_version_provenance",
        ),
        CheckConstraint(
            "length(btrim(title)) > 0 AND length(btrim(institution)) > 0", name="ck_labels"
        ),
        CheckConstraint(
            "(claimed_rights IN ('approved', 'denied') AND claimed_decision_ref IS NOT NULL) OR "
            "(claimed_rights IN ('unreviewed', 'not_applicable') AND claimed_decision_ref IS NULL)",
            name="ck_version_claimed_rights",
        ),
        CheckConstraint(
            "provenance->>'kind' <> 'public' OR claimed_rights <> 'not_applicable'",
            name="ck_public_rights_state",
        ),
        CheckConstraint(
            "publication_state IN ('known','unknown','not_applicable') AND "
            "(publication_state = 'known') = (publication_date IS NOT NULL) AND "
            "start_state IN ('known','unknown','not_applicable') AND "
            "(start_state = 'known') = (effective_from IS NOT NULL) AND "
            "end_state IN ('known','unknown','not_applicable') AND "
            "(end_state = 'known') = (effective_until IS NOT NULL)",
            name="ck_version_date_states",
        ),
        CheckConstraint(
            "(start_state <> 'not_applicable' OR end_state = 'not_applicable') AND "
            "(effective_from IS NULL OR effective_until IS NULL OR "
            "effective_from < effective_until)",
            name="ck_version_effective_interval",
        ),
        CheckConstraint(
            "lifecycle IN ('active','superseded','withdrawn')", name="ck_version_lifecycle"
        ),
        CheckConstraint("media_type IN ('application/pdf','text/plain')", name="ck_version_media"),
        CheckConstraint("length(staging_path) > 0", name="ck_version_staging_path"),
    )
    op.create_table(
        "document_rights_decisions",
        Column("decision_id", BigInteger, Identity(), primary_key=True),
        Column("version_id", String(64), nullable=False),
        Column("content_sha256", String(64), nullable=False),
        Column("decision_ref", String(300), nullable=False),
        Column("reviewer_ref", String(300), nullable=False),
        Column("status", String(16), nullable=False),
        Column("decided_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
        ForeignKeyConstraint(
            ["version_id", "content_sha256"],
            ["document_versions.version_id", "document_versions.artifact_sha256"],
            name="fk_rights_exact_version_artifact",
        ),
        UniqueConstraint("version_id", "decision_ref", name="uq_rights_decision_ref"),
        CheckConstraint("status IN ('approved','denied')", name="ck_trusted_rights_status"),
        CheckConstraint(
            "length(btrim(decision_ref)) > 0 AND length(btrim(reviewer_ref)) > 0",
            name="ck_trusted_rights_references",
        ),
    )
    op.create_table(
        "extraction_runs",
        Column("run_id", Uuid, primary_key=True),
        Column(
            "version_id", String(64), ForeignKey("document_versions.version_id"), nullable=False
        ),
        Column("schema_version", Integer, nullable=False),
        Column("parser_name", String(300), nullable=False),
        Column("parser_version", String(300), nullable=False),
        Column("ocr_name", String(300)),
        Column("ocr_version", String(300)),
        Column("language_data", String(300)),
        Column("config", JSONB, nullable=False),
        Column("config_sha256", String(64), nullable=False),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Column("completed_at", DateTime(timezone=True), nullable=False),
        Column("status", String(16), nullable=False),
        Column("page_count", Integer),
        Column("errors", JSONB, nullable=False),
        Column("quality_flags", JSONB, nullable=False),
        Column("sealed", Boolean, nullable=False, server_default=text("false")),
        CheckConstraint("schema_version = 1", name="ck_run_schema"),
        CheckConstraint("completed_at >= started_at", name="ck_run_chronology"),
        CheckConstraint("page_count IS NULL OR page_count BETWEEN 1 AND 100", name="ck_run_pages"),
        CheckConstraint("status IN ('complete','partial','failed')", name="ck_run_status"),
        CheckConstraint(
            "jsonb_typeof(errors) = 'array' AND jsonb_typeof(quality_flags) = 'array' AND "
            "(status = 'complete') = (jsonb_array_length(errors) = 0)",
            name="ck_run_diagnostics",
        ),
        CheckConstraint(
            "jsonb_typeof(config) = 'object' AND config_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_run_configuration",
        ),
        CheckConstraint(
            "(ocr_name IS NULL AND ocr_version IS NULL AND language_data IS NULL) OR "
            "(ocr_name IS NOT NULL AND ocr_version IS NOT NULL AND language_data IS NOT NULL)",
            name="ck_run_ocr_metadata",
        ),
    )
    op.create_table(
        "extraction_pages",
        Column("run_id", Uuid, ForeignKey("extraction_runs.run_id"), primary_key=True),
        Column("page_number", Integer, primary_key=True),
        Column("assessment", JSONB(none_as_null=True)),
        CheckConstraint("page_number BETWEEN 1 AND 100", name="ck_page_number"),
        CheckConstraint(
            "assessment IS NULL OR (jsonb_typeof(assessment) = 'object' AND "
            "coalesce(assessment->>'page_number' = page_number::text, false))",
            name="ck_page_assessment",
        ),
    )
    op.create_table(
        "extraction_blocks",
        Column("run_id", Uuid, primary_key=True),
        Column("ordinal", Integer, primary_key=True),
        Column("page_number", Integer, nullable=False),
        Column("block_type", String(16), nullable=False),
        Column("method", String(16), nullable=False),
        Column("body", Text),
        Column("section_path", JSONB, nullable=False),
        Column("region", JSONB(none_as_null=True)),
        Column("table_data", JSONB(none_as_null=True)),
        Column("quality_flags", JSONB, nullable=False),
        Column("confidence", Float(precision=53)),
        ForeignKeyConstraint(
            ["run_id", "page_number"],
            ["extraction_pages.run_id", "extraction_pages.page_number"],
            name="fk_block_run_page",
        ),
        CheckConstraint("ordinal >= 0", name="ck_block_ordinal"),
        CheckConstraint("method IN ('native','ocr','manual')", name="ck_block_method"),
        CheckConstraint(
            "(block_type = 'table' AND body IS NULL AND table_data IS NOT NULL AND "
            " jsonb_typeof(table_data) = 'object') OR "
            "(block_type IN ('heading','paragraph','list_item') AND body IS NOT NULL AND "
            " length(btrim(body)) > 0 AND table_data IS NULL)",
            name="ck_block_payload",
        ),
        CheckConstraint(
            "jsonb_typeof(section_path) = 'array' AND jsonb_typeof(quality_flags) = 'array' "
            "AND (region IS NULL OR jsonb_typeof(region) = 'object')",
            name="ck_block_structure",
        ),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="ck_block_confidence"),
    )
    op.create_index(
        "uq_document_first_version",
        "document_versions",
        ["document_id"],
        unique=True,
        postgresql_where=text("predecessor_id IS NULL"),
    )
    op.create_index(
        "ix_document_versions_lineage", "document_versions", ["document_id", "predecessor_id"]
    )
    op.create_index("ix_document_versions_artifact", "document_versions", ["artifact_sha256"])
    op.create_index(
        "ix_document_rights_latest", "document_rights_decisions", ["version_id", "decision_id"]
    )
    op.create_index(
        "ix_extraction_runs_history", "extraction_runs", ["version_id", "completed_at", "run_id"]
    )
    op.create_index(
        "ix_extraction_blocks_page", "extraction_blocks", ["run_id", "page_number", "ordinal"]
    )

    op.execute("""
        CREATE FUNCTION bankintel_immutable_document_row() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'immutable document evidence' USING ERRCODE = '55000';
        END $$""")
    for relation in (
        "document_sources",
        "documents",
        "document_artifacts",
        "document_versions",
        "document_rights_decisions",
    ):
        op.execute(
            f"CREATE TRIGGER immutable_evidence BEFORE UPDATE OR DELETE ON {relation} "
            "FOR EACH ROW EXECUTE FUNCTION bankintel_immutable_document_row()"
        )
    op.execute("""
        CREATE FUNCTION bankintel_require_predecessor() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.predecessor_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM document_versions
                WHERE version_id = NEW.predecessor_id AND document_id = NEW.document_id
            ) THEN
                RAISE EXCEPTION 'predecessor must already exist' USING ERRCODE = '23503';
            END IF;
            RETURN NEW;
        END $$""")
    op.execute(
        "CREATE TRIGGER existing_predecessor BEFORE INSERT ON document_versions "
        "FOR EACH ROW EXECUTE FUNCTION bankintel_require_predecessor()"
    )
    op.execute("""
        CREATE FUNCTION bankintel_guard_run() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NOT NEW.sealed THEN RETURN NEW; END IF;
            ELSIF TG_OP = 'UPDATE' THEN
                IF NOT OLD.sealed AND NEW.sealed AND
                   (to_jsonb(OLD) - 'sealed') = (to_jsonb(NEW) - 'sealed')
                THEN RETURN NEW; END IF;
            END IF;
            RAISE EXCEPTION 'immutable extraction run' USING ERRCODE = '55000';
        END $$""")
    op.execute(
        "CREATE TRIGGER guarded_run BEFORE INSERT OR UPDATE OR DELETE ON extraction_runs "
        "FOR EACH ROW EXECUTE FUNCTION bankintel_guard_run()"
    )
    op.execute("""
        CREATE FUNCTION bankintel_guard_evidence_child() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' AND (
                SELECT sealed FROM extraction_runs WHERE run_id = NEW.run_id FOR SHARE
            ) IS FALSE THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'immutable extraction evidence' USING ERRCODE = '55000';
        END $$""")
    for relation in ("extraction_pages", "extraction_blocks"):
        op.execute(
            f"CREATE TRIGGER guarded_child BEFORE INSERT OR UPDATE OR DELETE ON {relation} "
            "FOR EACH ROW EXECUTE FUNCTION bankintel_guard_evidence_child()"
        )
    op.execute("""
        CREATE FUNCTION bankintel_validate_sealed_run() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            attempt extraction_runs%ROWTYPE;
            block_total bigint;
            last_ordinal integer;
            page_total bigint;
            last_page integer;
        BEGIN
            SELECT * INTO STRICT attempt FROM extraction_runs WHERE run_id = NEW.run_id;
            SELECT count(*), max(ordinal) INTO block_total, last_ordinal
                FROM extraction_blocks WHERE run_id = NEW.run_id;
            IF NOT attempt.sealed OR (attempt.status = 'failed') <> (block_total = 0)
               OR (block_total > 0 AND block_total <> last_ordinal + 1) THEN
                RAISE EXCEPTION 'incomplete extraction evidence' USING ERRCODE = '23514';
            END IF;
            IF attempt.page_count IS NOT NULL THEN
                SELECT count(*), max(page_number) INTO page_total, last_page
                    FROM extraction_pages WHERE run_id = NEW.run_id;
                IF page_total <> attempt.page_count OR last_page <> attempt.page_count THEN
                    RAISE EXCEPTION 'incomplete physical page evidence' USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NULL;
        END $$""")
    op.execute(
        "CREATE CONSTRAINT TRIGGER completed_run AFTER INSERT ON extraction_runs "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION bankintel_validate_sealed_run()"
    )


def downgrade() -> None:
    # Explicitly destructive for Task 204 data. Leave the vector extension in place.
    op.drop_table("extraction_blocks")
    op.drop_table("extraction_pages")
    op.drop_table("extraction_runs")
    op.drop_table("document_rights_decisions")
    op.drop_table("document_versions")
    op.drop_table("document_artifacts")
    op.drop_table("documents")
    op.drop_table("document_sources")
    op.execute("DROP FUNCTION bankintel_validate_sealed_run()")
    op.execute("DROP FUNCTION bankintel_guard_evidence_child()")
    op.execute("DROP FUNCTION bankintel_guard_run()")
    op.execute("DROP FUNCTION bankintel_require_predecessor()")
    op.execute("DROP FUNCTION bankintel_immutable_document_row()")
