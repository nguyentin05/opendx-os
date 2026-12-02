---
title: Audit
description: What the platform records about each change, administrative action and model operation, and who can read each record.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Audit

The platform records who did what, in which role, to which record and version.
Each change to application data, each role or department change, and each
account status change writes one row to `core.audit_logs` in the same
transaction as the change. A refused change writes none. The rows are
append-only and hash-chained per application. Around that log, a few
purpose-built records add detail: command receipts, delivered events, workflow
steps, model administration, and Operator deployments.

## What one command writes

```mermaid
flowchart LR
    CMD["approve, expected_version 2,<br/>Idempotency-Key"] --> TX
    subgraph TX["one transaction"]
        S["status BUDGET_REVIEW<br/>version 3"]
        AU["core.audit_logs<br/>actor, acting role, approve, version 3"]
        EV["core.outbox_events<br/>command.committed"]
        RC["cap_process.command_receipts<br/>response for the key"]
    end
```

The database writes the audit row from a trigger on the application's table, so
neither Hasura nor cap-process can skip it or choose its actor. The actor and
the acting role come from the session that the runtime service set from the
verified token and the accepted role. See
[commands and states](../building-blocks/commands-and-states.md) for the
command itself and [ownership and versions](../data/ownership-and-versions.md)
for the version check.

## The audit log

Each row of `core.audit_logs` holds:

| Field | Meaning |
| --- | --- |
| `chain`, `seq` | The chain (the application, or `core` for platform changes) and the row's position in it |
| `actor_id` | The person or service account who made the change |
| `acting_role` | The role they acted as |
| `action` | The command name, `INSERT`, `UPDATE`, or `DELETE` for a GraphQL edit, or an administrative action |
| `entity_type`, `entity_id`, `entity_version` | The table, the record, and its version after the change |
| `payload` | A snapshot of the row, or the details of an administrative action |
| `prev_hash`, `row_hash` | SHA-256 over the row's fields and the previous row's hash |

Appends to one chain are serialized, so each row links to exactly one
predecessor. A trigger refuses updates and deletes of audit rows. Only
the trusted runtime connections can write domain audit rows, and only with an
authenticated actor.

## What is recorded

| Activity | Where | What it records |
| --- | --- | --- |
| Create, edit, command on a record; child row added, changed, or deleted | `core.audit_logs`, the application's chain | Actor, acting role, action, record, version, row snapshot |
| Role granted or revoked; first operator | `core.audit_logs`, `core` chain | `GRANT_ROLE`, `REVOKE_ROLE`, `BOOTSTRAP_OPERATOR`, with the operator, their role, and the role changed |
| Account disabled or enabled in Keycloak | `core.audit_logs`, `core` chain | `DISABLE_ACCOUNT`, `ENABLE_ACCOUNT`, acting role `identity_provider` |
| Department created or changed; person placed or removed | `core.audit_logs`, `core` chain | The HR administrator, their acting role, and the action: `CREATE_ORG_UNIT`, `UPDATE_ORG_UNIT`, `ASSIGN_STAFF`, or `REMOVE_STAFF` |
| Command answered | `cap_process.command_receipts` | Actor, application, record, command, idempotency key, request fingerprint, response |
| Command committed | `core.outbox_events` | Event id, record and version, command, actor, acting role, from and to state, delivery state |
| Workflow step run | `cap_process.processed_workflow_steps` | Event, step, outcome, result, time |
| Model provider, model, slot, or setting changed | `cap_ai.model_audit` | Operator, action (`ADD_PROVIDER`, `UPDATE_PROVIDER`, `ADD_MODEL`, `BIND_SLOT`, `REMOVE_ENTRY`, `SET_PROCESSING_SETTINGS`, `SET_ASSISTANT_SETTINGS`), target, details |
| Model called | `cap_ai.model_operations` | Purpose, model revision, outcome, token counts, times; no prompt or answer text |
| Application installed or upgraded | `core.app_deployments`, `core.apps` | Application, version, status, error, start and end; the stored definition |
| File uploaded and scanned | `core.files` | Uploader, application, hash, size, type, scan status and time; see [files](../building-blocks/files.md) |

## Who can read it

- **People using an application** read the history of one record through
  cap-process, with the same read check as a command. They get a fixed
  projection: time, action, actor, acting role, version, and, for process
  tables, status. The actor is shown only when the role may read `created_by`,
  and the status only when it may read `status`. Row snapshots, chain positions,
  and hashes are never returned.
- **Platform operators** see the latest model administration entries and model
  operations in the model registry.
- **Database administrators** and the read-only database role `dxos_reader` can
  read the full tables for investigation and reporting.

No application role reads `core.audit_logs` through GraphQL.

## Example: a procurement request

The history screen of one request from the demo data (`scripts/seed-demo.py`:
`an.nguyen` requests, `cuong.le` approves, `giang.vo` approves the budget) shows
each actor's display name:

| Version | Action | Actor | Acting role | Status |
| --- | --- | --- | --- | --- |
| 1 | `INSERT` | Nguyễn Văn An | `role_procurement_requester` | `DRAFT` |
| 2, 3 | `UPDATE` | Nguyễn Văn An | `role_procurement_requester` | `DRAFT` |
| 4 | `submit` | Nguyễn Văn An | `role_procurement_requester` | `SUBMITTED` |
| 5 | `approve` | Lê Minh Cường | `role_procurement_manager` | `BUDGET_REVIEW` |
| 6 | `approve_budget` | Võ Hoàng Giang | `role_procurement_finance` | `APPROVED` |

Versions 2 and 3 are the two item lines `an.nguyen` added: each line raises the
request's version, and the line itself has its own audit row. The `approve` row
shows that `cuong.le` acted as a manager, and since the command refuses its
creator, the approver is someone other than the requester. When an auditor asks
who gave `cuong.le` the manager role, the `core` chain answers with a
`GRANT_ROLE` row naming the operator who granted it.

## What guarantees you get

- Every committed change to application data has exactly one audit row, written
  in its transaction; a refused or failed change has none.
- The actor and acting role come from the verified token and the accepted role,
  never from the request body.
- Audit rows cannot be updated or deleted through the runtime connections, and
  a changed or removed row breaks the hash chain.
- Role, department, and account status changes are recorded with who made them.

## Limits

- The hash chain detects a change relative to a known chain head. Anchoring
  signed checkpoints outside PostgreSQL is a requirement that is not
  implemented yet.
- Record history returns the newest 200 entries of a top-level record; history
  of child rows is not served through the API.
- Record history is the audit view served to application users. You read the
  `core` chain and the full row snapshots in the database.
- `cap_ai.model_audit` is a separate table to which the cap-ai service can only
  append; it is not part of the hash chain.
- Deployment records say what was installed, when, and with what result. Your
  own change process, such as Git history or CI, records the person who ran the
  Operator.

## Related

- [Security model](index.md), [Identity](identity.md), and
  [Authorization](authorization.md)
- [Writes, versions, and audit](../../reference/data-contracts/writes-and-versions.md)
- [Shared tables](../../reference/data-contracts/shared-tables.md)
- [Capability routes: record history](../../reference/api/capability-routes.md#record-history)
- [Manifest lifecycle: installation and registry](../../reference/manifest/lifecycle.md#installation-and-registry)
- [Commands and states](../building-blocks/commands-and-states.md) and
  [Files](../building-blocks/files.md)
- [Models and gateway](../intelligence/models-and-gateway.md) and
  [AI models](../../tasks/administer/ai-models.md)
- [Requests: read the history](../../tasks/use/requests.md#read-the-history)
- [Backup and restore](../../tasks/operate/backup-restore.md)
