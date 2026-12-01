# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        LOCK TABLE cap_ai.documents IN ACCESS EXCLUSIVE MODE;
        DO $$
        BEGIN
            IF EXISTS (
                SELECT FROM cap_ai.documents WHERE source_id IS NOT NULL OR file_id IS NULL
            ) THEN
                RAISE EXCEPTION 'Legacy package knowledge remains'
                    USING HINT='Preview and explicitly run the scoped cleanup before upgrading';
            END IF;
        END $$;

        ALTER TABLE cap_ai.documents
            DROP COLUMN source_id,
            ALTER COLUMN file_id SET NOT NULL,
            ADD UNIQUE (file_id),
            ADD COLUMN access_mode text,
            ADD COLUMN allowed_roles text[],
            ADD COLUMN access_epoch uuid,
            ADD CONSTRAINT documents_access_check CHECK (
                (owner_id IS NOT NULL AND access_mode IS NULL
                    AND allowed_roles IS NULL AND access_epoch IS NULL)
                OR (owner_id IS NULL AND access_mode IS NOT NULL
                    AND access_mode IN ('ROLE','RESTRICTED')
                    AND allowed_roles IS NOT NULL AND cardinality(allowed_roles) BETWEEN 1 AND 64
                    AND access_epoch IS NOT NULL)
            );
        ALTER TABLE cap_ai.document_versions
            DROP COLUMN publication_generation,
            DROP COLUMN incarnation,
            DROP COLUMN authority_generation,
            DROP COLUMN declaration_hash,
            DROP COLUMN artifact_ref;

        CREATE FUNCTION cap_ai.application_policy(app text)
        RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
            SELECT policy.value || jsonb_build_object('generation',a.publication_generation)
            FROM core.apps a
            CROSS JOIN LATERAL (
                SELECT cap_ai.ready_app(app) #> '{knowledge,application}'
            ) policy(value)
            WHERE a.app_id=app AND a.publication_generation>0
              AND a.spec #> '{knowledge,version}'='1'::jsonb
              AND NOT EXISTS (
                  SELECT FROM (VALUES (policy.value->'allowedRoles'),
                                      (policy.value->'manageRoles')) lists(roles)
                  WHERE CASE WHEN jsonb_typeof(roles)='array' THEN
                      jsonb_array_length(roles)=0 OR jsonb_array_length(roles)<>(
                          SELECT count(*) FROM core.roles r WHERE r.app_id=app AND roles ? r.name
                      )
                  ELSE true END
              )
              AND EXISTS (
                  SELECT FROM core.app_capabilities ac JOIN core.capabilities c USING (cap_id)
                  WHERE ac.app_id=app AND c.cap_id='cap-process' AND c.enabled
              )
        $$;

        CREATE FUNCTION cap_ai.app_knowledge_role(
            member uuid, app text, selected text, manage boolean
        )
        RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
            SELECT EXISTS (
                SELECT FROM core.roles r
                WHERE r.name=selected AND r.app_id=app AND cap_ai.holds_role(member,selected,false)
                  AND cap_ai.application_policy(app)->(
                      CASE WHEN manage THEN 'manageRoles' ELSE 'allowedRoles' END
                  ) ? selected
            )
        $$;

        CREATE FUNCTION cap_ai.app_knowledge_file(member uuid, role text, file uuid)
        RETURNS TABLE (id uuid, app_id text, file_name text, sha256 text, size_bytes bigint,
            mime_type text, scan_status text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            SELECT f.id,f.app_id,f.file_name,f.sha256_hash,f.size_bytes,f.mime_type,f.scan_status
            FROM core.files f
            WHERE f.id=file AND f.uploaded_by=member AND f.read_policy='APP_KNOWLEDGE'
              AND cap_ai.app_knowledge_role(member,f.app_id,role,true)
        $$;

        CREATE FUNCTION cap_ai.enforce_document_access()
        RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            normalized text[];
            policy jsonb;
        BEGIN
            IF NEW.owner_id IS NOT NULL THEN
                RETURN NEW;
            END IF;

            SELECT ARRAY(SELECT DISTINCT r FROM unnest(NEW.allowed_roles) r ORDER BY r)
                INTO normalized;
            policy := cap_ai.application_policy(NEW.app_id);
            IF cardinality(NEW.allowed_roles) IS DISTINCT FROM cardinality(normalized)
               OR cardinality(normalized) NOT BETWEEN 1 AND 64
               OR array_position(normalized,NULL) IS NOT NULL
               OR policy IS NULL
               OR NOT ((policy->'allowedRoles') ?& normalized)
               OR EXISTS (
                    SELECT FROM unnest(normalized) r
                    WHERE NOT EXISTS (
                        SELECT FROM core.roles c WHERE c.name=r AND c.app_id=NEW.app_id
                    )
               ) THEN
                RAISE EXCEPTION 'Invalid application knowledge roles'
                    USING ERRCODE='check_violation';
            END IF;
            IF TG_OP='INSERT' AND NOT EXISTS (
                SELECT FROM core.files f
                WHERE f.id=NEW.file_id AND f.app_id=NEW.app_id AND f.read_policy='APP_KNOWLEDGE'
            ) THEN
                RAISE EXCEPTION 'Invalid application knowledge file'
                    USING ERRCODE='check_violation';
            END IF;
            NEW.allowed_roles := normalized;
            IF TG_OP='INSERT' OR (NEW.access_mode, NEW.allowed_roles)
                    IS DISTINCT FROM (OLD.access_mode, OLD.allowed_roles) THEN
                NEW.access_epoch := gen_random_uuid();
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER enforce_document_access
        BEFORE INSERT OR UPDATE OF access_mode,allowed_roles ON cap_ai.documents
        FOR EACH ROW EXECUTE FUNCTION cap_ai.enforce_document_access();

        CREATE OR REPLACE FUNCTION cap_ai.source_current(document uuid, version uuid)
        RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
            SELECT EXISTS (
                SELECT FROM cap_ai.documents d
                JOIN cap_ai.document_versions v ON v.document_id=d.id
                JOIN core.files f ON f.id=d.file_id AND f.app_id=d.app_id AND f.sha256_hash=v.sha256
                    AND f.size_bytes=v.size_bytes AND f.mime_type=v.media_type
                    AND f.scan_status='CLEAN'
                WHERE d.id=document AND v.id=version AND d.deleted_at IS NULL AND (
                    (d.owner_id IS NOT NULL AND f.read_policy='OWNER_ONLY'
                        AND f.uploaded_by=d.owner_id
                        AND cap_ai.personal_role(d.owner_id,d.app_id,NULL))
                    OR (d.owner_id IS NULL AND f.read_policy='APP_KNOWLEDGE'
                        AND cap_ai.application_policy(d.app_id) IS NOT NULL)
                )
            )
        $$;

        CREATE OR REPLACE FUNCTION cap_ai.source_access(
            actor uuid, role text, document uuid, version uuid, manage boolean
        ) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
            SELECT EXISTS (
                SELECT FROM cap_ai.documents d
                WHERE d.id=document AND manage IS NOT NULL
                  AND cap_ai.source_current(d.id,version)
                  AND (
                    (d.owner_id=actor AND NOT manage AND cap_ai.holds_role(actor,role,false))
                    OR (d.owner_id IS NULL
                        AND cap_ai.app_knowledge_role(actor,d.app_id,role,manage) AND (
                        manage OR (role=ANY(d.allowed_roles) AND (
                            d.access_mode='ROLE'
                            OR (d.access_mode='RESTRICTED' AND EXISTS (
                                SELECT FROM cap_ai.document_grants g
                                JOIN core.apps a ON a.app_id=d.app_id
                                WHERE g.document_id=d.id AND g.user_id=actor
                                  AND g.incarnation=d.access_epoch
                                  AND g.authority_generation=a.publication_generation
                            ))
                        ))
                    ))
                  )
            )
        $$;

        CREATE OR REPLACE FUNCTION cap_ai.grant_eligible(document uuid, member uuid)
        RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
            SELECT EXISTS (
                SELECT FROM cap_ai.documents d
                JOIN core.user_roles ur ON ur.user_id=member AND ur.role_name=ANY(d.allowed_roles)
                WHERE d.id=document AND d.owner_id IS NULL AND d.access_mode='RESTRICTED'
                  AND cap_ai.source_current(d.id,d.desired_version)
                  AND cap_ai.app_knowledge_role(member,d.app_id,ur.role_name,false)
            )
        $$;

        CREATE FUNCTION cap_ai.source_uploader(document uuid, version uuid)
        RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
            SELECT f.uploaded_by FROM cap_ai.documents d JOIN core.files f ON f.id=d.file_id
            WHERE d.id=document AND cap_ai.source_current(d.id,version)
        $$;
        REVOKE ALL ON FUNCTION cap_ai.source_uploader(uuid,uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION cap_ai.source_uploader(uuid,uuid) TO dxos_ai_api;

        DROP FUNCTION cap_ai.publication(text,bigint,text);
        DROP FUNCTION cap_ai.package_source(text,text);
        REVOKE ALL ON FUNCTION cap_ai.application_policy(text),
            cap_ai.app_knowledge_role(uuid,text,text,boolean),
            cap_ai.app_knowledge_file(uuid,text,uuid),
            cap_ai.enforce_document_access() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION cap_ai.application_policy(text),
            cap_ai.app_knowledge_role(uuid,text,text,boolean),
            cap_ai.app_knowledge_file(uuid,text,uuid) TO dxos_ai_api;
        GRANT UPDATE (access_mode,allowed_roles) ON cap_ai.documents TO dxos_ai_api;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
