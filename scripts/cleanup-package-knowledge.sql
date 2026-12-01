-- SPDX-License-Identifier: Apache-2.0
-- Copyright 2026 DX-OS Open-Core Contributors

\set ON_ERROR_STOP on
\if :{?apply}
\else
    \set apply false
\endif

BEGIN;
SET LOCAL lock_timeout = '5s';
SELECT pg_advisory_xact_lock(782634901);
SELECT pg_advisory_xact_lock(hashtext('dxos.operator.publication'));
DO $$
BEGIN
    IF (SELECT version_num FROM cap_ai.alembic_version) IS DISTINCT FROM '0014' THEN
        RAISE EXCEPTION 'Package cleanup requires the pre-cutover AI revision 0014';
    END IF;
END $$;
LOCK TABLE cap_ai.documents, cap_ai.document_versions, cap_ai.ingestion_jobs,
    cap_ai.document_chunks, cap_ai.document_grants, core.outbox_events IN SHARE ROW EXCLUSIVE MODE;

CREATE TEMP TABLE package_documents ON COMMIT DROP AS
SELECT id,app_id,source_id FROM cap_ai.documents
WHERE owner_id IS NULL AND file_id IS NULL AND source_id IS NOT NULL;
CREATE TEMP TABLE package_versions ON COMMIT DROP AS
SELECT v.id,v.document_id,v.artifact_ref FROM cap_ai.document_versions v
JOIN package_documents d ON d.id=v.document_id;
CREATE TEMP TABLE package_events ON COMMIT DROP AS
SELECT id,app_id,entity_version,delivery_status FROM core.outbox_events
WHERE event_type='knowledge.publication' AND entity_type='app_publication'
  AND entity_id='00000000-0000-0000-0000-000000000000' AND delivery_status<>'delivered';

SELECT * FROM package_documents ORDER BY id;
SELECT * FROM package_versions ORDER BY document_id,id;
SELECT * FROM package_events ORDER BY app_id,entity_version;
SELECT 'grants' AS dependent,(SELECT count(*) FROM cap_ai.document_grants g
    JOIN package_documents d ON d.id=g.document_id) AS total
UNION ALL SELECT 'jobs',(SELECT count(*) FROM cap_ai.ingestion_jobs j JOIN package_versions v ON v.id=j.version_id)
UNION ALL SELECT 'chunks',(SELECT count(*) FROM cap_ai.document_chunks c JOIN package_versions v ON v.id=c.version_id);

\if :apply
    DO $$
    BEGIN
        IF EXISTS (
            SELECT FROM cap_ai.ingestion_jobs j JOIN package_versions v ON v.id=j.version_id
            WHERE j.state='INDEXING' AND j.lease_until>clock_timestamp()
        ) OR EXISTS (
            SELECT FROM core.outbox_events o JOIN package_events e ON e.id=o.id
            WHERE o.lease_until>clock_timestamp()
        ) THEN
            RAISE EXCEPTION 'Stop old package publication and workers, then let their leases expire before cleanup';
        END IF;
    END $$;
    DELETE FROM cap_ai.document_grants g USING package_documents d WHERE g.document_id=d.id;
    DELETE FROM cap_ai.ingestion_jobs j USING package_versions v WHERE j.version_id=v.id;
    DELETE FROM cap_ai.document_chunks c USING package_versions v WHERE c.version_id=v.id;
    UPDATE cap_ai.documents d SET active_version=NULL,desired_version=NULL
    FROM package_documents p WHERE d.id=p.id;
    DELETE FROM cap_ai.document_versions v USING package_versions p WHERE v.id=p.id;
    DELETE FROM cap_ai.documents d USING package_documents p WHERE d.id=p.id;
    DELETE FROM core.outbox_events o USING package_events e WHERE o.id=e.id;
    COMMIT;
\else
    ROLLBACK;
\endif
