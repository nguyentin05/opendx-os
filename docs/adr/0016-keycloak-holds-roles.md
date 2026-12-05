---
title: Keycloak holds accounts and role assignments
description: Keycloak owns accounts and role assignments, Hasura verifies JWTs, and a Tier 2 identity service administers both.
diataxis: explanation
status: active
last_reviewed: 2026-12-05
---

# ADR 0016: Keycloak Holds Accounts and Role Assignments

- **Status:** Accepted; being implemented in phases (account administration first)
- **Date:** 2026-12-05
- **Supersedes:** [ADR 0007](0007-keycloak-authenticates-platform-authorizes.md)

## Context

ADR 0007 kept Keycloak to authentication. The platform decided every caller's
role from `core.user_roles`, through the Tier 1 service `dxos-authz`. That
design has four costs:

- **Two admin surfaces.** Administrators create accounts in the Keycloak
  console, which is Tier 1 UI, and grant roles in the Workspace.
- **A custom service on every GraphQL request.** Hasura runs in webhook mode.
  Each request may call `dxos-authz`, and when that service is down, GraphQL
  fails.
- **Mixed concerns.** One service mirrors identities, serves the UI registry,
  answers the Hasura webhook and administers roles.
- **No owner review.** ADR 0007 was accepted without one.

## Decision

1. **Keycloak owns accounts and role assignments.** Each platform role is a
   client role of a new client `dxos-runtime`. A role mapping on a user is the
   assignment. Keycloak stays headless: nobody needs its console in normal
   operation.
2. **Role definitions still come from the platform.** Manifests (through the
   operator) and capability SQL write `core.roles`, as today. The operator copies
   these names to client roles of `dxos-runtime` after each apply and on every
   periodic reconcile. It deletes `role_*` client roles that no longer exist,
   and deletes every client role that does not match `^role_`. A Keycloak outage
   does not fail an apply. The operator reports it through a condition, then
   retries.
3. **`core.user_roles` becomes a one-way mirror** of Keycloak role mappings. It
   stays because several components ask "who holds this role", which no single
   token can answer: Hasura file permissions, cap-ai SQL, and the role checks in
   cap-process, cap-hr and files.
4. **Hasura runs in JWT mode.**
   - `claims_map` reads `x-hasura-allowed-roles` from
     `$.resource_access['dxos-runtime'].roles`.
   - The default role is the new platform role `role_member`, which carries no
     permissions. Every user holds it through the realm default roles.
   - The webhook is removed.
   - Every generated permission filter of an app role also requires the role in
     `core.user_roles` and an `ACTIVE` row in `core.users`. Revocation therefore
     stops data access at once, whatever the token says.
5. **A Tier 2 service, `dxos-identity`** (evolved from `dxos-authz`),
   administers accounts and role mappings through the Keycloak Admin API.
   - It writes the mirror and `core.audit_logs` synchronously.
   - It mirrors Keycloak periodically, to pick up changes made elsewhere.
   - It serves `/api/auth/me` and the UI registry.
   - The Workspace UI has a single admin page for people.
6. **Two Keycloak credentials, separate duties.**

   | Client | Used by | realm-management roles | Purpose |
   | --- | --- | --- | --- |
   | `dxos-identity-admin` | dxos-identity | `view-users`, `manage-users`, `query-clients`, `view-clients` | Accounts and role mappings |
   | `dxos-operator-keycloak` | operator | `manage-clients`, `query-clients`, `view-clients` | Role definitions |

   Keycloak 26.0 cannot narrow `manage-clients` to one client. The operator,
   which already holds DDL rights on the platform database, is the
   better-guarded place for it.
7. **New accounts get a temporary password.** The service generates it,
   returns it to the operator once, and stores it nowhere. Keycloak forces a
   change at the first sign-in. Accounts are disabled, never deleted, because
   audit history references them.

## Consequences

- **One admin surface.** Operators never open the Keycloak console.
- **GraphQL no longer depends on a custom service.** Hasura verifies tokens
  locally.
- **Revocation of data access is immediate,** through the mirror predicate.
- **Granting is slower than before.** A newly granted role reaches Hasura and
  `/api/auth/me` only in the next access token, at most one token lifetime
  (5 minutes) later. Today it takes about 5 seconds. Commands, files and cap-ai
  accept the role at once. "Làm mới quyền" forces a token refresh.
- **Live subscriptions close when their token expires.** Measured: Hasura closes
  the socket at JWT expiry. The UI reconnects with a fresh token.
- **A client role named `admin` would make Hasura grant admin access**, and
  `claims_map` cannot filter roles. The operator's reconcile deletes such roles,
  and dxos-identity reports unhealthy while one exists.
- **The operator gains an optional Keycloak dependency.** It is off when
  `KEYCLOAK_OPERATOR_SECRET` is unset.
- **There is more code, not less.** The project gains a mirror, a role
  reconcile and a migration. The benefit is the single admin surface and the
  shorter request path, not size.

## Alternatives

- **Keep ADR 0007 and only add account administration.** This removes the
  console but keeps the webhook on every request.
- **Keep `core.user_roles` as the source and push it to Keycloak.** This gives
  two writers for one fact.
- **Realm roles instead of client roles.** App roles would mix with Keycloak's
  own roles, and creating them needs `manage-realm`.
- **One credential (`dxos-identity-admin` with `manage-clients`).** Simpler, but
  the account service could then edit every client, including the sign-in
  client.

## Evidence

The spikes ran on 2026-12-05 against Keycloak 26.0.8 and Hasura v2.45.12:

| Spike | Result |
| --- | --- |
| `claims_map` | Bracket notation and a default role work. A role that is not held is refused. |
| JWT expiry | The subscription socket closes at expiry. |
| Client role `admin` | Grants admin access. JSONPath filters are rejected. |
| `manage-users` | Cannot create client roles; that needs `manage-clients`. |
| Token size | 20 roles produce a token of about 2 KB. |
