---
title: Identity
description: How Keycloak authenticates people and services, and how the platform turns a token into a known, active caller.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Identity

Keycloak is the only authenticator. It owns accounts, passwords, and sign-in, and
issues access tokens for the realm `dxos`. A token proves who the caller is and
nothing more: it carries no application roles. The platform checks the token on
every request, mirrors the person into `core.users`, and refuses an account that
is disabled there. The platform decides roles and departments, never
Keycloak ([ADR 0007](../../adr/0007-keycloak-authenticates-platform-authorizes.md)).

## Sign-in and the first request

```mermaid
sequenceDiagram
    participant U as Browser (Workspace UI)
    participant KC as Keycloak (realm dxos)
    participant G as APISIX
    participant Z as dxos-authz
    participant DB as core.users, core.user_roles
    U->>KC: authorization code flow with PKCE (client dxos-portal)
    KC-->>U: access token (sub, email, name, aud dxos-runtime)
    U->>G: GET /api/auth/me, Bearer token
    G->>Z: forward
    Z->>Z: verify signature, issuer, audience, expiry
    Z->>DB: mirror identity (insert, or update email and name)
    DB-->>Z: status ACTIVE
    Z->>DB: read roles in force
    Z-->>U: identity and held roles
```

## Clients in the realm

| Client | Kind | Used by |
| --- | --- | --- |
| `dxos-portal` | Public, authorization code with PKCE (`S256`); password grants disabled | The Workspace UI, for people |
| `dxos-rag-worker`, `dxos-file-service` | Confidential, client credentials | Knowledge services; each acts as a fixed service identity that holds no business role |
| `dxos-directory` | Confidential, read-only (`view-users`) | `dxos-authz`, to list the realm's people; created only when `KEYCLOAK_DIRECTORY_SECRET` is set |
| `dxos-identity-admin` | Confidential, `view-users`, `manage-users`, `query-clients` and `view-clients` | `dxos-authz`, to create, edit, disable and reset accounts; created only when `KEYCLOAK_IDENTITY_SECRET` is set |
| `dxos-runtime` | Bearer-only, every flow off | Owns the platform's role names as client roles, so a token carries the roles its holder was granted (ADR 0016). Its role `role_member` is in the realm's `default-roles-dxos` and grants nothing |
| `dxos-operator-keycloak` | Confidential, `manage-clients`, `query-clients` and `view-clients` | The operator, which keeps the role definitions as client roles of `dxos-runtime`; created only when `KEYCLOAK_OPERATOR_SECRET` is set |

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
and whether Keycloak verified the email. A failed check answers `401`.

## The mirror in `core.users`

`core.users` is a one-way mirror of Keycloak identity. Its `id` is the token
subject. `dxos-authz` inserts the row on a person's first request and updates
the email and display name when the token shows a change. Records and audit rows
refer to this `id`, so a person keeps one identity across applications.

With the `dxos-directory` client configured, `dxos-authz` also reads the realm's
people every `ACCOUNT_SYNC_INTERVAL` (default 5 minutes):

- people appear before their first sign-in, so an operator can give them roles
  and a department in advance;
- an account disabled or deleted in Keycloak becomes `DISABLED`, and one enabled
  again becomes `ACTIVE`. Each status change is an audit row in the `core`
  chain, recorded with the acting role `identity_provider`;
- a row is never deleted, because records and audit rows refer to it.

Every service refuses a `DISABLED` account, whatever its token says.
Capability services read the mirror but never write it, so a person is known to
them once `dxos-authz` has seen one request from them, which the UI's
`/api/auth/me` call at sign-in provides.

## Identity the client cannot claim

- The gateway removes `X-Hasura-User-Id` and `X-Hasura-Admin-Secret` from every
  client request. Hasura receives the user id only from `dxos-authz`, which takes
  it from the verified token.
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
for the demo. With the directory client set, he appears in the operator's user
list within minutes. The operator `quan.tri` grants him
`role_procurement_requester` and, as HR administrator, places him in Phòng Kinh
doanh, both before he signs in. On his first sign-in, the UI calls
`/api/auth/me`; he sees the procurement application and can create requests,
which the database stamps with his subject and department. When he leaves and
his account is disabled in Keycloak, the next sync marks him `DISABLED`. His
requests and audit rows keep his identity.

## What guarantees you get

- The platform accepts only tokens signed by the realm for the audience
  `dxos-runtime`.
- A token never grants a role, and a disabled account is refused even with a
  valid token.
- The user id that Hasura and the database see comes from the verified token.
- Accounts are never deleted from the platform, so history keeps its actors.

## Limits

- Platform operators create, edit, disable and reset accounts from the Workspace,
  through Keycloak's admin API ([Manage people](../../tasks/operate/manage-people.md)).
  Without `KEYCLOAK_IDENTITY_SECRET`, people are managed in Keycloak or in the
  directory that Keycloak federates.
- Without the `dxos-directory` client, a person is known only after their first
  sign-in, and an account disabled in Keycloak stops working when its current
  access token expires.
- With the directory client, a status change reaches the platform at the next
  sync.

## Related

- [Security model](index.md), [Authorization](authorization.md), and
  [Audit](audit.md)
- [Identity, roles, and scope](../../reference/data-contracts/identity-and-roles.md)
- [Runtime rules: identity, roles, and commands](../../reference/runtime-rules.md#identity-roles-and-commands)
- [Shared tables](../../reference/data-contracts/shared-tables.md)
- [Users and roles](../../tasks/administer/users-and-roles.md)
- [Integrate the UI: sign in](../../tasks/develop/integrate-the-ui.md#1-sign-in)
- [ADR 0007](../../adr/0007-keycloak-authenticates-platform-authorizes.md)
