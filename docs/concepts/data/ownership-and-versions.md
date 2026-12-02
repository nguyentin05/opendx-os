---
title: Ownership and versions
description: Why every table and column has one write owner, and how record versions stop concurrent changes from overwriting each other.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Ownership and versions

Two rules keep data consistent without locks held across screens. First, every
table and column has one write owner: one application owns a domain table, and
the database owns the columns that carry identity, state, and version. Second,
every change raises the record's version, and a command must name the version
it was based on. The platform refuses a change based on an older version
instead of letting it silently overwrite the newer one.

## One owner per table

The Operator plans every installed application together. It refuses a plan in
which two applications declare the same domain table or the same role, and it
refuses a role that already belongs to a capability or the platform. An
application can read a fixed set of shared tables, such as `core.users`,
`cap_hr.org_units`, and `core.files`, through `sharedAccess`, but `sharedAccess`
only produces read permissions.

Inside the database, only two runtime connections may write an application's
tables: Hasura's and cap-process's. The Operator grants exactly that (`SELECT`,
`INSERT`, `UPDATE` on top-level tables, and `DELETE` on child tables for Hasura
only) and gives the read-only database role `dxos_reader` `SELECT`. Drift repair
compares the live privileges and Hasura permissions with the plan. It revokes
any privilege and drops any permission that the plan does not declare.

## One owner per column

| Columns | Owner | How |
| --- | --- | --- |
| `id`, `created_by`, `org_unit_id` | The database | Set on insert by triggers from the session, never changed afterwards |
| `version`, `updated_at` | The database | Raised by a trigger on every update |
| `status` | Commands | Starts in the initial state; only a cap-process command changes it |
| Business columns | The roles the manifest names | Insert and update allowlists per role; a command may also write the payload columns it declares |

The manifest validator refuses a rule that makes a system column writable, and
an insert rule cannot name a scope, because the database stamps the creator and
department.
The update permission of a process table admits only records in the editable
states, so content and state cannot drift apart.

## How a version protects a change

```mermaid
sequenceDiagram
    participant A as Manager A
    participant B as Manager B
    participant P as cap-process
    participant DB as PostgreSQL
    A->>DB: read request (SUBMITTED, version 2)
    B->>DB: read request (SUBMITTED, version 2)
    A->>P: approve, expected_version 2
    P->>DB: lock row, check access, state, version
    P->>DB: status BUDGET_REVIEW, trigger sets version 3, audit row, event, receipt
    P-->>A: 200, version 3
    B->>P: approve, expected_version 2
    P->>DB: lock row, check access
    P-->>B: 409, nothing written
```

A command locks the record, checks current access, then compares the stored
version and state with the request. If either differs, it answers `409` and
writes no state, audit row, or event. Manager B reloads, sees `BUDGET_REVIEW` and
version 3, and knows the request has moved on.

GraphQL edits do not take an expected version, but they still raise it. That is
what makes a command safe after an edit: if the requester changes the quoted
amount after a reviewer read the record, the reviewer's command carries the old
version and is refused.

Child rows follow their parent. Adding, changing, or deleting a line of a request
locks the parent, raises the parent's version, and is refused once the parent
leaves its editable states. A command never acts on lines that someone changed
after the caller read them.

## Retries do not repeat a change

Each command carries an `Idempotency-Key`. cap-process stores a receipt with the
response in the command's transaction, identified by actor, application, record,
command, and key, with a fingerprint of the request. A retry with the same key
and request returns the stored response after access is checked again, so a
network retry does not run the command twice, and a lost role is not bypassed. The same
key with a different request is a `409`.

## History follows from the versioned write

Because every change goes through the same triggers, each version has one audit
row with the actor, the acting role, the action, and the version. A command's
audit row names the command, so the history of a record reads as "created,
edited, submitted, approved", each with who did it in which role. See
[commands and states](../building-blocks/commands-and-states.md) for how a
command checks the version and writes its audit row, and
[audit](../security/audit.md) for what is recorded.

## Example: a procurement request

1. The requester creates a request in `DRAFT` (version 1) and adds two lines
   (version 3: each line raises the parent's version).
2. In a second browser tab she still has version 1 open and presses **Submit**.
   The command carries `expected_version` 1, and cap-process refuses it with
   `409`. She
   reloads and submits version 3 with the vendor's quote attached.
3. Two managers of her department see the request. The first approval wins; the
   second gets `409`.
4. A manager who created a request himself cannot approve it: the `approve`
   command's record filter requires `created_by` to differ from the caller, so
   the command answers `403` before any version check.

## What guarantees you get

- A command based on a stale version or a state outside its `from` list changes
  nothing.
- A state change, its payload columns, its audit row, its event, and its receipt
  commit together or not at all.
- Retrying a command with the same key never applies it twice.
- No client can set or change the creator, department, state, or version of a
  record.

## Limits

- The platform detects conflicts; it does not merge them. The caller reloads
  and decides again.
- GraphQL edits do not compare a version. When two people edit the same draft
  at once, the later write wins; the version protects commands, not concurrent
  edits of business columns.
- Only commands change state. There is no generic "set status" edit.

## Related

- [Writes, versions, and audit](../../reference/data-contracts/writes-and-versions.md)
- [Runtime rules](../../reference/runtime-rules.md#identity-roles-and-commands)
- [Manifest schema: access rules](../../reference/manifest/schema.md#access-rules)
  and [state machine](../../reference/manifest/schema.md#state-machine)
- [Commands and states](../building-blocks/commands-and-states.md)
- [Data overview](index.md) and [semantic concepts](semantic-concepts.md)
- [Integrate the UI: commands](../../tasks/develop/integrate-the-ui.md#5-change-a-records-state-commands)
