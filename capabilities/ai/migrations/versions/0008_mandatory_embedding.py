# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE cap_ai.document_versions
            ADD COLUMN chunk_count int CHECK (chunk_count > 0),
            ADD COLUMN indexed_embedding_revision uuid;
        ALTER TABLE cap_ai.ingestion_jobs
            ADD COLUMN target_embedding_revision uuid,
            ADD COLUMN embedding_attempt bigint NOT NULL DEFAULT 0 CHECK (embedding_attempt >= 0);

        CREATE INDEX ready_embedding_revision
            ON cap_ai.document_versions(indexed_embedding_revision, id) WHERE status='READY';

        CREATE FUNCTION cap_ai.embedding_complete(ver uuid, expected int, rev uuid, dims int)
        RETURNS boolean LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
            SELECT COALESCE(count(*)=expected AND min(ordinal)=0 AND max(ordinal)=expected-1
                AND bool_and(embedding IS NOT NULL AND public.vector_norm(embedding)>0
                    AND model_revision=rev AND dimension=dims),
                false)
            FROM cap_ai.document_chunks WHERE version_id=ver
        $$;
        CREATE FUNCTION cap_ai.embedding_ready(ver uuid)
        RETURNS boolean LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
            SELECT EXISTS (
                SELECT FROM cap_ai.document_versions v
                JOIN cap_ai.model_slots s
                    ON s.purpose='EMBEDDING' AND s.revision=v.indexed_embedding_revision
                JOIN cap_ai.models m ON m.revision=s.revision
                JOIN cap_ai.model_providers p ON p.id=m.provider_id AND p.enabled
                WHERE v.id=ver AND v.status='READY' AND v.chunk_count IS NOT NULL
                  AND cap_ai.embedding_complete(ver,v.chunk_count,s.revision,m.dimension)
            )
        $$;
        CREATE FUNCTION cap_ai.model_operation_state(k text)
        RETURNS text LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
            SELECT state FROM cap_ai.model_operations
            WHERE operation_key=k AND purpose IN ('EMBEDDING','VLM')
        $$;
        CREATE FUNCTION cap_ai.embedding_attempt_uncertain(job uuid)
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
        REVOKE ALL ON FUNCTION cap_ai.embedding_ready(uuid),
            cap_ai.embedding_complete(uuid,int,uuid,int),
            cap_ai.model_operation_state(text),
            cap_ai.embedding_attempt_uncertain(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION cap_ai.embedding_ready(uuid),
            cap_ai.embedding_complete(uuid,int,uuid,int),
            cap_ai.embedding_attempt_uncertain(uuid) TO dxos_ai_api, dxos_ai_worker;
        GRANT EXECUTE ON FUNCTION cap_ai.model_operation_state(text) TO dxos_ai_worker;
        GRANT UPDATE (embedding, model_revision, dimension)
            ON cap_ai.document_chunks TO dxos_ai_worker;
        GRANT UPDATE (chunk_count, indexed_embedding_revision)
            ON cap_ai.document_versions TO dxos_ai_worker;
        GRANT UPDATE (status, indexed_embedding_revision)
            ON cap_ai.document_versions TO dxos_ai_api;

        UPDATE cap_ai.document_versions v SET chunk_count=c.total
        FROM (
            SELECT version_id,count(*) AS total FROM cap_ai.document_chunks
            GROUP BY version_id HAVING min(ordinal)=0 AND max(ordinal)=count(*)-1
        ) c WHERE v.id=c.version_id AND v.status='READY';

        UPDATE cap_ai.document_versions v SET indexed_embedding_revision=s.revision
        FROM cap_ai.model_slots s
        JOIN cap_ai.models m ON m.revision=s.revision
        JOIN cap_ai.model_providers p ON p.id=m.provider_id AND p.enabled
        WHERE s.purpose='EMBEDDING' AND v.status='READY' AND v.chunk_count IS NOT NULL
          AND cap_ai.embedding_complete(v.id,v.chunk_count,s.revision,m.dimension);

        WITH queued AS (
            UPDATE cap_ai.ingestion_jobs j SET state='PENDING',attempts=0,publish_attempts=0,
                next_dispatch_at=clock_timestamp(),dispatched_at=NULL,error_code=NULL,
                lease_token=NULL,lease_until=NULL,delegation_hash=NULL
            FROM cap_ai.document_versions v
            JOIN cap_ai.documents d ON d.desired_version=v.id
            WHERE j.version_id=v.id AND j.state='READY' AND v.status='READY'
              AND v.indexed_embedding_revision IS NULL AND cap_ai.source_current(d.id,v.id)
            RETURNING j.version_id
        )
        UPDATE cap_ai.document_versions SET status='PENDING'
        WHERE id IN (SELECT version_id FROM queued);
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
