# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE cap_ai.model_deployments (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            revision uuid NOT NULL REFERENCES cap_ai.models(revision) ON DELETE CASCADE,
            provider_id uuid NOT NULL REFERENCES cap_ai.model_providers(id),
            weight int NOT NULL DEFAULT 1 CHECK (weight >= 1),
            priority int NOT NULL DEFAULT 0,
            rpm int CHECK (rpm IS NULL OR rpm > 0),
            tpm int CHECK (tpm IS NULL OR tpm > 0),
            enabled boolean NOT NULL DEFAULT true,
            UNIQUE (revision, provider_id)
        );

        INSERT INTO cap_ai.model_deployments (revision, provider_id)
        SELECT revision, provider_id FROM cap_ai.models WHERE provider_id IS NOT NULL
        ON CONFLICT DO NOTHING;
    """)

    # The provider FK on cap_ai.models was created without an explicit name, so
    # PostgreSQL auto-named it. Resolve the actual constraint name at migration
    # time instead of guessing it.
    op.execute("""
        DO $$
        DECLARE
            fk_name text;
        BEGIN
            SELECT con.conname INTO fk_name
            FROM pg_constraint con
            JOIN pg_class rel ON rel.oid = con.conrelid
            JOIN pg_namespace n ON n.oid = rel.relnamespace
            WHERE n.nspname = 'cap_ai'
              AND rel.relname = 'models'
              AND con.contype = 'f'
              AND con.confrelid = 'cap_ai.model_providers'::regclass;
            IF fk_name IS NOT NULL THEN
                EXECUTE format('ALTER TABLE cap_ai.models DROP CONSTRAINT %I', fk_name);
            END IF;
        END $$;
    """)

    op.execute("""
        ALTER TABLE cap_ai.models ALTER COLUMN provider_id DROP NOT NULL;
        ALTER TABLE cap_ai.models
            ADD CONSTRAINT models_provider_id_fkey
                FOREIGN KEY (provider_id) REFERENCES cap_ai.model_providers(id)
                ON DELETE SET NULL;

        GRANT SELECT ON cap_ai.model_deployments TO dxos_ai_api, dxos_ai_worker;
        GRANT INSERT, DELETE ON cap_ai.model_deployments TO dxos_ai_api;
        GRANT UPDATE (weight, priority, rpm, tpm, enabled)
            ON cap_ai.model_deployments TO dxos_ai_api;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
