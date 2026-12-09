# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The assistant searches across every role the account holds, but opening an
    # original goes through cap-process, which checks one named role. This picks a
    # role the account holds that can read the source now, or NULL.
    op.execute("""
        CREATE FUNCTION cap_ai.source_read_role(actor uuid, doc uuid, ver uuid)
        RETURNS text LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
            SELECT r.role_name FROM core.user_roles r
            WHERE r.user_id=actor AND cap_ai.source_access(actor,r.role_name,doc,ver,false)
            ORDER BY r.role_name LIMIT 1
        $$;
        REVOKE ALL ON FUNCTION cap_ai.source_read_role(uuid,uuid,uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION cap_ai.source_read_role(uuid,uuid,uuid) TO dxos_ai_api;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
