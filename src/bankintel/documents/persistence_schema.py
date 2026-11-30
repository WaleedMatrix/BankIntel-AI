"""Relational catalog and extraction evidence owned by the documents module."""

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
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from bankintel.database.base import Base

sources = Table(
    "document_sources",
    Base.metadata,
    Column("source_id", String(80), primary_key=True),
    Column("kind", String(16), nullable=False),
    Column("institution", String(300), nullable=False),
    Column("public_origin", String(2083)),
    Column("registered_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    CheckConstraint("source_id ~ '^[a-z0-9][a-z0-9_-]{0,79}$'", name="ck_doc_source_key"),
    CheckConstraint(
        "(kind = 'public' AND public_origin IS NOT NULL AND public_origin LIKE 'https://%') "
        "OR (kind = 'synthetic' AND public_origin IS NULL)",
        name="ck_doc_source_origin",
    ),
    CheckConstraint("length(btrim(institution)) > 0", name="ck_doc_source_institution"),
)

documents = Table(
    "documents",
    Base.metadata,
    Column("document_id", String(64), primary_key=True),
    Column("source_id", String(80), ForeignKey("document_sources.source_id"), nullable=False),
    Column("document_key", String(80), nullable=False),
    Column("registered_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    UniqueConstraint("source_id", "document_key", name="uq_document_source_key"),
    CheckConstraint("document_key ~ '^[a-z0-9][a-z0-9_-]{0,79}$'", name="ck_document_key"),
    CheckConstraint(
        "document_id = encode(sha256(convert_to("
        "'bankintel:document:v1:' || source_id || ':' || document_key, 'UTF8')), 'hex')",
        name="ck_document_identity",
    ),
)

artifacts = Table(
    "document_artifacts",
    Base.metadata,
    Column("sha256", String(64), primary_key=True),
    Column("size_bytes", Integer, nullable=False),
    Column("registered_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="ck_artifact_digest"),
    CheckConstraint("size_bytes BETWEEN 1 AND 20971520", name="ck_artifact_size"),
)

versions = Table(
    "document_versions",
    Base.metadata,
    Column("version_id", String(64), primary_key=True),
    Column("document_id", String(64), ForeignKey("documents.document_id"), nullable=False),
    Column("version_key", String(80), nullable=False),
    Column("predecessor_id", String(64)),
    Column("artifact_sha256", String(64), ForeignKey("document_artifacts.sha256"), nullable=False),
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
    Column("accepted_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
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
        "(effective_from IS NULL OR effective_until IS NULL OR effective_from < effective_until)",
        name="ck_version_effective_interval",
    ),
    CheckConstraint(
        "lifecycle IN ('active','superseded','withdrawn')", name="ck_version_lifecycle"
    ),
    CheckConstraint("media_type IN ('application/pdf','text/plain')", name="ck_version_media"),
    CheckConstraint("length(staging_path) > 0", name="ck_version_staging_path"),
)

rights = Table(
    "document_rights_decisions",
    Base.metadata,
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

runs = Table(
    "extraction_runs",
    Base.metadata,
    Column("run_id", Uuid, primary_key=True),
    Column("version_id", String(64), ForeignKey("document_versions.version_id"), nullable=False),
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
    CheckConstraint(
        "page_count IS NULL OR page_count BETWEEN 1 AND CASE WHEN "
        "config->>'native_profile' = 'reviewed-native-ranges-v1' THEN 240 ELSE 100 END",
        name="ck_run_pages",
    ),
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

pages = Table(
    "extraction_pages",
    Base.metadata,
    Column("run_id", Uuid, ForeignKey("extraction_runs.run_id"), primary_key=True),
    Column("page_number", Integer, primary_key=True),
    Column("assessment", JSONB(none_as_null=True)),
    CheckConstraint("page_number BETWEEN 1 AND 240", name="ck_page_number"),
    CheckConstraint(
        "assessment IS NULL OR (jsonb_typeof(assessment) = 'object' AND "
        "coalesce(assessment->>'page_number' = page_number::text, false))",
        name="ck_page_assessment",
    ),
)

blocks = Table(
    "extraction_blocks",
    Base.metadata,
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

Index(
    "uq_document_first_version",
    versions.c.document_id,
    unique=True,
    postgresql_where=text("predecessor_id IS NULL"),
)
Index("ix_document_versions_lineage", versions.c.document_id, versions.c.predecessor_id)
Index("ix_document_versions_artifact", versions.c.artifact_sha256)
Index("ix_document_rights_latest", rights.c.version_id, rights.c.decision_id)
Index("ix_extraction_runs_history", runs.c.version_id, runs.c.completed_at, runs.c.run_id)
Index("ix_extraction_blocks_page", blocks.c.run_id, blocks.c.page_number, blocks.c.ordinal)
