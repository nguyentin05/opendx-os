---
title: Building blocks
description: "The parts an application is made of: capabilities, commands and states, workflows and events, and files."
diataxis: explanation
status: active
last_reviewed: 2026-12-02
---

# Building blocks

An application is assembled from a few blocks. The package declares it; Tier 2
capabilities supply the behavior; commands move its records between states;
events from those commands drive its workflows; and files attach to its records.
An application author writes declarations only: a manifest, optional Kestra
flows, and optional knowledge documents. The package contains no
application code; the App Shell renders its screens from the manifest, and its
flows may only branch, log, and ask cap-process for a declared effect. See
[Applications](applications.md) for what a manifest can declare.

| Page | Explains |
| --- | --- |
| [Applications](applications.md) | The package: what it declares and how it is installed |
| [Capabilities](capabilities.md) | The shared Tier 2 services an application uses |
| [Commands and states](commands-and-states.md) | How a record changes state as one checked, versioned, audited write |
| [Workflows and events](workflows-and-events.md) | How committed changes reach declared flows and run their effects once |
| [Files](files.md) | How files are quarantined, scanned, attached, and served |

## How the blocks connect

```mermaid
flowchart LR
    PKG["Application package<br/>manifest, workflows, knowledge"]
    PROC["cap-process"]
    REC["Record<br/>state + version"]
    FILE["File<br/>QUARANTINED → CLEAN"]
    SCAN["ClamAV scan"]
    EVT["Outbox event<br/>command.committed"]
    FLOW["Kestra flow"]
    EFF["Effect<br/>cap-work work item"]

    PKG -- "declares commands,<br/>files, flows" --> PROC
    PROC -- "command" --> REC
    SCAN -- "marks" --> FILE
    FILE -- "attached, must be CLEAN" --> REC
    REC -- "same transaction" --> EVT
    EVT -- "delivered" --> FLOW
    FLOW -- "requests, via cap-process" --> EFF
    EFF -- "points back at" --> REC
```

The arrows are the only couplings between the blocks; every block also relies
on the Tier 1 services, such as PostgreSQL and Keycloak. A record does not know
which flow reacts to it, and a flow cannot change a record directly. An
uploaded file is reachable only by its uploader or through a record that holds
it. Knowledge documents that a package ships are not record attachments:
cap-ai serves them to the roles the package names
([Knowledge sources](../intelligence/knowledge-sources.md)).

## Example: one procurement request

| Block | In procurement |
| --- | --- |
| Application | `apps/procurement`: four roles, requests, vendors, line items, and a knowledge library |
| Capabilities | `cap-process` (commands and files), `cap-hr` (departments), `cap-work` (work items), and `cap-ai` (application knowledge) |
| Commands and states | `submit`, `approve`, `approve_budget`, `reject`, and `cancel`, moving a request from `DRAFT` through `SUBMITTED` and `BUDGET_REVIEW` to `APPROVED`, or to `REJECTED` or `CANCELLED` |
| Workflows and events | `procurement_approval_flow` opens a review work item on `submit` and closes it on `approve`, `reject`, or `cancel` |
| Files | The vendor quote in `quote_file_id`, required `CLEAN` before `submit` and both approvals |

A requester submits, the manager of their department approves, and finance
reviews the budget. Every step is a command; the manager's review item is a
workflow effect; the quote is a scanned file. Finance gets no work item: the
request appears in finance's record inbox because its `BUDGET_REVIEW` state
lets the finance role run `approve_budget`.

## What guarantees you get

- The backend enforces each block's rules: cap-process checks every command and
  attachment, the database stamps ownership and versions, and only the scanner
  marks a file `CLEAN`.
- The blocks meet through durable records (the record row, the outbox, the file
  row). A stopped workflow engine delays effects but loses none. A stopped
  scanner leaves new files `QUARANTINED`, so commands that require a `CLEAN`
  file, such as `submit`, are refused with `422` until scanning resumes.

## Limits

- An application can only combine the blocks that exist. A new kind of effect,
  event, or file type is a Tier 2 change.
- `cap-data` blocks (OT events, exports, and business intelligence) are not in
  service, although `ENABLED_CAPABILITIES` lists `cap-data` and the database
  creates its schema. See
  [Not yet implemented](../architecture/index.md#not-yet-implemented).

## Related

- [Architecture](../architecture/index.md)
- [Manifest reference](../../reference/manifest/index.md)
- [Data contracts](../../reference/data-contracts/index.md)
- [Build your first application](../../tutorials/first-application.md)
