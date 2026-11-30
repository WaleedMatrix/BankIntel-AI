"""Add transactional lexical search generations and a GIN text index."""

from alembic import op

revision = "0005_lexical_retrieval"
down_revision = "0004_versioned_embeddings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE lexical_generations (
            generation_id varchar(64) PRIMARY KEY CHECK (generation_id ~ '^[0-9a-f]{64}$'),
            version_id varchar(64) NOT NULL REFERENCES document_versions,
            run_id uuid NOT NULL REFERENCES extraction_runs,
            chunk_set_id varchar(64) NOT NULL CHECK (chunk_set_id ~ '^[0-9a-f]{64}$'),
            evidence_sha256 varchar(64) NOT NULL CHECK (evidence_sha256 ~ '^[0-9a-f]{64}$'),
            chunk_configuration jsonb NOT NULL CHECK (jsonb_typeof(chunk_configuration)='object'),
            profile jsonb NOT NULL CHECK (jsonb_typeof(profile)='object'),
            profile_sha256 varchar(64) NOT NULL CHECK (profile_sha256 ~ '^[0-9a-f]{64}$'),
            access varchar(16) NOT NULL CHECK (access IN ('public','internal')),
            as_of date,
            review_confirmed boolean NOT NULL,
            expected_parents integer NOT NULL CHECK (expected_parents BETWEEN 1 AND 50000),
            sealed boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE lexical_entries (
            generation_id varchar(64) NOT NULL REFERENCES lexical_generations,
            parent_chunk_id varchar(64) NOT NULL CHECK (parent_chunk_id ~ '^[0-9a-f]{64}$'),
            ordinal integer NOT NULL CHECK (ordinal >= 0),
            fields_sha256 varchar(64) NOT NULL CHECK (fields_sha256 ~ '^[0-9a-f]{64}$'),
            search_vector tsvector NOT NULL,
            PRIMARY KEY (generation_id, parent_chunk_id),
            CONSTRAINT uq_lexical_entry_ordinal UNIQUE (generation_id, ordinal)
        );
        CREATE INDEX ix_lexical_entries_vector ON lexical_entries USING gin (search_vector);
    """)
    op.execute("""
        CREATE FUNCTION bankintel_guard_lexical() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE parent_sealed boolean;
        BEGIN
            IF TG_TABLE_NAME = 'lexical_generations' AND TG_OP = 'INSERT' THEN
                IF NEW.sealed OR NOT EXISTS (
                    SELECT 1 FROM extraction_runs r
                    JOIN document_versions d ON d.version_id = r.version_id
                    WHERE r.run_id = NEW.run_id AND r.version_id = NEW.version_id
                      AND r.sealed AND r.status <> 'failed' AND d.access = NEW.access
                      AND d.lifecycle <> 'withdrawn'
                      AND (r.status = 'complete' OR NEW.review_confirmed)
                ) THEN
                    RAISE EXCEPTION 'Invalid evidence for lexical generation' USING ERRCODE='23514';
                END IF;
                RETURN NEW;
            ELSIF TG_TABLE_NAME = 'lexical_generations' AND TG_OP = 'UPDATE' THEN
                IF NOT OLD.sealed AND NEW.sealed AND
                   (to_jsonb(OLD) - 'sealed') = (to_jsonb(NEW) - 'sealed') THEN
                    RETURN NEW;
                END IF;
            ELSIF TG_TABLE_NAME = 'lexical_entries' AND TG_OP = 'INSERT' THEN
                SELECT sealed INTO parent_sealed FROM lexical_generations
                WHERE generation_id = NEW.generation_id FOR SHARE;
                IF FOUND AND NOT parent_sealed THEN RETURN NEW; END IF;
            END IF;
            RAISE EXCEPTION 'Lexical history is immutable' USING ERRCODE='23514';
        END $$;
        CREATE TRIGGER guard_lexical_generation BEFORE INSERT OR UPDATE OR DELETE
            ON lexical_generations FOR EACH ROW EXECUTE FUNCTION bankintel_guard_lexical();
        CREATE TRIGGER guard_lexical_entries BEFORE INSERT OR UPDATE OR DELETE
            ON lexical_entries FOR EACH ROW EXECUTE FUNCTION bankintel_guard_lexical();
    """)
    op.execute("""
        CREATE FUNCTION bankintel_validate_lexical_generation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE generation lexical_generations; actual integer; last_ordinal integer;
        BEGIN
            SELECT * INTO generation FROM lexical_generations
                WHERE generation_id = NEW.generation_id;
            SELECT count(*), max(ordinal) INTO actual, last_ordinal FROM lexical_entries
                WHERE generation_id = NEW.generation_id;
            IF NOT generation.sealed OR actual <> generation.expected_parents
                OR last_ordinal <> actual - 1 THEN
                RAISE EXCEPTION 'Lexical generation must be published completely'
                    USING ERRCODE='23514';
            END IF;
            RETURN NULL;
        END $$;
        CREATE CONSTRAINT TRIGGER lexical_generation_complete
            AFTER INSERT ON lexical_generations DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION bankintel_validate_lexical_generation();
    """)


def downgrade() -> None:
    op.drop_table("lexical_entries")
    op.drop_table("lexical_generations")
    op.execute("DROP FUNCTION bankintel_validate_lexical_generation()")
    op.execute("DROP FUNCTION bankintel_guard_lexical()")
