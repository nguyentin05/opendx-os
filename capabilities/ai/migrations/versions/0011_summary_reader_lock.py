# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION cap_ai.lock_summary_reader_roles(
            actor uuid, selected_role text, sources jsonb
        ) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE roles text[];
        BEGIN
            roles := ARRAY(
                SELECT r.role_name FROM core.user_roles r WHERE r.user_id=actor
                ORDER BY r.role_name FOR SHARE
            );
            RETURN (selected_role IS NULL OR selected_role=ANY(roles)) AND NOT EXISTS (
                SELECT FROM jsonb_to_recordset(sources) AS ref(document_id uuid,version_id uuid)
                WHERE NOT EXISTS (
                    SELECT FROM cap_ai.documents d WHERE d.id=ref.document_id
                      AND d.active_version=ref.version_id
                      AND cap_ai.embedding_ready(d.active_version)
                      AND EXISTS (
                          SELECT FROM unnest(roles) AS reader(role_name)
                          WHERE cap_ai.can_search_source(
                              actor,reader.role_name,d.id,d.active_version
                          )
                            -- Personal reads also need a locked library role.
                            AND CASE WHEN d.owner_id IS NOT NULL THEN
                                cap_ai.personal_role(actor,d.app_id,reader.role_name)
                            ELSE selected_role IS NULL OR selected_role=reader.role_name END
                      )
                )
            );
        END
        $$;
        REVOKE ALL ON FUNCTION cap_ai.lock_summary_reader_roles(uuid,text,jsonb) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION cap_ai.lock_summary_reader_roles(uuid,text,jsonb) TO dxos_ai_api;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
