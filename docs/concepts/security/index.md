---
title: Security model
description: How identity, authorization, data integrity and audit fit together, and which layer enforces each.
diataxis: explanation
status: active
last_reviewed: 2026-12-02
---

# Security model

OpenDX-OS separates authentication from authorization. Keycloak says who the
caller is and which roles they hold. The platform decides, on every request,
which of those roles the caller acts as and what that role may read or change.
cap-process compares the version a command expects with the stored one. Database
triggers then stamp who made the change, raise the version, and write the audit
row in the same transaction.

## The layers of one request

```mermaid
flowchart LR
    C["Client<br/>(Workspace UI)"] -- "bearer token +<br/>X-Hasura-Role" --> G["APISIX gateway<br/>rate limits, strips<br/>identity headers"]
    G --> H["Hasura<br/>verifies token,<br/>row and column permissions"]
    G --> P["cap-process, cap-hr, cap-ai<br/>verify token, resolve role,<br/>check the request"]
    G --> Z["dxos-identity<br/>/api/auth, /api/identity,<br/>/api/registry"]
    Z -- "accounts, core.user_roles" --> DB
    H -- "core.user_roles, core.users<br/>on every permission" --> DB[("PostgreSQL<br/>triggers: owner, department,<br/>version, audit")]
    P -- "core.user_roles,<br/>checked writes" --> DB
    H & Z & P -- "signing keys" --> KC["Keycloak<br/>realm dxos"]
```

| Layer | Decides | Page |
| --- | --- | --- |
| Keycloak | Who the caller is: accounts, passwords, sign-in, tokens, and the roles held as client roles of `dxos-runtime` | [Identity](identity.md) |
| Gateway | Which routes exist, request size, rate limits per client address; removes identity headers a client must not set | [Authorization](authorization.md#the-gateway) |
| `dxos-identity` and capability services | Whether the token is valid, which role the caller acts as, and the account and role mirror | [Authorization](authorization.md) |
| Hasura and capability services | What that role may read and change: tables, columns, rows, commands | [Authorization](authorization.md) |
| PostgreSQL | Who created a record, its department, its version, and the audit row | [Ownership and versions](../data/ownership-and-versions.md), [Audit](audit.md) |

The gateway does not validate tokens. Hasura verifies them itself for GraphQL,
and cap-process, cap-hr, and cap-ai each verify them for their own routes.
cap-process and cap-hr resolve the role with the same code as before and reuse a
user's grants for up to `ROLE_CACHE_TTL` (default 5 seconds); cap-ai checks it in
the database on each request. Hasura reads the roles from the token and confirms
them against `core.user_roles` and `core.users` in every generated permission, so
a revoke or a disabled account stops data access at once.

## Identity

Keycloak is the only authenticator. Its tokens carry the caller's subject,
email, and name; the audience `dxos-runtime`; and the client roles of
`dxos-runtime` the caller holds. The platform mirrors each person into
`core.users` and each assignment into `core.user_roles`, and refuses a
`DISABLED` account. Details are in [Identity](identity.md).

## Authorization

The caller names the role they act as in `X-Hasura-Role`. The role must be one
the token names and `core.user_roles` grants now, read at most `ROLE_CACHE_TTL`
(default 5 seconds) earlier by cap-process and cap-hr. Hasura checks it in the
database on every permission. A role named in a header, token claim, or request
body is a request, never a grant
([ADR 0017](../../adr/0017-keycloak-holds-roles.md)).
A platform operator, a person who holds the platform role `role_operator`,
grants and revokes roles through `dxos-identity`, which writes the Keycloak
client role and the mirror, and each change is audited.
Hasura enforces permissions per table, operation, role, row, and column;
cap-process repeats the checks for every command. Details are in
[Authorization](authorization.md).

## Scope

One installation serves one organization. Isolation is by application and, for
applications that enable cap-hr, by department; the Operator refuses a
`department` scope in an application without cap-hr. Each application role
declares a scope per operation: `own` (records the caller created),
`department` (records of the caller's department), or `organization`. A
`recordFilter` in the role's access rule narrows that scope, for example to
records that are not `DRAFT`. The server stamps `created_by` and
`org_unit_id`; clients cannot set or change them. See
[Authorization](authorization.md#scopes) and
[identity, roles, and scope](../../reference/data-contracts/identity-and-roles.md).

## Two kinds of record filter

The same `recordFilter` syntax appears in two places, with two results:

| Declared on | Effect | Refusal |
| --- | --- | --- |
| A role's access rule | Narrows the role's scope: a record outside it is invisible | GraphQL returns no row; a command or history call answers `404`, so the record's existence is not revealed |
| A command | Restricts that one command on records the role can already see | `403`: the caller may see the record but not run this command on it |

cap-process checks them in that order: first whether the role may see the
record (`404`), then the command's own filter (`403`). Each application
declares its record filters in its manifest. The platform enforces what the
manifest declares; it has no built-in self-approval rule.

## Integrity

A state change, its version check, its audit row, its outbox event, and its
command receipt commit together. A stale `expected_version` returns `409` and
writes nothing. Details are in
[Ownership and versions](../data/ownership-and-versions.md).

## Audit

Every change to application data writes an audit row in its own transaction,
in that application's chain. Role grants and revocations, department changes,
and account status changes join a separate `core` chain. Audit rows are
append-only and hash-chained. Reads and refused requests write no audit row.
Model administration and every model call are recorded in cap-ai's own tables;
the model call ledger keeps the purpose, model revision, outcome, and token
counts, and stores no prompt or answer text. Application users see a record's history
when their role may read the record; the full log is readable only in the
database. Details are in [Audit](audit.md).

## Example: procurement

The procurement application has three business roles. A requester (`own` scope)
creates and submits her requests. A manager (`department` scope) sees submitted
requests of his department and approves them. Finance (`organization` scope)
sees requests after submission and approves the budget. A fourth role,
`role_procurement_knowledge_manager`, maintains the application's knowledge
library and has no access to requests.

When the manager opens the list, Hasura reads the token and checks that he holds
`role_procurement_manager` now, then returns only non-draft requests of his
department. A request of another department is outside his scope, so approving
it by id answers `404`. The procurement manifest declares the command filter
`created_by: {_neq: X-Hasura-User-Id}` on both `approve` and `approve_budget`,
so cap-process refuses, with `403`, a manager approving a request he created
himself, and the same for finance. The audit row of an approval records the
approver, the role he acted as, and the command.

## What guarantees you get

- The backend authorizes every request against the current role assignments;
  tokens and client headers only name a role to check.
- A record outside the caller's scope is invisible. GraphQL returns no row, and
  a command or history call answers `404`.
- The server sets identity, ownership, department, state, and version.
- Every change to application data and every role change leaves an audit row
  naming the actor and the acting role.

## Limits

- One installation serves one organization; there is no tenant isolation
  inside an installation.
- Scopes are `own`, `department`, and `organization`. A department scope covers
  one department, not the departments under it.
- A record filter compares columns of one record. It cannot require two
  different people for two steps of a process: someone who holds both the
  manager and the finance role may approve both steps of another person's
  request, so assign those roles to different people.
- Audit chains detect a changed row against a known chain head. Anchoring
  signed checkpoints outside PostgreSQL is a requirement that is not
  implemented yet.
- [Not yet implemented](../architecture/index.md#not-yet-implemented) lists
  these and the other missing parts, such as high availability.

## Related

- [Identity](identity.md), [Authorization](authorization.md), and
  [Audit](audit.md)
- [Security and acceptance](../../reference/security/index.md): invariants and
  acceptance scenarios
- [Runtime rules](../../reference/runtime-rules.md)
- [ADR 0005](../../adr/0005-department-and-application-data-model.md) and
  [ADR 0017](../../adr/0017-keycloak-holds-roles.md)
- [Users and roles](../../tasks/administer/users-and-roles.md)
- [Files](../building-blocks/files.md): quarantine, scanning, and who may read a
  file
- [Production checklist](../../tasks/operate/production-checklist.md)
