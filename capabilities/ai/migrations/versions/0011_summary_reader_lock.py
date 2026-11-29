# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION cap_ai.lock_summary_reader_roles(actor uuid)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            PERFORM 1 FROM core.user_roles r WHERE r.user_id=actor
            ORDER BY r.role_name FOR SHARE;
        END
        $$;
        REVOKE ALL ON FUNCTION cap_ai.lock_summary_reader_roles(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION cap_ai.lock_summary_reader_roles(uuid) TO dxos_ai_api;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
