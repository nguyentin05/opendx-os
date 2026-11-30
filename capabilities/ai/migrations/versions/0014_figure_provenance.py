# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Additive only. Figure captions are optional derived data, so their bounded status
    # is stored next to the version that produced it; a resumed embedding run cannot
    # recompute it because a failed figure produced no chunk to key on.
    op.execute("""
        ALTER TABLE cap_ai.document_versions
            ADD COLUMN figure_status text
                CHECK (figure_status IS NULL OR figure_status IN (
                    'FIGURE_PARTIAL','MODEL_CALL_UNCERTAIN'
                ));

        -- The parser now emits independent figures, so the internal representation
        -- changes and every index built by the older profile stays non-searchable until
        -- an explicit development rebuild.
        CREATE OR REPLACE FUNCTION cap_ai.current_index_profile()
        RETURNS text LANGUAGE sql IMMUTABLE
        SET search_path = pg_catalog, pg_temp AS $$
            SELECT 'contextual-v2-figures'::text
        $$;

        GRANT UPDATE (figure_status) ON cap_ai.document_versions TO dxos_ai_worker;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
