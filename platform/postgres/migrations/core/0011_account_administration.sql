-- SPDX-License-Identifier: Apache-2.0
-- Copyright 2026 DX-OS Open-Core Contributors

-- Account administration writes the Keycloak mirror and its audit entry in one
-- transaction. Passwords never cross the database boundary; a reset records
-- only the operator, action and account id.
CREATE OR REPLACE FUNCTION core.administer_account(
    p_actor UUID,
    p_user UUID,
    p_action TEXT,
    p_email TEXT,
    p_display_name TEXT,
    p_enabled BOOLEAN
)
RETURNS VOID LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, public AS $$
BEGIN
    IF session_user <> 'dxos_authz' THEN
        RAISE EXCEPTION 'untrusted database connection for account administration';
    END IF;
    IF p_action NOT IN ('CREATE_ACCOUNT', 'UPDATE_ACCOUNT', 'DISABLE_ACCOUNT', 'RESET_PASSWORD') THEN
        RAISE EXCEPTION 'unsupported account administration action';
    END IF;
    IF EXISTS (SELECT 1 FROM core.users WHERE id = p_user AND lower(email) LIKE '%@dxos.internal') THEN
        RAISE EXCEPTION 'platform service accounts cannot be administered here';
    END IF;

    IF p_action <> 'RESET_PASSWORD' THEN
        IF nullif(btrim(p_email), '') IS NULL OR nullif(btrim(p_display_name), '') IS NULL OR p_enabled IS NULL THEN
            RAISE EXCEPTION 'account mirror requires email, display name and enabled status';
        END IF;
        -- A removed Keycloak account may still hold the address in the mirror.
        UPDATE core.users SET email = id::text || '@released.invalid'
         WHERE lower(email) = lower(p_email) AND id <> p_user;
        INSERT INTO core.users (id, email, display_name, status)
        VALUES (p_user, p_email, p_display_name, CASE WHEN p_enabled THEN 'ACTIVE' ELSE 'DISABLED' END)
        ON CONFLICT (id) DO UPDATE SET
            email = EXCLUDED.email,
            display_name = EXCLUDED.display_name,
            status = EXCLUDED.status;
    END IF;

    INSERT INTO core.audit_logs (actor_id, acting_role, action, entity_type, entity_id, payload)
    VALUES (p_actor, 'role_operator', p_action, 'core.users', p_user,
            jsonb_strip_nulls(jsonb_build_object('email', p_email, 'display_name', p_display_name, 'enabled', p_enabled)));
END;
$$;

REVOKE ALL ON FUNCTION core.administer_account(UUID, UUID, TEXT, TEXT, TEXT, BOOLEAN) FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'dxos_authz') THEN
        GRANT EXECUTE ON FUNCTION core.administer_account(UUID, UUID, TEXT, TEXT, TEXT, BOOLEAN) TO dxos_authz;
    END IF;
END $$;
