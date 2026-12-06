-- SPDX-License-Identifier: Apache-2.0
-- Copyright 2026 DX-OS Open-Core Contributors

-- role_member (ADR 0016): the default role of the realm, held by every
-- signed-in person through Keycloak's default-roles-dxos. It grants nothing; it
-- exists so Hasura always has a default role that is among the caller's
-- allowed roles, and so a person holding no other role is still a known user.
INSERT INTO core.roles (name, description) VALUES
    ('role_member', 'Every signed-in person; grants nothing')
ON CONFLICT (name) DO NOTHING;
