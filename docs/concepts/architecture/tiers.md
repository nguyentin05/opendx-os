---
title: Three tiers
description: The Tier 1 infrastructure, Tier 2 capabilities, and Tier 3 application packages.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Three tiers

OpenDX-OS separates shared infrastructure, reusable capabilities, and declared
applications. Each tier depends only on the tiers below it, and a change should
land in the lowest tier that can own it. The split is the accepted decision in
[ADR 0001](../../adr/0001-three-tier-composable-architecture.md).

```mermaid
flowchart TB
    subgraph T3["Tier 3: Declarative domain applications (apps/*)"]
        direction LR
        PROC["apps/procurement"]
        MAINT["apps/maintenance"]
        TIME["apps/timesheet"]
        LIB["apps/personal-library"]
    end

    subgraph T2["Tier 2: Composable H-P-D-I capabilities and App Shell"]
        UI["workspace-ui<br/>schema-driven lists, forms, inbox, history, Assistant"]
        CHR["cap-hr (H)<br/>departments and staff"]
        CPROC["cap-process (P)<br/>versioned commands, files, events"]
        CWORK["cap-work<br/>work items (schema, read through Hasura)"]
        CAI["cap-ai (I)<br/>knowledge ingestion, scoped search, Assistant"]
        CDATA["cap-data (D)<br/>OT and BI: planned for v1.2.0"]
        IDENT["dxos-identity<br/>accounts, role mirror, registry"]
    end

    subgraph T1["Tier 1: Headless open-core PaaS (platform/)"]
        GW["Apache APISIX gateway"]
        KC["Keycloak OIDC<br/>accounts and client roles"]
        HASURA["Hasura GraphQL Engine<br/>verifies tokens, row/column permissions"]
        KESTRA["Kestra workflow engine"]
        PG[("PostgreSQL 17<br/>core.* shared + domain.* per app<br/>(pgvector and PGMQ for cap-ai)")]
        S3[("SeaweedFS + ClamAV<br/>quarantined files")]
    end

    subgraph CP["Out-of-band control plane (operator/)"]
        OP["dxos-operator CLI<br/>validate | plan | apply | reconcile | export-crd"]
        CTRL["dxos-controller<br/>Kubernetes DXApplication controller"]
    end

    T3 -. "manifest.yaml" .-> OP & CTRL
    OP & CTRL -. "DDL, triggers, Hasura metadata, flows, registry" .-> T1
    UI ==> GW
    GW ==> HASURA & CPROC & CHR & CAI & IDENT & KC
    HASURA -. "verifies token and roles" .-> KC
    IDENT -. "Admin API" .-> KC
    HASURA ==> PG
    IDENT ==> PG
    CPROC ==> PG & S3
    CPROC -. "work items" .-> CWORK
    CHR ==> PG
    CAI ==> PG
    CAI -. "verified original reads" .-> CPROC
    CPROC -. "outbox events" .-> KESTRA
    KESTRA -. "workflow effects" .-> CPROC
```

## Tier 1: shared infrastructure

Tier 1 is the headless platform. It provides the database, Keycloak for
accounts and role assignments, the gateway, the workflow engine, object
storage, and scanning. Every application shares the same instances; none gets
its own database or engine. Tier 1 never references Tier 2 or Tier 3 tables.

Keycloak owns accounts and role assignments: each platform role is a client role
of the client `dxos-runtime`, and a role mapping on a user is the assignment
([ADR 0017](../../adr/0017-keycloak-holds-roles.md)). Hasura verifies a token
itself and reads the caller's roles from it, then re-checks `core.user_roles` and
`core.users` in every generated permission. `dxos-identity`, a Tier 2 service,
administers accounts and role mappings through the Keycloak Admin API and mirrors
them into the platform; the platform still owns the role definitions in
`core.roles`.
`platform/keycloak/realm-export.json` declares the whole `dxos` realm: its
clients, the `dxos-runtime` client roles, and the realm's default roles. It is
imported only into an empty Keycloak store. A script,
`platform/keycloak/master-realm.sh`, only tunes the `master` realm, which
Keycloak creates itself and never imports. Changing the `dxos` realm on an
existing installation is out of scope: because the file is imported only into an
empty store, an edit to it reaches a fresh install and no running one.
Anchoring audit checkpoints outside PostgreSQL is a requirement that is not
implemented yet ([audit](../../reference/data-contracts/writes-and-versions.md#version-command-audit-and-retry)).

## Tier 2: capabilities and App Shell

Tier 2 provides reusable H-P-D-I services:

| Capability | Responsibility | Status |
| --- | --- | --- |
| `cap-hr` (H) | Departments and staff: who works where, which the `department` scope reads | Service and schema |
| `cap-process` (P) | Commands, business validation, file upload and scanning, record history, and event delivery to workflows | Service and schema |
| `cap-work` | Work items opened and closed by workflow effects, read through Hasura | Schema only; cap-process writes the items. A cap-work service and a Kanban board are planned (#27, #44) |
| `cap-data` (D) | OT validation and deduplication, reconciled export, BI, and lineage | Schema only; the service moves to the `cap_data` schema in v1.2.0 (#111) |
| `cap-ai` (I) | Document retrieval with citations, personal and application knowledge, model administration, and the general Assistant | FastAPI and a Celery worker share one Python image. The worker handles Markdown, PDF, and English OCR. |
| `workspace-ui` | Registry-driven navigation, lists, forms, record detail with commands and history, inbox, My Work, knowledge pages, and the Assistant | Implemented; Kanban, Calendar, and OT/BI views are not |

Capabilities own their schemas, register themselves in `core.capabilities`, and
are enabled per installation. A capability in use by an installed application
cannot be disabled, and disabling an unused one does not delete its stored data.
[Capabilities](../building-blocks/capabilities.md) explains what each one owns.

AI uses PostgreSQL full-text search, pgvector, and PGMQ; the extensions ship in
the database image and cap-ai creates them when it starts. Alembic owns
`cap_ai`, and Core remains the authority for users, roles, applications, and
originals. The [Model Gateway](../../reference/rag/api.md#model-gateway) is
the only provider dispatch path. Models are not part of any tier: the
organization runs or buys them and registers hosted or local providers, and
Core does not depend on them.
[Model answers](../../tasks/administer/ai-models.md#example-run-models-locally) has
an example for running models locally.
[ADR 0011](../../adr/0011-python-intelligence-runtime.md) describes the runtime
and parser trust boundary.

## Tier 3: application packages

A Tier 3 package declares:

- `manifest.yaml`: capabilities, roles, shared access, domain tables, workflows,
  and an optional knowledge policy;
- `workflows/*.yaml`: Kestra flows limited to declared, reviewable task types.

The Operator installs packages out of band. Runtime services read published
configuration and never call the Operator per request.
[Applications](../building-blocks/applications.md) explains the package.

## Example: where procurement lives

The procurement application touches every tier, but only its package is
specific to it.

| Part of the feature | Tier | Where it is defined |
| --- | --- | --- |
| Requests, vendors, and line items; the `DRAFT → SUBMITTED → BUDGET_REVIEW → APPROVED` states; who may approve | 3 | `apps/procurement/manifest.yaml` |
| Opening a review work item when a request is submitted | 3 | `apps/procurement/workflows/procurement_flow.yaml` |
| Running `approve` with a version check, audit row, and event | 2 | `cap-process`, the same code for every application |
| Knowing which department the requester belongs to | 2 | `cap-hr` (`cap_hr.staff`) |
| The request list, form, and approve button | 2 | `workspace-ui`, rendered from the manifest |
| Storing the vendor quote and scanning it | 1 | SeaweedFS and ClamAV, driven by `cap-process` |
| Signing in, routing, the GraphQL API, the flow engine | 1 | Keycloak, APISIX, Hasura, Kestra |

A second purchase-like application would reuse every Tier 1 and Tier 2 row and
write only its own package.

## What guarantees you get

- Adding an application that uses existing capabilities needs no code change,
  image build, or service restart in Tier 1 or Tier 2.
- An application cannot read another application's domain tables or replace its
  flows: grants and flow namespaces are derived from the application id.
- An application cannot be installed with a capability that is not enabled, and
  the database refuses to disable a capability that an installed application
  still uses, so no application runs half-wired.

## Limits

- A behavior no capability offers cannot be added from a package. It needs a
  Tier 2 change with a contract and a decision record.
- `cap-work` has no service of its own yet. Workflow effects in cap-process are
  the only writers: they create and close work items in `cap_work.work_items`.
  Users read them through Hasura, for example in the App Shell's
  [My work](../../tasks/use/my-work.md) list, under roles that the application's `sharedAccess` names for that table;
  a role sees an item only when it can read the item's source record.
- `cap-data` is schema only until v1.2.0.

## Related

- [Architecture](index.md) and [Runtime](runtime.md)
- [Capabilities](../building-blocks/capabilities.md) and
  [Applications](../building-blocks/applications.md)
- [Shared tables](../../reference/data-contracts/shared-tables.md)
- [Manifest schema](../../reference/manifest/schema.md)
