---
title: Semantic concept ownership
description: How shared domain concepts, write owners, and replicas are governed, and which part of that design is implemented.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Semantic concept ownership

Two applications often keep data that looks alike: a vendor's tax code, a
technician's certification, a cost center. A matching column name does not mean
the data means the same thing, and copying a column into the shared Core tables
would make Core grow with every application.
[ADR 0002](../../adr/0002-semantic-schema-governance-and-cross-app-data-sync.md#3-three-scenario-governance-for-domain-attributes-tier-3)
therefore keeps domain attributes in application tables and lets applications
share meaning only when they declare it explicitly.

Today the platform implements the first case below and refuses table and role
conflicts. Declared shared concepts are an accepted design that is not
implemented yet.

## Three cases

| Case | What happens | Status |
| --- | --- | --- |
| Independent attributes | Each application keeps its own columns in its own `domain.*` tables. No coupling and no synchronization | Implemented: the default for every application |
| Shared concept | Columns in several applications bind to one `semanticType` URI. One application is the write owner; the others hold read replicas updated from the owner's events | Accepted design, not implemented |
| Conflict | Two declarations of one concept with incompatible types, or two write owners, are refused before anything is applied | Accepted design, not implemented for concepts; table and role conflicts are refused today |

Matching column names alone never establish shared meaning.

## How a shared concept would flow

```mermaid
flowchart LR
    O["Write owner application<br/>domain table with the concept"] -- "versioned write,<br/>same transaction" --> E["core.outbox_events"]
    E -- "delivered to the deployed flow" --> W["Workflow"]
    W -- "update replica" --> R1["Reader application A<br/>replica column"]
    W -- "update replica" --> R2["Reader application B<br/>replica column"]
```

The design reuses parts that exist today: the versioned write, the transactional
outbox, and the workflow delivery that already carry command events. What is
missing is the declaration itself: the manifest field, a registry of concept
owners, the replica delivery contract, and the validator that refuses conflicts.

## What exists today

- The manifest parser rejects unknown fields, so a manifest with a
  `semanticType` field is refused rather than silently ignored.
- The Operator refuses a plan in which two applications declare the same domain
  table or role. One application owns each table.
- `sharedAccess` gives an application's roles read access to a fixed set of
  platform and capability tables: `core.users`, `core.files`,
  `cap_hr.org_units`, `cap_hr.staff`, `cap_work.work_items`, and
  `cap_data.devices`. It never grants writes, and it never exposes another
  application's domain tables.

## Example

Procurement keeps vendors in `domain.procurement_vendors`, maintained by the
finance role. Suppose a future accounts-payable application also needs each
vendor's tax code. Today it declares its own vendor table and its own
`tax_code` column, and the two are unrelated. The planned design would let
procurement own `urn:...:vendor_tax_code` and let accounts payable hold a replica
that follows procurement's changes. If accounts payable also declared itself the
owner, the Operator would refuse the plan.

## What guarantees you get

- Only an application's own roles and commands write its domain data.
- No hidden coupling: two applications share data only through platform tables
  listed in `sharedAccess`.

## Limits

- No cross-application replica or synchronization exists yet. An application
  that needs another application's data must keep its own copy, which its own
  users or workflows maintain.
- The concept URI format, the ownership registry, and the conflict rules are not
  specified in the manifest contract yet.

## Related

- [ADR 0002](../../adr/0002-semantic-schema-governance-and-cross-app-data-sync.md)
  and [ADR 0005](../../adr/0005-department-and-application-data-model.md)
- [Ownership and versions](ownership-and-versions.md) and the
  [data overview](index.md)
- [Shared tables](../../reference/data-contracts/shared-tables.md)
- [Manifest schema: shared access](../../reference/manifest/schema.md#shared-access)
- [Workflows and events](../building-blocks/workflows-and-events.md)
