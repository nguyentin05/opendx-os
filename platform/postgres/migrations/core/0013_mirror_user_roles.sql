-- SPDX-License-Identifier: Apache-2.0
-- Copyright 2026 DX-OS Open-Core Contributors

-- core.user_roles is a one-way mirror of Keycloak role assignments (ADR 0017):
-- dxos-identity makes a user's rows equal to the client-role mappings they hold on
-- dxos-runtime. The desired roles are restricted to roles core.roles knows, and
-- role_workflow (a platform service account) and role_member (held by everyone
-- through the realm default roles) are never touched. Each change is audited
-- with the account itself as actor and the identity provider as acting role,
-- as core.mirror_account_status does; core.audit_logs.actor_id is NOT NULL.
CREATE OR REPLACE FUNCTION core.mirror_user_roles(p_user UUID, p_roles TEXT[])
RETURNS VOID LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, public AS $$
DECLARE
    v_desired TEXT[];
    v_role TEXT;
BEGIN
    IF session_user <> 'dxos_authz' THEN
        RAISE EXCEPTION 'untrusted database connection for the role mirror';
    END IF;
    v_desired := ARRAY(
        SELECT DISTINCT r.name
          FROM unnest(coalesce(p_roles, ARRAY[]::TEXT[])) AS held(name)
          JOIN core.roles r ON r.name = held.name
         WHERE r.name NOT IN ('role_workflow', 'role_member')
         ORDER BY r.name);

    FOR v_role IN
        SELECT d.name
          FROM unnest(v_desired) AS d(name)
         WHERE NOT EXISTS (SELECT 1 FROM core.user_roles ur
                            WHERE ur.user_id = p_user AND ur.role_name = d.name)
         ORDER BY d.name
    LOOP
        INSERT INTO core.user_roles (user_id, role_name) VALUES (p_user, v_role);
        INSERT INTO core.audit_logs (actor_id, acting_role, action, entity_type, entity_id, payload)
        VALUES (p_user, 'identity_provider', 'MIRROR_GRANT', 'core.user_roles', p_user,
                jsonb_build_object('role', v_role, 'source', 'keycloak'));
    END LOOP;

    FOR v_role IN
        SELECT ur.role_name
          FROM core.user_roles ur
         WHERE ur.user_id = p_user
           AND ur.role_name NOT IN ('role_workflow', 'role_member')
           AND ur.role_name <> ALL (v_desired)
         ORDER BY ur.role_name
    LOOP
        DELETE FROM core.user_roles WHERE user_id = p_user AND role_name = v_role;
        INSERT INTO core.audit_logs (actor_id, acting_role, action, entity_type, entity_id, payload)
        VALUES (p_user, 'identity_provider', 'MIRROR_REVOKE', 'core.user_roles', p_user,
                jsonb_build_object('role', v_role, 'source', 'keycloak'));
    END LOOP;
END;
$$;
REVOKE ALL ON FUNCTION core.mirror_user_roles(UUID, TEXT[]) FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'dxos_authz') THEN
        GRANT EXECUTE ON FUNCTION core.mirror_user_roles(UUID, TEXT[]) TO dxos_authz;
    END IF;
END $$;
