"""Add immutable CPU embedding generations and pgvector storage."""

from alembic import op

revision = "0004_versioned_embeddings"
down_revision = "0003_durable_ingestion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE embedding_models (
            model_id varchar(64) PRIMARY KEY CHECK (model_id ~ '^[0-9a-f]{64}$'),
            dimensions integer NOT NULL CHECK (dimensions BETWEEN 1 AND 1536),
            spec jsonb NOT NULL CHECK (jsonb_typeof(spec) = 'object'),
            CONSTRAINT uq_embedding_model_dimensions UNIQUE (model_id, dimensions)
        );
        CREATE TABLE embedding_generations (
            generation_id varchar(64) PRIMARY KEY CHECK (generation_id ~ '^[0-9a-f]{64}$'),
            model_id varchar(64) NOT NULL REFERENCES embedding_models,
            version_id varchar(64) NOT NULL REFERENCES document_versions,
            run_id uuid NOT NULL REFERENCES extraction_runs,
            chunk_set_id varchar(64) NOT NULL CHECK (chunk_set_id ~ '^[0-9a-f]{64}$'),
            evidence_sha256 varchar(64) NOT NULL CHECK (evidence_sha256 ~ '^[0-9a-f]{64}$'),
            configuration_sha256 varchar(64) NOT NULL
                CHECK (configuration_sha256 ~ '^[0-9a-f]{64}$'),
            chunk_configuration jsonb NOT NULL CHECK (jsonb_typeof(chunk_configuration)='object'),
            inference_configuration jsonb NOT NULL
                CHECK (jsonb_typeof(inference_configuration)='object'),
            access varchar(16) NOT NULL CHECK (access IN ('public', 'internal')),
            as_of date,
            review_confirmed boolean NOT NULL,
            expected_segments integer NOT NULL CHECK (expected_segments BETWEEN 1 AND 50000),
            sealed boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_embedding_generation_model UNIQUE (generation_id, model_id)
        );
        CREATE INDEX ix_embedding_generations_space ON embedding_generations (model_id, access);
        CREATE TABLE evidence_embeddings (
            generation_id varchar(64) NOT NULL,
            ordinal integer NOT NULL CHECK (ordinal >= 0),
            model_id varchar(64) NOT NULL,
            segment_id varchar(64) NOT NULL CHECK (segment_id ~ '^[0-9a-f]{64}$'),
            parent_chunk_id varchar(64) NOT NULL CHECK (parent_chunk_id ~ '^[0-9a-f]{64}$'),
            dimensions integer NOT NULL,
            input_sha256 varchar(64) NOT NULL CHECK (input_sha256 ~ '^[0-9a-f]{64}$'),
            descriptor jsonb NOT NULL CHECK (jsonb_typeof(descriptor)='object'),
            embedding vector NOT NULL CHECK (
                vector_dims(embedding) = dimensions AND vector_norm(embedding)
                    BETWEEN 0.9999 AND 1.0001
            ),
            PRIMARY KEY (generation_id, ordinal),
            CONSTRAINT uq_embedding_segment UNIQUE (generation_id, segment_id),
            CONSTRAINT fk_embedding_generation_space FOREIGN KEY (generation_id, model_id)
                REFERENCES embedding_generations (generation_id, model_id),
            CONSTRAINT fk_embedding_model_dimensions FOREIGN KEY (model_id, dimensions)
                REFERENCES embedding_models (model_id, dimensions)
        );
    """)
    op.execute("""
        CREATE FUNCTION bankintel_guard_embedding() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE parent_sealed boolean;
        BEGIN
            IF TG_TABLE_NAME = 'embedding_generations' AND TG_OP = 'INSERT' THEN
                IF NEW.sealed OR NOT EXISTS (
                    SELECT 1 FROM extraction_runs r
                    JOIN document_versions d ON d.version_id = r.version_id
                    WHERE r.run_id = NEW.run_id AND r.version_id = NEW.version_id
                      AND r.sealed AND r.status <> 'failed' AND d.access = NEW.access
                      AND d.lifecycle <> 'withdrawn'
                      AND (r.status = 'complete' OR NEW.review_confirmed)
                ) THEN
                    RAISE EXCEPTION 'Invalid evidence for embedding generation'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            ELSIF TG_TABLE_NAME = 'embedding_generations' AND TG_OP = 'UPDATE' THEN
                IF NOT OLD.sealed AND NEW.sealed AND
                   (to_jsonb(OLD) - 'sealed') = (to_jsonb(NEW) - 'sealed') THEN
                    RETURN NEW;
                END IF;
            ELSIF TG_TABLE_NAME = 'evidence_embeddings' AND TG_OP = 'INSERT' THEN
                SELECT sealed INTO parent_sealed FROM embedding_generations
                WHERE generation_id = NEW.generation_id FOR SHARE;
                IF FOUND AND NOT parent_sealed THEN RETURN NEW; END IF;
            END IF;
            RAISE EXCEPTION 'Embedding history is immutable' USING ERRCODE = '23514';
        END $$;
        CREATE TRIGGER guard_embedding_models BEFORE UPDATE OR DELETE ON embedding_models
        FOR EACH ROW EXECUTE FUNCTION bankintel_guard_embedding();
        CREATE TRIGGER guard_embedding_generations BEFORE INSERT OR UPDATE OR DELETE
        ON embedding_generations FOR EACH ROW EXECUTE FUNCTION bankintel_guard_embedding();
        CREATE TRIGGER guard_evidence_embeddings BEFORE INSERT OR UPDATE OR DELETE
        ON evidence_embeddings FOR EACH ROW EXECUTE FUNCTION bankintel_guard_embedding();
    """)
    op.execute("""
        CREATE FUNCTION bankintel_validate_embedding_generation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE full_generation embedding_generations; actual integer; last_ordinal integer;
        BEGIN
            SELECT * INTO full_generation FROM embedding_generations
                WHERE generation_id = NEW.generation_id;
            SELECT count(*), max(ordinal) INTO actual, last_ordinal FROM evidence_embeddings
                WHERE generation_id = NEW.generation_id;
            IF NOT full_generation.sealed OR actual <> full_generation.expected_segments
                OR last_ordinal <> actual - 1 THEN
                RAISE EXCEPTION 'Embedding generation must be published completely'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$;
        CREATE CONSTRAINT TRIGGER embedding_generation_complete
            AFTER INSERT ON embedding_generations DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION bankintel_validate_embedding_generation();
    """)


def downgrade() -> None:
    op.drop_table("evidence_embeddings")
    op.drop_table("embedding_generations")
    op.drop_table("embedding_models")
    op.execute("DROP FUNCTION bankintel_validate_embedding_generation()")
    op.execute("DROP FUNCTION bankintel_guard_embedding()")
