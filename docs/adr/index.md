---
title: Architecture decision records
description: Every accepted decision, with a one-line summary and its current status.
diataxis: explanation
status: active
last_reviewed: 2026-12-07
---

# Architecture decision records

An architecture decision record (ADR) explains why the project made a decision.
When a decision changes, add a new ADR that explicitly supersedes the old one
instead of rewriting it. The site navigation shows the seven foundation
decisions; this page lists and links every record.

| ADR | Title | Summary | Status | Date |
| --- | --- | --- | --- | --- |
| [0001](0001-three-tier-composable-architecture.md) | Three-tier composable architecture | Shared infrastructure, reusable capabilities, and declared applications, with versioned state commands. | Accepted; one-table rule partly superseded by 0008 | 2026-11-05 |
| [0002](0002-semantic-schema-governance-and-cross-app-data-sync.md) | Semantic schema governance | A shared concept has one write owner and replicas, with fail-fast conflict handling. | Accepted; workspace examples superseded by 0005; not implemented | 2026-11-05 |
| [0003](0003-modular-capability-schema-separation-for-iot-data.md) | Capability schema separation | Capability storage is separate from the core kernel and enabled per installation. | Accepted; workspace examples superseded by 0005 | 2026-11-05 |
| [0004](0004-kubernetes-crd-operator.md) | Kubernetes CRD operator | A cluster-scoped `DXApplication` resource is reconciled by a controller using the same planner and applier. | Accepted; workspace clauses superseded by 0005 | 2026-11-11 |
| [0005](0005-department-and-application-data-model.md) | Department and application data model | One organization per installation; application and department are independent labels. | Accepted | 2026-11-13 |
| [0006](0006-where-application-business-logic-lives.md) | Where application business logic lives | Logic lives in declared commands and reviewed workflows, never in an application service. | Accepted | 2026-11-15 |
| [0007](0007-keycloak-authenticates-platform-authorizes.md) | Keycloak authenticates, the platform authorizes | Tokens carry identity; `core.user_roles` and `dxos-authz` decide the acting role. | Accepted | 2026-11-13 |
| [0008](0008-an-application-declares-several-tables.md) | An application declares several tables | An application may declare process, plain and child tables, including none for a knowledge-only app. | Accepted | 2026-11-14 |
| [0009](0009-native-rag-identity-and-source-boundaries.md) | Native RAG identity and source boundaries | Knowledge keeps Core source identity, owner-only transcripts and current-read authorization. | Accepted; partly implemented; operation and processing clauses superseded by 0010 and 0014 | 2026-11-13 |
| [0010](0010-model-operations-without-monetary-admission.md) | Model operations without monetary admission | A durable per-operation state replaces budgets, reservations and a usage ledger. | Accepted; retry handling refined by 0016 | 2026-11-23 |
| [0011](0011-python-intelligence-runtime.md) | Python Intelligence runtime | FastAPI, Celery, and Docling run in one Python image; the gateway is the only model call site. | Accepted; endpoint approval superseded by 0012, readiness by 0013, and processing policy by 0014 | 2026-11-26 |
| [0012](0012-dynamic-provider-management.md) | Dynamic provider management | A platform operator (`role_operator`) registers providers in Workspace; the registry, not a deployment allowlist, is the destination authority. | Accepted; processing policy superseded by 0014 | 2026-11-28 |
| [0013](0013-mandatory-embedding.md) | Mandatory embedding and resumable indexing | A version is searchable only with a complete index for the active embedding revision. | Accepted | 2026-11-28 |
| [0014](0014-global-model-processing-policy.md) | Global model processing policy | Two installation-wide hosted knowledge switches replace per-purpose processing approvals. | Accepted | 2026-11-29 |
| [0015](0015-runtime-application-knowledge-policy.md) | Runtime application knowledge policy | Application documents are uploaded at runtime under a manifest policy (`allowedRoles`, `manageRoles`); package knowledge sources are removed. | Accepted; package-source decisions of 0009 superseded | 2026-11-30 |
| [0016](0016-bounded-retry-of-rejected-model-responses.md) | Bounded retry of rejected model responses | The gateway retries an explicit provider rejection (429 without quota, 503, 500/502) up to twice, and never an ambiguous send. | Accepted | 2026-12-05 |
| [0017](0017-provider-agnostic-model-gateway.md) | Provider-agnostic model gateway | A protocol registry and fresh probes govern model bindings; an ordered same-tier fallback advances only on proven-unsent outcomes, with layered egress enforcement. | Accepted | 2026-12-07 |

## Read the older decisions

ADR 0001–0004 date from when the platform still used workspace tenancy. Their
core reasoning still applies, but their table names and examples can use the
older model. ADR 0005 and the
[data contracts](../reference/data-contracts/index.md) define the current model.

ADR 0009, 0011, 0012, 0014, and 0015 supersede each other in parts. Check the status
column before you rely on a clause: the newer decision wins, and the older text
stays as history.
