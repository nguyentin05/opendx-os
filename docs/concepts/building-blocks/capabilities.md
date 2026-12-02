---
title: Capabilities
description: What a Tier 2 capability owns, which capabilities exist, and how an application uses them.
diataxis: explanation
status: active
last_reviewed: 2026-12-02
---

# Capabilities

A capability is a reusable Tier 2 service that owns one area of shared
behavior: a schema, the rules that change it, and the API that applications
call. Applications do not implement that behavior again; they declare the
capability and receive its tables, permissions, and screens.

The letters **H-P-D-I** name the capability areas (Human, Process, Data, and
Intelligence). `cap-work` is a cross-cutting capability for work items rather than a fifth
letter.

| Capability | Area | Responsibility | Status |
| --- | --- | --- | --- |
| `cap-hr` | Human | Departments and staff; the `department` scope reads this | Service and schema |
| `cap-process` | Process | Versioned commands, business validation, file upload and scanning, record history, and workflow events | Service and schema |
| `cap-work` | Cross-cutting | Work items opened and closed by workflow effects, read through Hasura | Schema only; cap-process writes the items. A service and a Kanban board are planned |
| `cap-data` | Data | OT validation and deduplication, reconciled export, BI, and lineage | Schema only; the service moves to `cap_data` in v1.1.0 |
| `cap-ai` | Intelligence | Knowledge ingestion, scoped retrieval, citations, the personal library, and the Assistant | FastAPI and a Celery worker share one Python image |
| `workspace-ui` | App Shell | Registry-driven navigation, lists, forms, record detail, inbox, My Work, knowledge pages, and the Assistant | Implemented; Kanban, Calendar, and OT/BI views are not |

## How capabilities and applications meet

```mermaid
flowchart TB
    subgraph APP["apps/procurement/manifest.yaml"]
        CAPS["spec.capabilities:<br/>cap-process, cap-hr, cap-work, cap-ai"]
        SA["spec.sharedAccess:<br/>core.users, cap_hr.org_units,<br/>core.files, cap_work.work_items"]
    end
    subgraph T2["Tier 2"]
        PROC["cap-process<br/>cap_process.*"]
        HR["cap-hr<br/>cap_hr.*"]
        WORK["cap-work<br/>cap_work.*"]
        AI["cap-ai<br/>cap_ai.*"]
    end
    REG[("core.capabilities<br/>enabled per installation")]
    CAPS -- "must be enabled" --> REG
    PROC & HR & WORK & AI -- "registered in" --> REG
    SA -. "read-only columns, per role" .-> HR & WORK
    PROC -- "commands, files, effects" --> APP
```

An application names the capabilities it needs and the shared columns it may
read. The capability supplies the behavior; the manifest supplies the data and
the rules.

## What a capability owns

- **Its schema.** `cap_hr.*`, `cap_process.*`, `cap_work.*`, `cap_data.*`, and
  `cap_ai.*` belong to the capability, not to an application. The
  [shared tables](../../reference/data-contracts/shared-tables.md) reference lists
  them.
- **Its registration.** A capability registers itself in `core.capabilities`.
  Applications declare the capabilities they need in `spec.capabilities`; the
  Operator refuses a package that names a capability the installation has not
  enabled.
- **Its lifecycle.** Bootstrap creates the schema of each capability listed in
  `ENABLED_CAPABILITIES` and marks it enabled; cap-ai registers itself when its
  service bootstraps the AI schema. The database refuses to disable a capability
  that an installed application still uses. Disabling an unused one does not delete
  its stored data, and re-enabling it does not recreate deleted rows.
- **Its contract.** A capability's tables, routes, and events are a contract.
  Changing them is a Tier 2 change that needs an explicit decision, not an
  application-side workaround.

## How an application uses a capability

| Declaration | Effect |
| --- | --- |
| `spec.capabilities: [cap-process]` | Required by every application: commands, versions, files, and events |
| `+ cap-hr` | Adds departments, the `department` scope, and `org_unit_id` |
| `+ cap-work` | Lets a workflow open and close work items |
| `+ cap-ai` | Enables application knowledge and the personal library |
| `spec.sharedAccess` | Read-only access to a closed catalog of shared tables, with the columns and roles that may read them |

An application never reads another application's domain tables. It reads shared
capability tables through `sharedAccess`, and the capability enforces the
caller's current role and scope. See the
[manifest schema](../../reference/manifest/schema.md#top-level) for the exact fields.

## Example: what procurement gets for free

Procurement declares `cap-process`, `cap-hr`, `cap-work`, and `cap-ai` and
writes no code.
From them it gets:

- from `cap-process`: the `submit`, `approve`, `approve_budget`, `reject`, and
  `cancel` commands with version checks, receipts, and audit; quote upload,
  scanning, and download; the record history; and delivery of its events to its
  flow;
- from `cap-hr`: the requester's department stamped on each request, which lets
  a manager see only their own department's requests;
- from `cap-work`: the review work items its workflow opens and closes, shown to
  managers;
- from `cap-ai`: an application knowledge library that requesters, managers,
  and finance can search, and that the knowledge manager role maintains.

The maintenance and timesheet applications reuse the same `cap-process` code
for their own states and commands.

## What a capability is not

- It is not an application: it has no business workflow of its own.
- It is not a per-application backend: one `cap-process` serves every installed
  application, and the manifest drives its behavior.
- It is not a place for application-specific branches. Shared code consumes
  manifest identifiers; `make check-architecture` rejects app-name branches in
  Tier 1 and Tier 2.

## Choosing where a change belongs

Put the change in the lowest tier that can own it:

1. If it is specific to one application's data, states, or screens, it belongs in
   that application's manifest.
2. If several applications need the same behavior, it belongs in a capability
   and needs a contract and a decision record.
3. If it is infrastructure that no application should own, it belongs in
   Tier 1.

## What guarantees you get

- One implementation of each behavior serves every application, so a fix in a
  capability reaches all of them.
- An application cannot be installed against a capability that is not enabled,
  and a capability in use cannot be disabled under it.
- Applications read shared tables only through the columns and roles a manifest
  declares.

## Limits

- An application can only use what a capability already offers. New behavior,
  such as a new effect kind, is a Tier 2 change.
- Enabling a capability happens at bootstrap; there is no API or screen to
  switch one on or off.
- `cap-work` has no service, and `cap-data` is not in service yet.

## Related

- [Three tiers](../architecture/tiers.md) for the full component diagram
- [Applications](applications.md)
- [Shared tables](../../reference/data-contracts/shared-tables.md) and
  [capability routes](../../reference/api/capability-routes.md)
- [Configuration](../../reference/configuration.md)
