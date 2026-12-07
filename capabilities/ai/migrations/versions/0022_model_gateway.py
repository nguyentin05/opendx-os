# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Provider-agnostic gateway metadata, probes, and ordered fallbacks."""

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        -- A data-driven protocol registry replaces the hard-coded list. Drop
        -- every check constraint that still enumerates protocols, whatever
        -- PostgreSQL named it.
        DO $$
        DECLARE con record;
        BEGIN
            FOR con IN
                SELECT conname FROM pg_constraint
                WHERE conrelid = 'cap_ai.model_providers'::regclass
                  AND contype = 'c'
                  AND pg_get_constraintdef(oid) ILIKE '%protocol%'
            LOOP
                EXECUTE format(
                    'ALTER TABLE cap_ai.model_providers DROP CONSTRAINT %I',
                    con.conname
                );
            END LOOP;
        END $$;

        -- Model parameters: one flat object, or one nested object, of scalars
        -- and scalar lists. CHECK cannot contain a subquery, so the shape lives
        -- in an immutable function.
        CREATE FUNCTION cap_ai.valid_model_params(value jsonb) RETURNS boolean
        LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            entry record;
            item record;
            element jsonb;
            kind text;
        BEGIN
            IF jsonb_typeof(value) <> 'object' OR octet_length(value::text) > 4096 THEN
                RETURN false;
            END IF;
            FOR entry IN SELECT * FROM jsonb_each(value) LOOP
                kind := jsonb_typeof(entry.value);
                IF kind IN ('string', 'number', 'boolean', 'null') THEN
                    CONTINUE;
                ELSIF kind = 'array' THEN
                    FOR element IN SELECT * FROM jsonb_array_elements(entry.value) LOOP
                        IF jsonb_typeof(element) IN ('object', 'array') THEN
                            RETURN false;
                        END IF;
                    END LOOP;
                ELSIF kind = 'object' THEN
                    FOR item IN SELECT * FROM jsonb_each(entry.value) LOOP
                        kind := jsonb_typeof(item.value);
                        IF kind IN ('string', 'number', 'boolean', 'null') THEN
                            CONTINUE;
                        ELSIF kind = 'array' THEN
                            FOR element IN SELECT * FROM jsonb_array_elements(item.value) LOOP
                                IF jsonb_typeof(element) IN ('object', 'array') THEN
                                    RETURN false;
                                END IF;
                            END LOOP;
                        ELSE
                            RETURN false;
                        END IF;
                    END LOOP;
                ELSE
                    RETURN false;
                END IF;
            END LOOP;
            RETURN true;
        END $$;

        ALTER TABLE cap_ai.models
            ADD COLUMN params jsonb NOT NULL DEFAULT '{}'::jsonb,
            ADD COLUMN capabilities jsonb NOT NULL DEFAULT '{}'::jsonb,
            ADD CONSTRAINT models_params_shape CHECK (cap_ai.valid_model_params(params)),
            ADD CONSTRAINT models_capabilities_shape CHECK (
                jsonb_typeof(capabilities) = 'object'
                AND octet_length(capabilities::text) <= 2048
            );

        CREATE TABLE cap_ai.model_probes (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            revision uuid NOT NULL REFERENCES cap_ai.models(revision) ON DELETE CASCADE,
            purpose text NOT NULL CHECK (
                purpose IN ('LLM', 'EMBEDDING', 'VLM', 'RERANKER')
            ),
            state text NOT NULL CHECK (
                state IN ('SUCCEEDED', 'FAILED_UNSENT', 'UNCERTAIN')
            ),
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX model_probes_succeeded_idx
            ON cap_ai.model_probes (revision, created_at DESC)
            WHERE state = 'SUCCEEDED';

        -- Existing succeeded operations are evidence enough to keep a bound
        -- revision usable across the upgrade; the admin may re-probe at will.
        INSERT INTO cap_ai.model_probes (revision, purpose, state, created_at)
        SELECT DISTINCT ON (operation.revision, operation.purpose)
            operation.revision, operation.purpose, 'SUCCEEDED',
            COALESCE(operation.finished_at, operation.created_at)
        FROM cap_ai.model_operations operation
        JOIN cap_ai.models model
            ON model.revision = operation.revision
            AND model.purpose = operation.purpose
        WHERE operation.state = 'SUCCEEDED'
        ORDER BY operation.revision, operation.purpose,
            COALESCE(operation.finished_at, operation.created_at) DESC;

        CREATE TABLE cap_ai.model_fallbacks (
            purpose text NOT NULL CHECK (purpose IN ('LLM', 'VLM', 'RERANKER')),
            position int NOT NULL CHECK (position >= 0),
            revision uuid NOT NULL REFERENCES cap_ai.models(revision) ON DELETE CASCADE,
            PRIMARY KEY (purpose, position),
            UNIQUE (purpose, revision)
        );

        CREATE FUNCTION cap_ai.enforce_model_fallback() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            chosen_execution text;
            primary_execution text;
        BEGIN
            SELECT p.execution INTO chosen_execution
            FROM cap_ai.models m JOIN cap_ai.model_providers p ON p.id = m.provider_id
            WHERE m.revision = NEW.revision AND m.purpose = NEW.purpose;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'fallback revision must exist with the fallback purpose';
            END IF;
            SELECT p.execution INTO primary_execution
            FROM cap_ai.model_slots s
            JOIN cap_ai.models m ON m.revision = s.revision AND m.purpose = s.purpose
            JOIN cap_ai.model_providers p ON p.id = m.provider_id
            WHERE s.purpose = NEW.purpose;
            IF primary_execution IS NOT NULL AND primary_execution <> chosen_execution THEN
                RAISE EXCEPTION 'fallback execution must match the bound model';
            END IF;
            RETURN NEW;
        END $$;

        CREATE TRIGGER model_fallbacks_execution
            BEFORE INSERT OR UPDATE ON cap_ai.model_fallbacks
            FOR EACH ROW EXECUTE FUNCTION cap_ai.enforce_model_fallback();

        CREATE FUNCTION cap_ai.enforce_slot_fallback_execution() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
        DECLARE chosen_execution text;
        BEGIN
            IF NEW.revision IS NULL THEN
                RETURN NEW;
            END IF;
            SELECT p.execution INTO chosen_execution
            FROM cap_ai.models m JOIN cap_ai.model_providers p ON p.id = m.provider_id
            WHERE m.revision = NEW.revision AND m.purpose = NEW.purpose;
            IF EXISTS (
                SELECT 1 FROM cap_ai.model_fallbacks f
                JOIN cap_ai.models m ON m.revision = f.revision
                JOIN cap_ai.model_providers p ON p.id = m.provider_id
                WHERE f.purpose = NEW.purpose AND p.execution <> chosen_execution
            ) THEN
                RAISE EXCEPTION 'clear model fallbacks before changing execution';
            END IF;
            RETURN NEW;
        END $$;

        CREATE TRIGGER model_slots_fallback_execution
            BEFORE UPDATE OF revision ON cap_ai.model_slots
            FOR EACH ROW EXECUTE FUNCTION cap_ai.enforce_slot_fallback_execution();

        -- Ledger keys are per candidate: the slot's model is position 0. Keep the
        -- embedding uncertainty probe aligned with the gateway's key formula.
        CREATE OR REPLACE FUNCTION cap_ai.embedding_attempt_uncertain(job uuid)
        RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
            SELECT EXISTS (
                SELECT FROM cap_ai.ingestion_jobs j
                JOIN cap_ai.document_versions v ON v.id=j.version_id
                CROSS JOIN LATERAL (
                    SELECT min(c.ordinal) AS ordinal FROM cap_ai.document_chunks c
                    WHERE c.version_id=v.id AND (c.embedding IS NULL OR
                        (j.target_embedding_revision IS NOT NULL
                         AND c.model_revision<>j.target_embedding_revision))
                ) missing
                JOIN cap_ai.model_operations ledger ON ledger.operation_key=encode(sha256(
                    convert_to('EMBEDDING:ingest:' || j.id || ':embedding:' ||
                        CASE WHEN j.target_embedding_revision IS NULL THEN ''
                            ELSE j.target_embedding_revision || ':' || j.embedding_attempt || ':'
                        END || ((COALESCE(missing.ordinal,0) / 8) * 8), 'UTF8')
                ),'hex')
                WHERE j.id=job AND (v.chunk_count IS NULL OR missing.ordinal IS NOT NULL)
                  AND (j.target_embedding_revision IS NOT NULL OR j.embedding_attempt=0)
                  AND ledger.purpose='EMBEDDING'
                  AND ledger.state IN ('MAY_HAVE_SENT','UNCERTAIN','SUCCEEDED')
            )
        $$;

        REVOKE ALL ON FUNCTION cap_ai.valid_model_params(jsonb) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION cap_ai.valid_model_params(jsonb)
            TO dxos_ai_api, dxos_ai_worker;
        GRANT SELECT ON cap_ai.model_probes, cap_ai.model_fallbacks
            TO dxos_ai_api, dxos_ai_worker;
        GRANT INSERT ON cap_ai.model_probes TO dxos_ai_api;
        GRANT INSERT, UPDATE, DELETE ON cap_ai.model_fallbacks TO dxos_ai_api;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
