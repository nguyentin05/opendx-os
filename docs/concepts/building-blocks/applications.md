---
title: Applications
description: An application is a declarative package installed by the Operator, not a service.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Applications

An application is a **package of declarations**. It describes its data,
permissions, commands, screens, and optional workflows; the platform creates and
serves them. There is no per-application service, container, or database, and
business logic stays in declarations
([ADR 0006](../../adr/0006-where-application-business-logic-lives.md)).

```text
apps/<app>/
├── manifest.yaml          # required
├── workflows/<flow>.yaml  # optional Kestra flows named in spec.workflows
└── knowledge/*.md|*.pdf   # optional sources named in spec.knowledge
```

## From package to running application

```mermaid
flowchart LR
    M["manifest.yaml"] --> OP["Operator"]
    W["workflows/*.yaml"] --> OP
    KN["knowledge/*"] --> OP
    OP --> T["domain.* tables<br/>triggers, grants"]
    OP --> H["Hasura permissions<br/>per role, row, column"]
    OP --> F["Kestra flows<br/>dxos.apps.&lt;app_id&gt;"]
    OP --> R["core.apps (Ready)<br/>roles, capabilities"]
    R --> UI["App Shell screens"]
    R --> P["cap-process commands,<br/>files, effects"]
```

The Operator generates everything on the right from the package. The App Shell
and cap-process read the published `core.apps` row and act on it; neither knows
any application by name.

## What the package declares

| Part | Declares |
| --- | --- |
| `metadata` | `name` (the `app_id`), `displayName`, `version` |
| `spec.capabilities` | Which Tier 2 capabilities the application uses; `cap-process` is required |
| `spec.roles` | The application-owned roles, each with a description shown in the UI |
| `spec.tables` | Domain tables, columns, foreign keys, access rules, state machines, attachments, and `ui` metadata |
| `spec.sharedAccess` | Read-only access to a closed catalog of shared tables |
| `spec.workflows` | Kestra flows, the events that trigger them, and the effects they may request |
| `spec.knowledge` | Optional knowledge policy: the application library's read and manage roles, and the personal-library switch |

The [manifest reference](../../reference/manifest/index.md) is the exact contract.
The [first application tutorial](../../tutorials/first-application.md) builds one
step by step.

## Tables, commands, and screens

An application may declare no tables (a knowledge-only package such as
`apps/personal-library`) or several
([ADR 0008](../../adr/0008-an-application-declares-several-tables.md)). A
declared table is one of three kinds:

- **Process**: a state machine with commands such as `submit` or `approve`.
  Commands carry an expected version, validate a payload, and write an audit
  row and an outbox event in one transaction
  ([Commands and states](commands-and-states.md)).
- **Plain**: records without a state machine, such as a vendor list.
- **Child**: rows that belong to a parent, such as the lines of a request. They
  are editable only while the parent is, and each change increments the
  parent's version.

The App Shell reads the published manifest and renders the screens: lists,
forms, detail pages, one button per command, child grids, and the record history.
The UI contains no application-specific code. Adding an application therefore
does not require a UI build or a deployment.

Access rules decide what each role can read or write and at which scope: `own`,
`department`, or `organization`, with an optional `recordFilter`. The backend
enforces the rules; the UI only hides what the caller cannot use.

## Lifecycle

1. **Validate and plan.** `dxos-operator validate` checks the manifest and
   `dxos-operator plan` prints the DDL and Hasura permissions without changing
   anything.
2. **Install.** The Operator creates the tables, triggers, permissions, and
   roles, deploys the workflows, and records a `Ready` row in `core.apps`. It
   writes the registry records in one transaction after the schema and metadata
   succeed.
3. **Upgrade.** Editing the package upgrades the application. The Operator
   converges added tables, nullable columns, and states, and refuses a
   destructive or incompatible change. A failed upgrade leaves the previous version serving.
4. **Uninstall.** Removing the package marks the application `Removed`, drops its
   permissions and flows, and retires its knowledge. Domain tables, data, and roles
   stay.

The [control plane](../architecture/control-plane.md) explains how an apply
runs, and the [lifecycle reference](../../reference/manifest/lifecycle.md) lists
the exact states and refusals.

## A worked example

`apps/procurement` is the fullest sample. Its manifest declares:

- three roles: requester, manager, and finance;
- `domain.procurement_requests`, a process table with the states
  `DRAFT → SUBMITTED → BUDGET_REVIEW → APPROVED` and the terminal states
  `REJECTED` and `CANCELLED`. Nobody may approve their own request, and a
  rejection must state a reason;
- `domain.procurement_vendors`, a plain table that finance maintains and every
  role reads;
- `domain.procurement_items`, a child table of line items;
- `quote_file_id`, an attachment that must be scanned clean before `submit`,
  `approve`, and `approve_budget`
  ([Files](files.md));
- read-only `sharedAccess` to user names, departments, file scan status, and the
  review work items;
- one workflow that opens a review work item on `submit` and closes it on
  `approve`, `reject`, or `cancel`
  ([Workflows and events](workflows-and-events.md)).

It uses `cap-process`, `cap-hr` (for the manager's `department` scope), and
`cap-work` (for the review items). The [quickstart](../../get-started/quickstart.md)
runs that flow end to end.

## What guarantees you get

- An application is either `Ready` on a complete published version or not
  served; there is no half-installed state on the request path.
- Its roles, grants, and flow namespace are its own: it cannot read another
  application's domain tables or replace another application's flows.
- Its data survives uninstall and failed upgrades.

## Limits

- An application does not run code. Its workflows may use only `If`, HTTP
  requests to cap-process effects, and `Log` tasks.
- It does not own shared tables. It reads a closed catalog of them through
  `sharedAccess`.
- It does not choose its own model or provider. Knowledge access and model
  dispatch are platform decisions ([knowledge and AI](../intelligence/index.md)).
- Changes that need a data migration, such as changing a column's type, are
  refused rather than converted.

## Related

- [Manifest reference](../../reference/manifest/index.md) and
  [manifest schema](../../reference/manifest/schema.md)
- [Manifest lifecycle](../../reference/manifest/lifecycle.md)
- [Build your first application](../../tutorials/first-application.md)
- [Upgrade an application](../../tasks/develop/upgrade-an-application.md)
- [Capabilities](capabilities.md)
