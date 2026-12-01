# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Additive only. No row is deleted and no existing column changes meaning, so an
    # ordinary upgrade can never remove indexed content. Derived rows written before
    # this revision keep ``index_profile IS NULL`` and stay non-searchable until an
    # operator explicitly rebuilds them (see ``knowledge.rebuild``).
    op.execute("""
        ALTER TABLE cap_ai.document_versions
            ADD COLUMN index_profile text;

        ALTER TABLE cap_ai.document_chunks
            ADD COLUMN index_text text,
            ADD COLUMN chunk_type text NOT NULL DEFAULT 'TEXT'
                CHECK (chunk_type IN ('TEXT','TABLE','FIGURE')),
            ADD COLUMN lexical_title text,
            ADD COLUMN lexical_headings text,
            ADD COLUMN lexical_body text,
            ADD COLUMN folded_title text,
            ADD COLUMN folded_headings text,
            ADD COLUMN folded_body text;

        ALTER TABLE cap_ai.document_chunks
            ADD COLUMN search_weighted tsvector GENERATED ALWAYS AS (
                setweight(to_tsvector('simple', COALESCE(lexical_title,'')), 'A') ||
                setweight(to_tsvector('simple', COALESCE(lexical_headings,'')), 'B') ||
                setweight(to_tsvector('simple', COALESCE(lexical_body,'')), 'C')
            ) STORED,
            ADD COLUMN folded_search tsvector GENERATED ALWAYS AS (
                setweight(to_tsvector('simple', COALESCE(folded_title,'')), 'A') ||
                setweight(to_tsvector('simple', COALESCE(folded_headings,'')), 'B') ||
                setweight(to_tsvector('simple', COALESCE(folded_body,'')), 'C')
            ) STORED;

        CREATE INDEX chunks_weighted ON cap_ai.document_chunks USING gin(search_weighted);
        CREATE INDEX chunks_folded ON cap_ai.document_chunks USING gin(folded_search);

        CREATE FUNCTION cap_ai.current_index_profile()
        RETURNS text LANGUAGE sql IMMUTABLE
        SET search_path = pg_catalog, pg_temp AS $$
            SELECT 'contextual-v2'::text
        $$;
        REVOKE ALL ON FUNCTION cap_ai.current_index_profile() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION cap_ai.current_index_profile()
            TO dxos_ai_api, dxos_ai_worker;

        -- Search and citation readiness now also require the current internal index
        -- profile, so an index built by an older representation is unavailable until it
        -- is rebuilt. Every previous readiness check is preserved.
        CREATE OR REPLACE FUNCTION cap_ai.embedding_ready(ver uuid)
        RETURNS boolean LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
            SELECT EXISTS (
                SELECT FROM cap_ai.document_versions v
                JOIN cap_ai.model_slots s
                    ON s.purpose='EMBEDDING' AND s.revision=v.indexed_embedding_revision
                JOIN cap_ai.models m ON m.revision=s.revision
                JOIN cap_ai.model_providers p ON p.id=m.provider_id AND p.enabled
                WHERE v.id=ver AND v.status='READY' AND v.chunk_count IS NOT NULL
                  AND v.index_profile=cap_ai.current_index_profile()
                  AND cap_ai.embedding_complete(ver,v.chunk_count,s.revision,m.dimension)
            )
        $$;
        REVOKE ALL ON FUNCTION cap_ai.embedding_ready(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION cap_ai.embedding_ready(uuid) TO dxos_ai_api, dxos_ai_worker;

        -- Staging writes the profile next to the chunk count. No new DELETE privilege is
        -- granted to a runtime role: the rebuild runs with the migration identity.
        GRANT UPDATE (index_profile) ON cap_ai.document_versions TO dxos_ai_worker;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
