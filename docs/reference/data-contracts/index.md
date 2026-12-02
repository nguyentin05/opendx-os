---
title: Data contracts
description: Identity, roles, shared and domain tables, writes, versions, files, OT, and BI.
diataxis: reference
status: active
last_reviewed: 2026-11-30
---

# Data contracts

These pages are the canonical data contract shared by the Operator, capabilities,
UI, and application packages. Each page says where a requirement is accepted but
not yet implemented (OT and BI, audit checkpoint anchoring, shared semantic
concepts); existing Go types and sample YAML are not evidence that a requirement
is enforced. See
[architecture and contract changes](../../concepts/architecture/index.md#decisions-and-contract-changes)
and [security acceptance criteria](../security/index.md).

| Page | Covers |
| --- | --- |
| [Identity, roles, and scope](identity-and-roles.md) | One organization per installation, role ownership, and `own`/`department`/`organization` scopes |
| [Shared tables](shared-tables.md) | `core.*` tables and capability-owned storage |
| [Domain tables](domain-tables.md) | Process, plain, and child tables, plus sample application tables |
| [Writes, versions, and audit](writes-and-versions.md) | Field ownership, optimistic concurrency, command receipts, and audit chains |
| [Files, OT, and BI](files-ot-bi.md) | Quarantine, OT deduplication, export reconciliation, and lineage |

The manifest contract is under [Manifest](../manifest/index.md). Shared
semantic concepts are explained under
[Concepts](../../concepts/data/semantic-concepts.md).
