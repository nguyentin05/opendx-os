---
title: Commands and states
description: How a declared command moves a record from one state to the next as one versioned, audited write.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Commands and states

A process table declares a state machine: its states, the commands that move a
record between them, and the roles allowed to run each command. Users never
write `status` directly. They send a command to `cap-process`, which checks it
and commits the new state, an audit row, an outbox event, and a receipt in one
transaction. The same code serves every application; only the manifest differs.

## The state machine

A table's `stateMachine` names an `initial` state, the `editableStates` in which
the record's content may still be edited, the `terminalStates`, and a list of
commands. Each command has `from` states, one `to` state, `allowedRoles`, an
optional `recordFilter`, and an optional `payload`. The
[state machine schema](../../reference/manifest/schema.md#state-machine) lists
the fields.

The procurement request declares:

```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> SUBMITTED: submit (requester)
    SUBMITTED --> BUDGET_REVIEW: approve (manager, not own)
    BUDGET_REVIEW --> APPROVED: approve_budget (finance, not own)
    SUBMITTED --> REJECTED: reject (reason required)
    BUDGET_REVIEW --> REJECTED: reject (reason required)
    DRAFT --> CANCELLED: cancel (requester)
    SUBMITTED --> CANCELLED: cancel (requester)
    APPROVED --> [*]
    REJECTED --> [*]
    CANCELLED --> [*]
```

`DRAFT` is the only editable state, so once the request is submitted its vendor,
amount, and line items are fixed. `approve` and `approve_budget` carry the record
filter `created_by: {_neq: X-Hasura-User-Id}`, so nobody approves their own
request. `reject`, allowed to the manager and to finance, declares a required
`rejection_reason` payload, so a rejection always states its reason.

## Two ways to write a record

| Write | Path | Who checks it |
| --- | --- | --- |
| Create a record, edit its content, or add or remove child rows | GraphQL through Hasura | Hasura permissions generated from `access`; content edits are allowed only while the record is in an editable state |
| Change the state | `POST /api/cap/process/commands/{app_id}/{command}` | cap-process, against the published manifest |

The split keeps ordinary editing cheap and keeps every state change behind one
reviewed code path. The columns `status`, `version`, `created_by`,
`org_unit_id`, and the timestamps are never in a client's insert or update
columns; triggers and the server set them. Every successful update increments
`version`, whichever path made it.

## How a command is checked

The request carries the record id, the `expected_version` the caller last read,
and a `payload` (`{}` when the command declares none), with an
`Idempotency-Key` header and the acting role in `X-Hasura-Role`.

```mermaid
flowchart TD
    A["Token valid, role granted now?"] -->|no| E401["401 / 403"]
    A --> B["App Ready, command exists, role allowed?"]
    B -->|no| E403["404 / 403"]
    B --> C["Lock record: readable under this role's scope and filter?"]
    C -->|no| E404["404"]
    C --> D["Command record filter matches?"]
    D -->|no| F403["403"]
    D --> P["Payload holds only declared columns with valid values?"]
    P -->|no| E400["400 / 422 naming the field"]
    P --> R{"Receipt for this key?"}
    R -->|same request| OLD["return the stored response"]
    R -->|different request| K409["409"]
    R -->|none| V["Version and from-state match?"]
    V -->|no| V409["409"]
    V --> F["Required attachments CLEAN?"]
    F -->|no| F422["422"]
    F --> W["UPDATE status and payload columns,<br/>audit row, outbox event, receipt,<br/>COMMIT"]
```

The order matters:

- **Visibility first.** A record outside the role's scope answers `404`
  whatever the payload holds, so a caller cannot probe for records they may not
  see.
- **Receipt after access, before version.** A retry of a command that already
  succeeded returns the stored response even though the version has moved on,
  but only after current access is checked again. A stored result never bypasses a
  lost permission.
- **Version under a lock.** cap-process locks the record row for the
  transaction, so of two commands sent with the same version, at most one
  changes the state; the other gets `409`.

The [runtime rules](../../reference/runtime-rules.md#identity-roles-and-commands)
and [writes, versions, and audit](../../reference/data-contracts/writes-and-versions.md#version-command-audit-and-retry)
are the exact contract, including the error codes.

## What one command writes

A successful command runs one `UPDATE` that sets `status` and the payload's
columns together. Triggers increment `version` and write one row to
`core.audit_logs` with the actor, the acting role, and the command name. In the
same transaction cap-process inserts a `command.committed` event into
`core.outbox_events` and the receipt into `cap_process.command_receipts`. The
response is `{entity_id, status, version, executed_at}`.

The audit rows are the record's history.
`GET /api/cap/process/records/{app_id}/{table}/{entity_id}/history` returns them
to a caller who can read the record, without the stored row snapshots
([record history](../../reference/api/capability-routes.md#record-history)).

## Example: a request through approval

1. A requester creates a draft through GraphQL. It starts at `DRAFT`, version
   `1`, and the server stamps it with the requester and their department. They add two line
   items; each change increments the request's version, which reaches `3`.
2. They send `submit` with `expected_version: 3`. cap-process checks that the
   attached quote is `CLEAN`; the request becomes `SUBMITTED`, version `4`.
3. The manager of the requester's department sees the request (their
   `department` scope, and `status` is not `DRAFT`) and sends `approve` with
   version `4`. The record filter confirms that the manager did not create it.
   The request moves to `BUDGET_REVIEW`.
4. A finance reviewer sends `approve_budget`. If the network drops the response
   and the App Shell retries with the same `Idempotency-Key`, the stored
   response comes back and nothing is written twice.
5. Had the reviewer sent `reject` with an empty `rejection_reason`, cap-process
   would refuse the command with `400` and the field `payload.rejection_reason`.

## What guarantees you get

- The state, the payload's columns, the version, the audit row, the event, and
  the receipt commit together or not at all.
- cap-process refuses a command based on a stale read (`409`), including when a
  line item changed after the read.
- Retrying with the same key and request never runs a command twice; reusing a
  key for a different request is refused.
- Only declared transitions, by declared roles, on records the role can read,
  are possible.

## Limits

- Record filters compare columns of one record. They cannot require that two
  steps are taken by different people: a user who holds both the manager and
  finance roles may approve both steps of another person's request. Separation
  of duties between steps is a role administration duty (#114).
- A command changes one record. There are no multi-record transitions and no
  guards beyond roles, scope, record filters, payload rules, and attachments.
- A payload column must be `text`, `uuid`, `date`, or `numeric`; a command cannot
  set other column types.
- Process and plain records are never deleted; declare a command such as
  `cancel` instead.

## Related

- [State machine schema](../../reference/manifest/schema.md#state-machine)
- [Writes, versions, and audit](../../reference/data-contracts/writes-and-versions.md)
- [Runtime rules](../../reference/runtime-rules.md#identity-roles-and-commands)
- [Requests](../../tasks/use/requests.md) and [My work](../../tasks/use/my-work.md)
- [Build an approval workflow](../../tutorials/approval-workflow.md)
- [Workflows and events](workflows-and-events.md) and [Files](files.md)
- [Authorization](../security/authorization.md#commands) and [Audit](../security/audit.md)
