---
title: Identity, roles, and scope
description: How identity, role grants, application ownership, and scopes work.
diataxis: reference
status: active
last_reviewed: 2026-11-30
---

# Identity, roles, and scope

- One installation serves one organization. Keycloak authenticates and holds the
  role assignments: tokens carry the caller's identity (`sub`, email, name) and
  the client roles of `dxos-runtime` it holds. The role a caller acts as is named
  in `X-Hasura-Role` and accepted only when the token names it and
  `core.user_roles` grants it now
  ([ADR 0016](../../adr/0016-keycloak-holds-roles.md)). Role
  names in a body, header, or token never create permissions by themselves.
- Every role is owned by one application, one capability, or the platform
  (`core.roles`). The operator copies these names to client roles of
  `dxos-runtime` in Keycloak; `core.user_roles` is the mirror of who holds them.
  An application declares, per role and operation, a **scope**:
  `own` (records the caller created), `department` (records of the caller's
  department in `cap_hr.staff`), or `organization`, plus an optional
  `recordFilter`. Hasura permissions and cap-process commands apply the same
  scope ([how scopes are applied](../../concepts/security/authorization.md#scopes)).
- Data carries two independent labels: `app_id` (which application it belongs
  to) and, for applications using cap-hr, `org_unit_id` (which department). The
  server stamps both, and they never change.
- Triggers set `created_by` and `org_unit_id` from the session (Hasura's
  `hasura.user` or cap-process's `dxos.actor_id`), never from client input.
- Nested inserts, upserts, and relationships must not open an extra path around
  permissions. If permissions for an operation have not been designed, do not
  grant that operation.
