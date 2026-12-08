# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A model revision now reaches providers through cap_ai.model_deployments, and
    # the legacy cap_ai.models.provider_id is nullable (ON DELETE SET NULL) so an old
    # provider can be deleted after its deployment is replaced. Readiness must follow
    # the enabled deployments, not the nullable legacy column, or deleting a
    # superseded provider would silently make every indexed version unreadable.
    op.execute("""
        CREATE OR REPLACE FUNCTION cap_ai.embedding_ready(ver uuid)
        RETURNS boolean LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
            SELECT EXISTS (
                SELECT FROM cap_ai.document_versions v
                JOIN cap_ai.model_slots s
                    ON s.purpose='EMBEDDING' AND s.revision=v.indexed_embedding_revision
                JOIN cap_ai.models m ON m.revision=s.revision
                WHERE v.id=ver AND v.status='READY' AND v.chunk_count IS NOT NULL
                  AND v.index_profile=cap_ai.current_index_profile()
                  AND EXISTS (
                      SELECT FROM cap_ai.model_deployments d
                      JOIN cap_ai.model_providers p
                          ON p.id=d.provider_id AND p.enabled
                      WHERE d.revision=s.revision AND d.enabled
                  )
                  AND cap_ai.embedding_complete(ver,v.chunk_count,s.revision,m.dimension)
            )
        $$;
        REVOKE ALL ON FUNCTION cap_ai.embedding_ready(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION cap_ai.embedding_ready(uuid) TO dxos_ai_api, dxos_ai_worker;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
