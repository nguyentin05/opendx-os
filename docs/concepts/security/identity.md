---
title: Identity
description: How Keycloak authenticates people and services, and how the platform turns a token into a known, active caller.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Identity

Keycloak is the only authenticator. It owns accounts, passwords, sign-in, and the
role assignments, and issues access tokens for the realm `dxos`. A token proves
who the caller is and names the client roles of `dxos-runtime` it holds; the
platform mirrors the person into `core.users` and the assignments into
`core.user_roles`, and refuses an account that is disabled there. Keycloak holds
the role names as client roles, but the platform owns their definitions in
`core.roles` ([ADR 0017](../../adr/0017-keycloak-holds-roles.md)).

## Sign-in and the first request

```mermaid
sequenceDiagram
    participant U as Browser (Workspace UI)
    participant KC as Keycloak (realm dxos)
    participant G as APISIX
    participant Z as dxos-identity
    participant DB as core.users, core.user_roles
    U->>KC: authorization code flow with PKCE (client dxos-portal)
    KC-->>U: access token (sub, email, name, aud dxos-runtime, resource_access['dxos-runtime'].roles)
    U->>G: GET /api/auth/me, Bearer token
    G->>Z: forward
    Z->>Z: verify signature, issuer, audience, expiry
    Z->>DB: mirror identity (insert, or update email and name)
    DB-->>Z: status ACTIVE
    Z->>DB: read roles held
    Z-->>U: identity and held roles
```

## Clients in the realm

| Client | Kind | Used by |
| --- | --- | --- |
| `dxos-portal` | Public, authorization code with PKCE (`S256`); password grants disabled | The Workspace UI, for people |
| `dxos-rag-worker`, `dxos-file-service` | Confidential, client credentials | Knowledge services; each acts as a fixed service identity that holds no business role |
| `dxos-identity-admin` | Confidential, service account with `view-users`, `manage-users`, `query-clients` and `view-clients` | `dxos-identity`, to create, edit, disable and reset accounts and to read the realm's people and role assignments for the mirror; its secret is `KEYCLOAK_IDENTITY_SECRET` |
| `dxos-runtime` | Bearer-only, every flow off | Owns the platform's role names as client roles, so a token carries the roles its holder was granted (ADR 0017). Its role `role_member` is in the realm's `default-roles-dxos` and grants nothing |
| `dxos-operator-keycloak` | Confidential, service account with `manage-clients`, `query-clients` and `view-clients` | The operator, which keeps the role definitions as client roles of `dxos-runtime`; its secret is `KEYCLOAK_OPERATOR_SECRET` |

Every token the platform accepts carries the audience `dxos-runtime`. The realm
does not allow self-registration and protects accounts against repeated wrong
passwords. The shipped realm issues access tokens that live five minutes.

## What a service checks in a token

Each service that accepts a token verifies it locally against the realm's
published signing keys:

- the signature is RS256 with a key the realm lists;
- the issuer is the configured realm and the audience includes `dxos-runtime`;
- the token is within its validity time;
- the subject is a UUID.

The verified token yields a principal: the subject, the email, the display name,
whether Keycloak verified the email, and the roles of `dxos-runtime` the caller
holds. Hasura uses the same token: `claims_map` reads `x-hasura-allowed-roles`
from `resource_access['dxos-runtime'].roles` and the user id from `sub`, and the
default role is `role_member`, which carries no permissions. A failed check
answers `401`.

## The mirror in `core.users`

`core.users` is a one-way mirror of Keycloak identity. Its `id` is the token
subject. `dxos-identity` inserts the row on a person's first request and updates
the email and display name when the token shows a change. Records and audit rows
refer to this `id`, so a person keeps one identity across applications.

With the `dxos-identity-admin` client (`view-users`), `dxos-identity` also reads
the realm's people every `ACCOUNT_SYNC_INTERVAL` (default 5 minutes):

- people appear before their first sign-in, so an operator can give them roles
  and a department in advance;
- an account disabled or deleted in Keycloak becomes `DISABLED`, and one enabled
  again becomes `ACTIVE`. Each status change is an audit row in the `core`
  chain, recorded with the acting role `identity_provider`;
- a row is never deleted, because records and audit rows refer to it.

`core.user_roles` is the matching mirror of assignments: Keycloak holds each as
a client role of `dxos-runtime`, and `dxos-identity` rewrites the table to match on
the same sync. Granting and revoking through the Workspace writes Keycloak first,
then the mirror. A change made directly in Keycloak reaches the mirror at the
next sync.

Every service refuses a `DISABLED` account, whatever its token says. Hasura's
generated permissions require an `ACTIVE` row, so a disabled account loses data
access at once. Capability services read the mirror but never write it, so a
person is known to them once `dxos-identity` has seen one request from them,
which the UI's `/api/auth/me` call at sign-in provides.

## Identity the client cannot claim

- The gateway removes `X-Hasura-User-Id` and `X-Hasura-Admin-Secret` from every
  client request. Hasura takes the user id from the verified token itself.
- Database triggers set the creator of a record and its department from that
  verified identity, never from the request body.
- The uploader of a [file](../building-blocks/files.md) is the verified caller,
  and an attachment may point only at a file that caller uploaded.
- A person's department comes from `cap_hr.staff`, maintained in the platform;
  Keycloak attributes do not decide it.

## Service identities

The workflow engine is a service, not a person. It has no Keycloak login: it
presents the workflow service credential to cap-process's effect endpoints,
which the gateway does not route, and acts as the platform account that holds
`role_workflow`. The platform schema seeds that account and the knowledge service
accounts with addresses under `dxos.internal`, and the directory sync never
changes their status.

## The first operator

A new installation has nobody who may grant roles. The account named by
`BOOTSTRAP_OPERATOR_EMAIL` becomes the platform operator on its first sign-in,
once, while nobody holds `role_operator`. The token must carry
`email_verified: true`. The grant is an audit row (`BOOTSTRAP_OPERATOR`) in the
`core` chain.

## Example: procurement

The account `an.nguyen` is created in Keycloak, as `scripts/seed-demo.py` does
for the demo, or by the operator through **Người dùng & quyền**. He appears in the
operator's user list within minutes. The operator `quan.tri` grants him
`role_procurement_requester`, which maps the client role in Keycloak, and, as HR
administrator, places him in Phòng Kinh doanh, both before he signs in. On his
first sign-in, the token carries the role, and the UI calls
`/api/auth/me`; he sees the procurement application and can create requests,
which the database stamps with his subject and department. When he leaves and
his account is disabled in Keycloak, the next sync marks him `DISABLED`, and the
`ACTIVE` check in every permission stops his data access at once. His requests
and audit rows keep his identity.

## What guarantees you get

- The platform accepts only tokens signed by the realm for the audience
  `dxos-runtime`.
- A token never grants a role by itself: the platform confirms every role against
  `core.user_roles`, and a disabled account is refused even with a valid token.
- The user id that Hasura and the database see comes from the verified token.
- Accounts are never deleted from the platform, so history keeps its actors.

## Limits

- Platform operators create, edit, disable and reset accounts from the Workspace,
  through Keycloak's admin API ([Manage people](../../tasks/operate/manage-people.md)).
  Without `KEYCLOAK_IDENTITY_SECRET`, people are managed in Keycloak or in the
  directory that Keycloak federates.
- Without `KEYCLOAK_IDENTITY_SECRET`, a person is known only after their first
  sign-in, and an account disabled in Keycloak stops working when its current
  access token expires.
- With the identity client, a status change reaches the platform at the next
  sync.
- A newly granted role reaches GraphQL only in the next access token, at most one
  token lifetime (5 minutes) later, or at once with **Làm mới quyền**. A revoked
  role stops data access immediately.

## Related

- [Security model](index.md), [Authorization](authorization.md), and
  [Audit](audit.md)
- [Identity, roles, and scope](../../reference/data-contracts/identity-and-roles.md)
- [Runtime rules: identity, roles, and commands](../../reference/runtime-rules.md#identity-roles-and-commands)
- [Shared tables](../../reference/data-contracts/shared-tables.md)
- [Users and roles](../../tasks/administer/users-and-roles.md)
- [Integrate the UI: sign in](../../tasks/develop/integrate-the-ui.md#1-sign-in)
- [ADR 0017](../../adr/0017-keycloak-holds-roles.md)
