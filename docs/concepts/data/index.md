---
title: Data
description: Where data lives in an installation, who may write each part, and how changes are versioned and recorded.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Data

One installation serves one organization and keeps its data in one PostgreSQL
database. That database has three layers. Each layer has one owner, and the
owner is the only one that writes it. Applications get their own tables and
never write another application's tables. A changed record gets a new version
and one audit row in the same transaction; a command also adds one durable
event.

## Three layers of data

```mermaid
flowchart TB
    subgraph Core["core: Tier 1 kernel"]
        U["users, roles, user_roles"]
        R["apps, capabilities, app_deployments"]
        F["files"]
        A["audit_logs, outbox_events"]
    end
    subgraph Cap["Capability schemas: Tier 2"]
        HR["cap_hr: org_units, staff"]
        WK["cap_work: work_items"]
        PR["cap_process: command_receipts"]
        AI["cap_ai: knowledge, models"]
    end
    subgraph Dom["domain: Tier 3, tables per application"]
        PQ["procurement_requests, procurement_items, procurement_vendors"]
        TS["timesheet tables"]
    end
    Dom -- "created_by" --> U
    Dom -- "org_unit_id (with cap-hr)" --> HR
    Dom -- "attachments" --> F
    Cap --> Core
```

| Layer | Holds | Written by |
| --- | --- | --- |
| `core` | Identity, roles and who holds them, the application and capability registry, files, the audit log, and the event outbox | Platform services through narrow grants and audited functions (`dxos-identity`, cap-process, the Operator) |
| Capability schemas (`cap_*`) | What a capability needs: departments and staff, work items, command receipts, knowledge, and model settings | The capability's own service; department and staff changes go only through audited database functions |
| `domain` | The tables each application declares in its manifest | Hasura (create and edit, under the role's permissions) and cap-process (commands) |

Dependencies point downward. `core` never references a capability or an
application table, and a capability never references an application table. An
application table may reference `core.users`, `core.files`, and, when the
application declares cap-hr, `cap_hr.org_units`.

## Two labels on data

Data carries two independent labels
([ADR 0005](../../adr/0005-department-and-application-data-model.md)):

- **Application.** Every domain table belongs to the one application that
  declares it. Shared rows that applications produce, such as files, work items,
  audit rows, and events, carry `app_id`. An application's roles see only that
  application's rows of those tables.
- **Department.** When an application declares cap-hr, each of its top-level
  records gets an `org_unit_id`. A database trigger sets it from the creator's
  department in `cap_hr.staff`. The `department` scope reads this label.

The database sets both labels and `created_by`. A client cannot
choose them, and they never change after the insert.

## How a record changes

A record changes in one of two ways, and both go through the same database
triggers:

- **Content edits** through GraphQL. Hasura checks the role's insert or update
  permission. For a process table, edits are allowed only in the editable
  states.
- **State changes** through a command to cap-process. The command checks the
  role, scope, record filter, state, and `expected_version`, then writes the new
  state and any declared payload columns in one statement.

Either way, a trigger increments `version` and writes the audit row in the same
transaction. A command also writes its event and idempotency receipt in that
transaction. [Ownership and versions](ownership-and-versions.md) explains why.

## Example: a procurement request

A requester creates a request. The database stamps her as `created_by`, sets her
department as `org_unit_id`, starts the record in `DRAFT` at version 1, and writes
an `INSERT` audit row in the `procurement` chain. She adds two item lines in the
child table `procurement_items`; each line raises the parent request's version.
She submits with the version she last read. The record moves to `SUBMITTED`, and
cap-process writes the audit row, the `command.committed` event, and the receipt
together.

The request lives only in `domain.procurement_requests`, a table that only the
procurement application declares. Her manager reads it through a department
filter on the same table. No copy goes to another application.

## What guarantees you get

- Each table has one owner. The Operator refuses a second application that
  declares the same table or role.
- Identity, ownership, and department labels come from the server, never from
  the request body.
- Every change to a domain record has a version and an audit row in the same
  transaction. A refused change writes neither.
- Records of process and plain tables are never deleted. They end in a terminal
  state such as `CANCELLED`. Only child rows can be deleted, and only while the
  parent is still editable.

## Limits

- Applications do not share writable data. A concept shared between applications
  with one write owner is accepted as a design but not implemented; see
  [semantic concepts](semantic-concepts.md).
- A record keeps the department it was created in. Moving a person to another
  department does not move their earlier records.
- In an application that uses cap-hr, a person without a department cannot
  create records: the insert is refused until an administrator places them.
- OT and BI storage in cap-data exists only as a schema; its service is planned for
  v1.2.0.

## Related

- [Ownership and versions](ownership-and-versions.md) and
  [semantic concepts](semantic-concepts.md)
- [Shared tables](../../reference/data-contracts/shared-tables.md),
  [domain tables](../../reference/data-contracts/domain-tables.md), and
  [writes, versions, and audit](../../reference/data-contracts/writes-and-versions.md)
- [Identity, roles, and scope](../../reference/data-contracts/identity-and-roles.md)
- [Manifest schema](../../reference/manifest/schema.md)
- [Audit](../security/audit.md)
- [Requests](../../tasks/use/requests.md)
