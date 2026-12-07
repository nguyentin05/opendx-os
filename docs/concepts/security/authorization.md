---
title: Authorization
description: "How the platform decides what a caller may read and change: roles held now, scopes, columns, command checks and gateway limits."
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Authorization

The platform authorizes every request itself. The caller names one role to act
as; the platform accepts it only if the token names it and `core.user_roles`
grants it now. The permissions of that role, generated from the application's
manifest, then decide which rows and columns the caller sees and which changes
and commands they may make. Hasura enforces this for reads and edits; cap-process
checks it again for every command; database triggers stamp what no role may set.

## Roles and who holds them

Every role has exactly one owner in `core.roles`: an application, a capability,
or the platform. Role names start with `role_`.

| Owner | Examples | Granted for |
| --- | --- | --- |
| Platform | `role_operator`, `role_auditor`, `role_workflow` | Operating the installation; `role_workflow` belongs only to the workflow service account |
| Capability | `role_hr_admin` (cap-hr) | Maintaining departments and staff |
| Application | `role_procurement_requester`, `role_procurement_manager`, `role_procurement_finance` | Work inside that one application |

`core.user_roles` is the mirror of who holds which role: Keycloak is the source,
as the client roles of `dxos-runtime`, and `dxos-identity` keeps the table equal
to it. A role is in force only while its owner is: a role of an application that
is not `Ready`, or of a disabled capability, grants nothing. An application role
grants nothing outside its application, whatever its name suggests.

Platform operators grant and revoke roles through `dxos-identity`, which maps the
client role in Keycloak first and then writes the mirror; each change writes its
audit row. An operator cannot revoke their own `role_operator`, and
`role_workflow` is never given to a person.

## Choosing the acting role

A person may hold several roles. Each request acts as one of them, named in the
`X-Hasura-Role` header. GraphQL requires it: without it, Hasura acts as
`role_member`, which reads nothing. Commands, files and AI let a caller who holds
exactly one role omit it. The platform refuses a role the caller does not hold,
and GraphQL also one that the token does not name; the UI's
role switcher changes which role it sends. The audit row of a change records the
role the caller acted as.

## The decision for one GraphQL request

```mermaid
sequenceDiagram
    participant C as Client
    participant G as APISIX
    participant H as Hasura
    participant DB as PostgreSQL
    C->>G: POST /v1/graphql, Bearer token, X-Hasura-Role role_procurement_manager
    G->>G: rate limit, size limits, remove X-Hasura-User-Id
    G->>H: forward
    H->>H: verify token (Keycloak JWKS), read x-hasura-allowed-roles
    H->>DB: permission of that role: role in core.user_roles, account ACTIVE, columns, filter
    DB-->>H: only rows the filter admits
    H-->>C: data
```

Hasura fails closed: an invalid or expired token, a role the token does not
name, or a revoked role returns no data. Revoking a role or disabling the
account stops data access on the next request, because every generated permission
checks `core.user_roles` and `core.users`. An open subscription keeps serving
until its token expires; Hasura closes it at expiry, and the client authorizes
again with a fresh token.

## Scopes

An application declares, for each role and table, which records the role may
read and edit:

| Scope | Admits | Row filter Hasura applies |
| --- | --- | --- |
| `own` | Records the caller created | `created_by` equals the caller |
| `department` | Records of the caller's department; requires cap-hr | The record's department has the caller among its staff in `cap_hr.staff` |
| `organization` | Every record of the table | None |

An optional `recordFilter` narrows the scope with conditions on the record's
columns, such as `status` not `DRAFT`, or `created_by` not the caller. A process
table's update permission also admits only records in an editable state. Child
rows, such as the lines of a request, follow their parent: a role reads a line
when it may read the parent, and changes it when it may edit the parent.

The scope is evaluated against data the server owns. Triggers stamp
`created_by` and `org_unit_id`, and the values never change; the server reads
the caller's department from `cap_hr.staff` for each request. Each person has one
department.

Shared tables are narrowed too. Through `sharedAccess` an application's roles
read only that application's rows of app-labelled tables. A role sees a work item
when it may see the record the item was opened for, and a
[file](../building-blocks/files.md) when its user uploaded it or it is attached
to a record the role may read.

## Columns

Each rule lists the columns it exposes or accepts. A role reads only the columns
of its select rule, inserts only the columns of its insert rule, and edits only
the columns of its update rule. No role can write the system columns (`id`,
`created_by`, `org_unit_id`, `status`, `version`, `created_at`, `updated_at`);
the manifest validator refuses such a rule. Aggregate
queries are not granted. A relationship to another table is generated only when
that table is readable.

## Commands

cap-process resolves the acting role the same way, reading `core.user_roles`
itself; it never asks the client which roles it holds. For a command, it then
checks, in order:

1. the command allows the acting role (`403` otherwise);
2. the role may read the record, under its scope and record filter (`404`
   otherwise, so the record's existence is not revealed);
3. the record satisfies the command's own record filter (`403`);
4. the payload holds only declared columns with valid values (`400`);
5. the version and state match (`409`);
6. every attachment the command requires is `CLEAN` (`422`).

cap-process checks a retried command against current access again before it
returns the stored answer. Record history uses the same read check and hides the
actor and status when the role's select rule does not expose those columns.

## Other services

- cap-hr: reads of departments and staff are open to signed-in users; changes
  require `role_hr_admin` and go through audited database functions.
- cap-ai: every request names its acting role, which cap-ai checks in the
  database on that request. Model administration requires acting as `role_operator`.
- `dxos-identity`: listing accounts and granting or revoking roles require
  `role_operator`; creating, editing, disabling and resetting accounts also
  requires `role_operator` and the `dxos-identity-admin` Keycloak client.

## When changes take effect

| Change | Takes effect |
| --- | --- |
| Role granted through `dxos-identity` | cap-process and cap-hr: within `ROLE_CACHE_TTL` (default 5 seconds, at most 1 minute); cap-ai: the next request. GraphQL and `/api/auth/*`: at the next token refresh, at most 5 minutes later, or at once with **Làm mới quyền**, which forces a refresh |
| Role revoked through `dxos-identity` | At once, on the next request: Hasura's generated permissions and cap-process, cap-hr and cap-ai all re-check `core.user_roles` |
| Open GraphQL subscription after a revoke or a grant | No new rows once its token expires (5 minutes); the client reconnects with a fresh token |
| Application leaves `Ready` or a capability is disabled | Its roles stop applying within the same cache time |
| Person moved to another department | The next request; their earlier records stay with the old department |
| Account disabled in Keycloak | At once; every generated permission requires an `ACTIVE` row in `core.users`. See [Identity](identity.md#the-mirror-in-coreusers) |

## Database grants

Hasura and cap-process connect with their own database roles, never as a
superuser. On an application's tables only these two may write, and the Operator
grants exactly the privileges its plan declares. Drift repair revokes any other
privilege on those tables and drops any Hasura permission the plan does not
declare. Database grants are a second boundary; Hasura's metadata and
cap-process enforce the permissions above.

## The gateway

APISIX is the entry point clients use for the API. It:

- routes only `/v1/graphql`, `/api/auth/*`, `/api/cap/{process,hr,ai}/*`, and
  the `dxos` realm, and answers workflow effect routes with `404` without
  forwarding them;
- removes `X-Hasura-Admin-Secret` and `X-Hasura-User-Id` from client requests;
- limits GraphQL requests in size and in selection sets, and refuses batched
  bodies;
- rate-limits each route per client address and answers `429` above the limit.

The client address is the connecting address. Only when that address is in the
trusted proxy range `APISIX_TRUSTED_PROXY` does the gateway take the address the
proxy appended to `X-Forwarded-For`. The limits protect the services from
runaway clients; they are not per-user quotas. The numbers are in
[gateway limits and timeouts](../../tasks/operate/install-compose.md#gateway-limits-and-timeouts).

## Example: procurement

| Role | Reads requests | Edits | Commands |
| --- | --- | --- | --- |
| Requester | `own` | Own drafts | `submit`, `cancel` |
| Manager | `department`, not `DRAFT` | None | `approve` (not on requests he created), `reject` |
| Finance | `organization`, not `DRAFT` | None | `approve_budget` (not on requests they created), `reject` |

The demo data (`scripts/seed-demo.py`) shows each rule. `cuong.le`, manager of
Phòng Kinh doanh, lists requests as `role_procurement_manager`. The role is in his
token, and Hasura returns submitted requests whose department has him among its
staff; drafts and other departments' requests are not returned at all.
`dung.pham`, manager of Phòng Kỹ
thuật, tries to approve a request of Phòng Kinh doanh by its id: cap-process
answers `404`, because the record is outside his scope. `cuong.le` also holds
the requester role and submitted a request of his own; when he tries to approve
it, the `approve` command's record filter (`created_by` must not be the caller)
answers `403`. Only another manager of Phòng Kinh doanh could approve it. When
`cuong.le` approves a request of `an.nguyen` instead, the audit row records him
and `role_procurement_manager`, and `giang.vo` of Phòng Tài chính then approves
the budget as `role_procurement_finance`.

## What guarantees you get

- The acting role is one the caller holds at request time; tokens, headers, and
  bodies cannot add one.
- GraphQL and commands apply the same scopes and record filters.
- A record outside the role's scope is not returned and answers `404` to
  commands and history.
- No role can write identity, ownership, department, state, or version columns.
- A revoked role stops data access at once; a newly granted role reaches GraphQL
  at the next token refresh, at most five minutes later or at once with
  **Làm mới quyền**.

## Limits

- Three scopes exist. A department scope covers exactly one department, not the
  departments below it in the tree.
- Record filters compare columns of one record. They cannot require different
  people to take two steps of a process. In procurement, one person
  holding both the manager and finance roles may approve both steps of another
  person's request; keep those roles with different people.
- Permissions are additive per role; there are no deny rules.
- Columns are exposed or hidden whole; there is no masking of values.

## Related

- [Security model](index.md), [Identity](identity.md), and [Audit](audit.md)
- [Identity, roles, and scope](../../reference/data-contracts/identity-and-roles.md)
- [Runtime rules](../../reference/runtime-rules.md)
- [Manifest schema: access rules](../../reference/manifest/schema.md#access-rules)
  and [shared access](../../reference/manifest/schema.md#shared-access)
- [Security invariants](../../reference/security/invariants.md)
- [Users and roles](../../tasks/administer/users-and-roles.md)
- [Commands and states](../building-blocks/commands-and-states.md) and
  [Files](../building-blocks/files.md)
- [ADR 0017](../../adr/0017-keycloak-holds-roles.md)
