# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Additive only. Metadata is derived from an immutable version; a missing or
    # skipped summary never makes a READY version unsearchable.
    op.execute("""
        ALTER TABLE cap_ai.document_versions
            ADD COLUMN summary text,
            ADD COLUMN topics jsonb NOT NULL DEFAULT '[]'::jsonb,
            ADD COLUMN metadata_status text NOT NULL DEFAULT 'PENDING',
            ADD COLUMN metadata_updated_at timestamptz NOT NULL DEFAULT now();
        ALTER TABLE cap_ai.document_versions
            ADD CONSTRAINT document_versions_topics_array
                CHECK (jsonb_typeof(topics) = 'array') NOT VALID,
            ADD CONSTRAINT document_versions_metadata_status
                CHECK (metadata_status IN ('PENDING','READY','SKIPPED','FAILED')) NOT VALID;
        ALTER TABLE cap_ai.document_versions
            VALIDATE CONSTRAINT document_versions_topics_array;
        ALTER TABLE cap_ai.document_versions
            VALIDATE CONSTRAINT document_versions_metadata_status;

        GRANT SELECT (summary,topics,metadata_status,metadata_updated_at)
            ON cap_ai.document_versions TO dxos_ai_api, dxos_ai_worker;
        GRANT UPDATE (summary,topics,metadata_status,metadata_updated_at)
            ON cap_ai.document_versions TO dxos_ai_api, dxos_ai_worker;
        -- The worker now derives catalog metadata after finalization, so it needs
        -- the same narrow uploader lookup the API already uses.
        GRANT EXECUTE ON FUNCTION cap_ai.source_uploader(uuid,uuid) TO dxos_ai_worker;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
