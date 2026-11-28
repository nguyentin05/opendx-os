---
title: Three tiers
description: The Tier 1 infrastructure, Tier 2 capabilities, and Tier 3 application packages.
diataxis: explanation
audience: [evaluator, platform-developer]
status: active
owner: platform
last_reviewed: 2026-11-28
---

# Three tiers

OpenDX-OS separates shared infrastructure, reusable capabilities, and declared
applications. A change should land in the lowest tier that can own it.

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
        CDATA["cap-data (D)<br/>OT and BI: planned for v1.1.0"]
    end

    subgraph T1["Tier 1: Headless open-core PaaS (platform/)"]
        GW["Apache APISIX gateway"]
        KC["Keycloak OIDC"]
        AUTHZ["dxos-authz<br/>acting role from core.user_roles"]
        HASURA["Hasura GraphQL Engine<br/>row, column, relationship permissions"]
        KESTRA["Kestra workflow engine"]
        PG[("PostgreSQL 17<br/>core.* shared + domain.* per app<br/>(pgvector with the models overlay)")]
        S3[("SeaweedFS + ClamAV<br/>quarantined files")]
        MS["Optional model serving<br/>Ollama + Infinity v2"]
    end

    subgraph CP["Out-of-band control plane (operator/)"]
        OP["dxos-operator CLI<br/>validate | plan | apply | reconcile | export-crd"]
        CTRL["dxos-controller<br/>Kubernetes DXApplication controller"]
        DISP["dxos-knowledge-dispatcher<br/>package knowledge publication"]
    end

    T3 -. "manifest.yaml" .-> OP & CTRL
    OP & CTRL -. "DDL, triggers, Hasura metadata, flows, registry" .-> T1
    UI ==> GW
    GW ==> HASURA & CPROC & CHR & CAI & AUTHZ & KC
    HASURA -. "auth webhook" .-> AUTHZ
    HASURA ==> PG
    CPROC ==> PG & S3
    CHR ==> PG
    CAI ==> PG & S3
    CAI -. "registered LOCAL endpoints" .-> MS
    CPROC -. "outbox events" .-> KESTRA
    KESTRA -. "workflow effects" .-> CPROC
    DISP -.-> CAI
```

## Tier 1: shared infrastructure

Tier 1 is the headless platform. It provides the database, authentication
(Keycloak) and authorization (`dxos-authz`), the gateway, the workflow engine,
object storage and scanning. Tier 1 never references Tier 2 or Tier 3 tables.
Anchoring audit checkpoints outside PostgreSQL is a requirement that is not
implemented yet ([audit](../reference/data-contracts/writes-and-versions.md#version-command-audit-and-retry)).

Optional model serving under `platform/model-serving/` belongs to the same
logical tier but is a separate deployment. One Ollama project serves LLM,
EMBEDDING and VLM; one Infinity Python/v2 project serves RERANKER. Neither is a
service in the root Compose files, and either may run on the same host as the
platform or on a separate private host: the tier is logical, not a requirement
that every component share a machine. The inference runtime holds weights and
protocol adapters, never Core authority or domain logic.
[Model answers](../guides/knowledge/models.md#optional-local-model-serving)
documents deployment, private networking and model administration.

## Tier 2: capabilities and App Shell

Tier 2 provides reusable H-P-D-I services:

| Capability | Responsibility | Status |
| --- | --- | --- |
| `cap-hr` (H) | Departments and staff: who works where, which the `department` scope reads | Service and schema |
| `cap-process` (P) | Commands, business validation, file upload and scanning, record history, and event delivery to workflows | Service and schema |
| `cap-work` | Work items opened and closed by workflow effects, read through Hasura | Schema only; a cap-work service and a Kanban board are planned (#27, #44) |
| `cap-data` (D) | OT validation and deduplication, reconciled export, BI, and lineage | Schema only; the service moves to the `cap_data` schema in v1.1.0 (#111) |
| `cap-ai` (I) | Document retrieval with citations, personal and application knowledge, model administration, and the general Assistant | FastAPI and a Celery worker share one Python image. The worker handles Markdown, PDF and English OCR. |
| `workspace-ui` | Registry-driven navigation, lists, forms, record detail with commands and history, inbox, My Work, knowledge pages, and the Assistant | Implemented; Kanban, Calendar and OT/BI views are not |

Capabilities own their schemas, register themselves in `core.capabilities`, and
are enabled per installation. Disabling a capability does not delete its stored
data.

AI uses PostgreSQL full-text search, pgvector and PGMQ. Alembic owns
`cap_ai`, and Core remains the authority for users, roles, applications and
originals. The [Model Gateway](../reference/rag/api.md#model-gateway) is
the only provider dispatch path. It may dispatch to registered LOCAL providers,
including the optional model-serving runtimes above; Core does not depend on
them. [ADR 0011](../adr/0011-python-intelligence-runtime.md) describes the
runtime and parser trust boundary.

## Tier 3: application packages

A Tier 3 package declares:

- `manifest.yaml`: capabilities, roles, shared access, domain tables, workflows,
  and optional knowledge sources;
- `workflows/*.yaml`: Kestra flows limited to declared, reviewable task types;
- `knowledge/*`: optional versioned knowledge sources.

The Operator installs packages out of band. Runtime services read published
configuration and never call the Operator per request.
