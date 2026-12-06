---
title: Architecture
description: "How the platform is layered: tier boundaries, the control plane, and the runtime request path."
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Architecture

OpenDX-OS separates shared infrastructure, reusable capabilities, and declared
applications into three tiers. The control plane that installs applications
stays outside the request path.

| Page | Covers |
| --- | --- |
| [Three tiers](tiers.md) | Tier boundaries and the full component diagram |
| [Control plane](control-plane.md) | The Operator, reconcile, upgrades, drift repair, and the Kubernetes controller |
| [Runtime](runtime.md) | Request-path services, storage, and event delivery |

## System at a glance

Three paths run through the platform. The **control plane** turns an
application package into tables, permissions, flows, and a published registry
row (the application's entry in `core.apps`, which runtime services read). The
**request path** serves users from that published configuration. The
**event path** carries committed changes to workflows after the request has
returned. Dotted arrows are model calls, which leave the platform only through
the Model Gateway in `cap-ai`.

```mermaid
flowchart LR
    subgraph CP["Control plane (out of band)"]
        PKG["apps/&lt;app&gt;/<br/>manifest.yaml, workflows/, knowledge/"]
        OP["dxos-operator / dxos-controller"]
    end

    subgraph RP["Request path"]
        UI["workspace-ui"]
        GW["APISIX"]
        HASURA["Hasura"]
        IDENT["dxos-identity"]
        PROC["cap-process"]
        HR["cap-hr"]
        AI["cap-ai"]
    end

    subgraph BG["Background work"]
        KESTRA["Kestra"]
        WORKER["cap-ai-worker"]
        SCAN["ClamAV"]
    end

    subgraph DATA["State"]
        PG[("PostgreSQL<br/>core.*, domain.*, cap_*,<br/>outbox, PGMQ, pgvector")]
        S3[("SeaweedFS")]
    end

    KC["Keycloak"]
    MP["Model providers<br/>(optional)"]

    PKG --> OP
    OP -- "DDL, grants, registry" --> PG
    OP -- "metadata" --> HASURA
    OP -- "flows" --> KESTRA

    UI -- "sign-in" --> KC
    UI --> GW
    GW -- "/v1/graphql" --> HASURA
    GW -- "/api/auth/*, /api/identity/*" --> IDENT
    GW -- "/api/cap/process/*" --> PROC
    GW -- "/api/cap/hr/*" --> HR
    GW -- "/api/cap/ai/*" --> AI
    HASURA & IDENT & PROC & HR & AI -- "signing keys" --> KC
    IDENT -- "account and role administration" --> KC
    IDENT -- "accounts, role mirror" --> PG
    HASURA & PROC & HR & AI --> PG
    PROC --> S3
    PROC -- "scan" --> SCAN
    PROC -- "outbox delivery" --> KESTRA
    KESTRA -- "effect callback,<br/>workflow credential" --> PROC
    AI -- "tasks (PGMQ)" --> WORKER
    WORKER --> PG
    AI & WORKER -.-> MP
```

| Component | Tier | Role |
| --- | --- | --- |
| Keycloak | 1 | Identity provider: accounts, sign-in, and the role assignments as client roles of `dxos-runtime`; access tokens carry identity and the roles held |
| APISIX | 1 | API gateway: routes, request size and rate limits, and removal of identity headers a client must not set; it does not validate tokens |
| Hasura | 1 | GraphQL API over PostgreSQL that verifies Keycloak tokens itself and enforces per-role table, row, and column permissions |
| `dxos-identity` | 2 | Mirrors Keycloak accounts and role assignments into `core.users` and `core.user_roles`, serves `/api/auth/me` and the application registry, and administers accounts and roles through the Keycloak Admin API |
| PostgreSQL | 1 | All state: the application registry, records, audit, outbox, and capability schemas; with Intelligence also the PGMQ queue and the pgvector index |
| Kestra | 1 | Workflow engine that runs the application flows the Operator deploys |
| SeaweedFS | 1 | S3-compatible object storage for uploaded files |
| ClamAV | 1 | Virus scanner that every uploaded file passes before use |
| `cap-process` | 2 | Commands, files, record history, event delivery, and workflow effects |
| `cap-hr` | 2 | Departments and staff, which the `department` scope reads |
| `cap-work` | 2 | Work items: a table that `cap-process` writes and Hasura serves; it has no service of its own |
| `cap-ai`, `cap-ai-worker` | 2 | Optional knowledge indexing, search, and the Assistant; every model call passes the Model Gateway |
| `workspace-ui` | 2 | The App Shell, which renders each application from its published manifest |
| `dxos-operator`, `dxos-controller` | Control plane, outside the tiers | Install, upgrade, and repair applications from their packages |

The Operator writes; runtime services read what it published. Nothing on the
request path calls the Operator, so a stopped Operator stops new installs and
upgrades but not the applications that are already `Ready`. `Ready` is the
registry status of an application with a published version that runtime
services serve.

## How one request flows

A procurement manager approves a submitted request. The App Shell already holds
a Keycloak access token and the record's current `version`.

```mermaid
sequenceDiagram
    autonumber
    participant UI as workspace-ui
    participant GW as APISIX
    participant P as cap-process
    participant DB as PostgreSQL
    participant K as Kestra

    UI->>GW: POST /api/cap/process/commands/procurement/approve<br/>Bearer token, X-Hasura-Role, Idempotency-Key
    GW->>P: forward (rate limited, X-Hasura-User-Id stripped)
    P->>P: verify token (Keycloak keys), check role in core.user_roles
    P->>DB: BEGIN, lock record, check scope, filter, receipt, version, state, files
    P->>DB: UPDATE status (triggers: version + 1, audit row)
    P->>DB: INSERT outbox event and command receipt, COMMIT
    P-->>UI: 200 {entity_id, status, version, executed_at}
    Note over P,K: later, outside the request
    P->>K: deliver command.committed to the recorded flow webhook
    K->>P: POST effects/work-item {event_id, step_name: close_review}<br/>workflow service credential
    P->>DB: close the review work item in cap_work.work_items, once per event and step
```

1. **Gateway.** APISIX routes `/api/cap/process/*` to cap-process, applies a
   per-address rate limit, and removes `X-Hasura-User-Id` and
   `X-Hasura-Admin-Secret` so a client cannot claim an identity by header. The
   gateway does not validate tokens; each service behind it does.
2. **Identity and role.** cap-process verifies the token signature against
   Keycloak's published keys. The token carries the caller's identity and the
   client roles it holds. The acting role comes from the `X-Hasura-Role`
   header, which keeps Hasura's name because GraphQL requests use the same
   header, and is accepted only when the token names it and `core.user_roles`
   grants it now.
3. **Command.** cap-process loads the application's `Ready` definition from
   `core.apps`. It then runs the record checks and the write in one
   transaction: the record's scope (which records the role may reach), the
   command's record filter, the stored receipt, the version, the state, and
   the attachments. [Commands and states](../building-blocks/commands-and-states.md)
   explains the order of the checks.
4. **Receipt.** The transaction stores a command receipt: the response, keyed
   by the caller, the record, the command, and the `Idempotency-Key`. A retry
   with the same key and body gets the stored response after access is checked
   again, so a network retry never runs the command twice; the same key with a
   different body returns `409`.
5. **Event.** The same transaction writes an event to the outbox
   (`core.outbox_events`), so the event exists exactly when the change does. A
   background publisher delivers it to the flow the Operator deployed, and the
   flow calls back for its effect. The callback authenticates with the workflow
   service credential, a shared secret that only cap-process and Kestra are
   configured with; cap-process then acts
   as the workflow service account (`role_workflow`) and runs only the effects
   the application declares. Each step runs at most once per event. The gateway
   answers `404` on the effect route, so only services inside the network reach
   it. See [Workflows and events](../building-blocks/workflows-and-events.md).

### Reads and edits through GraphQL

A read takes a different path. The App Shell queries `/v1/graphql`; Hasura
verifies the Keycloak token itself, reads the caller's user id and held roles
from it, and applies that role's row and column permissions in PostgreSQL. Every
generated permission also requires the role in `core.user_roles` and an `ACTIVE`
row in `core.users`, so revoking a role or disabling an account stops data access
at once, whatever the token says.

GraphQL also accepts edits, but never state changes. Through Hasura a role may
create a record, edit its business columns while the record is in an editable
state such as `DRAFT`, and add or remove its child rows, each only as its
manifest rules allow. No role can write `status`, `version`, `created_by`,
`org_unit_id`, or the timestamps, so a state change always goes through a
cap-process command. A GraphQL edit passes the same database triggers as a
command: they stamp the owner and department, raise the version, and write the
audit row. It does not compare an expected version, write an outbox event, or
store a receipt, so an edit starts no workflow and a retried edit is applied
again. The UI is never the authority on either path. See
[Commands and states](../building-blocks/commands-and-states.md#two-ways-to-write-a-record).

## Architecture boundaries

- **Tier 1** provides shared infrastructure in `platform/`. Every application
  shares PostgreSQL, Hasura, Keycloak, APISIX, Kestra, object storage, and
  scanning.
- **Tier 2** provides reusable capabilities in `capabilities/`, grouped as
  H-P-D-I (Human, Process, Data, Intelligence), the schema-driven App Shell in
  `workspace-ui/`, and `dxos-identity`, which every application depends on and
  ships with the platform services.
- **Tier 3** packages domain declarations in `apps/<app>/manifest.yaml`,
  `workflows/*.yaml` (Kestra flows), and `knowledge/*.md`; there is no per-app
  backend.
- The Go `operator/` is the control plane. It belongs to no tier and stays
  outside the synchronous request path: the `dxos-operator` command-line tool,
  with a reconcile loop in the Docker Compose stack that applies the packages
  in `apps/` and repairs drift (differences between the package and what is
  installed), and the `dxos-controller` Kubernetes
  controller. Running applications continue serving when it stops.
- Adding an app that uses supported capabilities changes its package and published
  configuration. A new capability may require Tier 2 extensions with an explicit
  contract change.
- Shared runtime code, configuration, and bootstrap DDL consume manifest
  identifiers rather than branching on app names. Domain names in examples,
  fixtures, and tests must not become a runtime app list;
  `make check-architecture` checks Tier 1 and Tier 2 code for this.
- The Operator generates domain-table DDL from manifests. Bootstrap creates
  shared structures and enabled capability storage.

## What guarantees you get

- A committed state change, its audit row, its outbox event, and its command
  receipt exist together or not at all.
- Runtime services read only published configuration, so a failed install or
  upgrade never changes what users are served.
- The backend authorizes every read and write against the role the token names
  and the mirror confirms: Hasura against `core.user_roles` and `core.users` on
  every GraphQL request, and cap-process, cap-hr, and cap-ai for their own
  routes. Each of these services verifies the token itself. cap-process and
  cap-hr reuse a user's grants for up to `ROLE_CACHE_TTL` (default 5 seconds, at
  most 1 minute); cap-ai checks `core.user_roles` on every request. A token
  carries a newly granted role only after it is refreshed, at most one token
  lifetime (5 minutes) later.

## Failure behavior

Work that must outlive a request, such as events, file scans, and indexing
tasks, waits in PostgreSQL, and every write commits whole or not at all. A
stopped service therefore delays or refuses work; it does not lose it or write
part of it.

| Unavailable | What happens |
| --- | --- |
| Operator | No new installs, upgrades, or drift repair. Applications already `Ready` keep serving. |
| Keycloak | Nobody can sign in or refresh a token. Services keep verifying tokens already issued with the signing keys they last fetched, for at most one hour, and refuse every token after that. |
| `dxos-identity` | Hasura keeps serving GraphQL reads and commands keep working, because both verify tokens locally. The App Shell cannot load the session or the application registry, and accounts and roles cannot be administered or synced from Keycloak. cap-process, cap-hr, and cap-ai read `core.user_roles` themselves, so their routes do not depend on it. |
| Hasura | GraphQL reads and edits fail, so the App Shell cannot list or open records. Commands go through cap-process and do not use Hasura. |
| PostgreSQL | Every request fails; role checks fail closed. A transaction commits whole or not at all, and the background loops resume from their stored state. The Compose stack runs one PostgreSQL instance. |
| Kestra | Commands still succeed. Their events wait in the outbox and are delivered, with backoff, when Kestra returns; workflow effects are late, not lost. |
| ClamAV | New files stay `QUARANTINED`. A command that requires a `CLEAN` attachment answers `422` until the scan completes, so a procurement request cannot be submitted with a new quote until then. |
| cap-process | Commands, file upload and download, record history, and event delivery stop. GraphQL reads and draft edits continue, and committed events wait in the outbox. |
| cap-hr | Departments and staff cannot be changed. Department-scoped reads continue, because Hasura and cap-process read the staff table in the database. |
| cap-ai or cap-ai-worker | The library, search, and the Assistant are unavailable, and indexing tasks wait in their queue. Applications, commands, files, and workflows are unaffected. |
| A model provider | The call ends with a recorded outcome and is never resent if it may have arrived. Search keeps its lexical ranking, an application answer returns the authorized search results without generated text, and an Assistant turn ends as unavailable. No other model is tried. |

[Runtime](runtime.md#example-procurement-while-kestra-is-down) follows one
outage through, and [Models and gateway](../intelligence/models-and-gateway.md#uncertain-operations-are-never-replayed)
explains model call outcomes.

## Limits

- Workflow effects run after the command returns. A user can see the new state
  before the workflow's work item exists or closes.
- The gateway routes and rate-limits; it does not authenticate. Token checks
  live in each service, so a new route needs a service that verifies tokens.
- Every component runs as a single instance, with no failover. Recovery means
  restoring from a backup. [Availability and scaling](../../tasks/operate/production-checklist.md#availability-and-scaling)
  gives the details.

### Not yet implemented

These parts are planned or required but don't exist in the code today. Other
pages link here instead of repeating the list.

- The `cap-data` service, for OT (equipment telemetry), export, and business
  intelligence. `ENABLED_CAPABILITIES` lists `cap-data` and the database
  creates its schema, but the service doesn't run. The
  [roadmap](https://github.com/nguyentin05/opendx-os/blob/main/ROADMAP.md)
  plans it for v1.1.0, the release after v1.0.0.
- Signed audit checkpoints outside PostgreSQL. The audit chain is anchored only
  inside the database
  ([audit](../../reference/data-contracts/writes-and-versions.md#version-command-audit-and-retry)).
- High availability: replicas, failover, or database replication.
- Separation of duties across two steps. A record filter can't require two
  different people for two steps of a process
  ([security limits](../security/index.md#limits)).
- A documented upgrade path for the platform itself on Docker Compose. The
  Operator upgrades application packages, not the platform services.

## Decisions and contract changes

The [ADRs](../../adr/index.md) record accepted decisions and their rationale;
the index summarizes each one. The
[data contracts](../../reference/data-contracts/index.md) and the
[manifest reference](../../reference/manifest/index.md) describe how the
decisions apply today.

For a proposed change, identify the relevant accepted decisions and the affected
contracts, producers, consumers, examples, and data migrations. When you change
an accepted decision, record the replacement in an ADR that explicitly
supersedes it. Update the current contracts and affected consumers within scope,
and record pending work when the implementation is separate. A newer date or
divergent code alone does not override an accepted requirement. Name conflicting
sources and resolve them against the agreed requirement; ask only when a product
or architecture choice is still unassigned.

## Related

- [Three tiers](tiers.md), [Control plane](control-plane.md), and [Runtime](runtime.md)
- [Building blocks](../building-blocks/index.md)
- [Capability routes](../../reference/api/capability-routes.md) and
  [runtime rules](../../reference/runtime-rules.md)
- [Install with Compose](../../tasks/operate/install-compose.md)
- [Architecture review](../../contribute/verification.md#architecture-review)
