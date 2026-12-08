---
title: Runtime
description: Request-path services, capability availability, storage, and event delivery.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Runtime

Runtime services serve requests from published configuration. They read the
`Ready` definitions in `core.apps`, never call the Operator per request, and
keep serving while the Operator is stopped. Work that must outlive a request,
such as event delivery and file scanning, runs in background loops that keep
their state in PostgreSQL.

| Area | Responsibility | Status |
| --- | --- | --- |
| Keycloak | OIDC sign-in; tokens carry the caller's identity and the client roles it holds | Implemented |
| APISIX | Routes `/v1/graphql`, `/api/auth/*`, `/api/identity/*`, `/api/registry/*`, `/api/cap/{process,hr,ai}/*` and the `dxos` realm; closes the internal effect route; rate limits per client address, short connect timeouts; `/v1/graphql` caps request size and selections | Implemented |
| `dxos-identity` | Mirrors Keycloak accounts and role assignments into `core.users` and `core.user_roles`, serves `/api/auth/me` and the application registry, and administers accounts and roles; Hasura verifies tokens itself | Implemented |
| PostgreSQL and Hasura | Transactional data and filtered CRUD by role, row, and column; request-serving roles have bounded query time | Implemented; pgvector and PGMQ with the AI Compose overlay |
| Kestra | Application workflows fed by the cap-process outbox | Implemented |
| SeaweedFS and ClamAV | File objects, quarantine, and scanning | Implemented |
| `dxos-operator` | Manifest lifecycle (DDL, triggers, Hasura metadata, roles, flows, and registry publication) | Implemented (command-line tool and Compose reconcile loop) |
| `dxos-controller` | The same lifecycle for `DXApplication` resources on Kubernetes | Implemented |
| `cap-hr` | Departments and staff for the `department` scope | Implemented |
| `cap-process` | Commands, validation, files, record history, and event delivery | Implemented |
| `cap-ai`, `cap-ai-worker` | Knowledge ingestion through Docling with English and Vietnamese OCR, role-scoped search with citations, personal library, and Assistant | Implemented in the AI runtime of `deploy/compose/compose.yaml` and the Kubernetes base |
| `cap-data` | OT validation and deduplication, reconciled export, BI, and lineage | Planned for v1.1.0, the release after v1.0.0 (#111) |
| `workspace-ui` | Registry-driven navigation, lists, forms, record detail, inbox, My Work, knowledge pages, and Assistant | Implemented; no Kanban, Calendar, or OT/BI views |
| Audit checkpoint store | Signed audit checkpoints outside PostgreSQL | Not implemented |

Dependency manifests and deployment configuration record actual technology
versions.

## Request path and background loops

```mermaid
flowchart LR
    UI["workspace-ui"] --> GW["APISIX"]
    GW -- "/v1/graphql" --> H["Hasura"]
    H -- "verifies the token<br/>and its client roles" --> KC["Keycloak"]
    GW -- "/api/cap/process/*" --> P["cap-process<br/>HTTP handlers"]
    GW -- "/api/auth/*, /api/identity/*" --> I["dxos-identity"]
    I -- "Admin API" --> KC
    I -- "accounts, role mirror" --> PG[("PostgreSQL")]
    H --> PG
    P --> PG

    subgraph LOOPS["cap-process background loops"]
        PUB["outbox publisher<br/>every 1 s, 50 events"]
        RED["missing-effect check<br/>every 30 s, 50 events"]
        SCAN["file scanner<br/>every 1 s, 50 files"]
    end

    PG --> PUB --> K["Kestra"]
    PG --> RED --> PG
    PG --> SCAN --> CL["ClamAV"]
    SCAN --> S3[("SeaweedFS")]
    K -- "effects (inside the network)" --> P
```

The loops claim work with `FOR UPDATE SKIP LOCKED` and keep leases, attempt
counts, and next-attempt times in the database. Several cap-process replicas can
run them at once, and a restart resumes where the last one stopped.

## Gateway and database limits

The GraphQL route accepts at most 256 KiB and 100 selection sets per request
and 1,200 requests per minute per client address, and rejects JSON-array
bodies; [gateway limits](../../tasks/operate/install-compose.md#gateway-limits-and-timeouts)
lists every route. Request-serving database roles have a 10-second statement
timeout. Hasura, cap-process, identity, and cap-hr also have a 30-second
idle-in-transaction timeout. Background ingestion, the
Model Gateway, Kestra, and migration and test roles keep no limit because they
run longer operations. On an existing installation, apply
`0006_runtime_statement_limits.sql` with
`scripts/migrate-core.sh --database-url-env DATABASE_URL --through 0006`
and restart the services so new connections pick up the settings.

## Capability availability

Each capability provides health and registry metadata. Runtime services load an
application's definition only when it is `Ready` and every capability it
declares is enabled; otherwise the application is unavailable (commands answer
404), not partly served. The database refuses to disable a capability that an
installed application still uses. When a capability service is down, the features
that depend on it fail with a reason, while independent features keep working. The backend checks availability and permissions; the UI is never the
authority.

## Events and workflows

A state change writes the record, its audit row, the durable outbox event, and the
idempotency receipt in one transaction. Application workflows are Kestra flows
that the Operator deploys. cap-process routes an event to the flow recorded in
`core.app_workflows`; the destination never comes from the event or its caller.

Delivery may repeat. Every business effect must tolerate retries, and a workflow
step runs at most once per event. The gateway answers
`404` on the effect route (`/api/cap/process/effects/*`), so only Kestra, inside
the network and holding the workflow service credential, can call it.
[Workflows and events](../building-blocks/workflows-and-events.md) explains the
delivery cycle; [workflow deployment and events](../../reference/api/events.md)
is the contract.

## Storage and export

New files start `QUARANTINED`; only the scanning service moves them to `CLEAN` or
`INFECTED`. Downloads and commands that use a file check the caller's permission
and `CLEAN` status. [Files](../building-blocks/files.md) explains the lifecycle.
BI exports (v1.1.0) are planned to export only terminal records and read only
published batches, with lineage preserving the full source set behind each
aggregate.

See [files, OT, and BI](../../reference/data-contracts/files-ot-bi.md).

## Example: procurement while Kestra is down

Kestra stops while a requester submits a procurement request. The command still
succeeds. The request is `SUBMITTED` with its audit row and outbox event
committed, and the manager sees it in the inbox through Hasura. The publisher
fails to reach the webhook and keeps the event `pending`, retrying with a backoff
that doubles from 2 seconds up to about 17 minutes. When Kestra returns, the
next attempt delivers the event and the flow opens the review work item. No
request is lost, and no work item is created twice.

## What guarantees you get

- Running applications keep serving reads and commands while the Operator is
  stopped.
- A committed command is never lost because a downstream service is down; its
  event waits in the outbox.
- The backend authorizes every request against the role granted now, with
  bounded query time on request-serving database roles.

## Limits

- Workflow effects are eventually consistent with the command; the delay grows
  with the outage that caused it.
- cap-process and cap-hr cache role grants briefly (`ROLE_CACHE_TTL`, 5 seconds
  by default, at most 1 minute), so a revoked role can act for that long.
- `cap-data` and its OT, export, and BI routes are not in service.
- Audit checkpoints are not anchored outside PostgreSQL.

## Related

- [Architecture](index.md) and [Three tiers](tiers.md)
- [Capability routes](../../reference/api/capability-routes.md) and
  [runtime rules](../../reference/runtime-rules.md)
- [Configuration](../../reference/configuration.md)
- [Install with Compose](../../tasks/operate/install-compose.md),
  [Observability](../../tasks/operate/observability.md), and
  [Troubleshooting](../../tasks/operate/troubleshooting.md)
