---
title: Workflows and events
description: How events from committed commands drive declared workflows and their effects.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Workflows and events

Every committed command leaves a `command.committed` event in the outbox, in the
same transaction as the state change. cap-process delivers the event to the
Kestra flow the application declares, and the flow asks cap-process to run the
effects the manifest declares, such as opening a work item. Delivery may repeat;
effects do not.

## Why an outbox, a flow, and an effect

- **The outbox** makes the event as durable as the state change. Calling Kestra
  from the command would lose the event whenever Kestra is down or the call
  fails after commit.
- **The flow** holds the routing an application may want to change: which
  command leads to which effect. It is a reviewed Kestra YAML file, not code.
- **The effect** is the business change itself. It runs in cap-process, which
  resolves it from the persisted event and the manifest and records that it ran.
  A flow can ask for an effect; it cannot say what the effect does or which
  record it touches.

## The delivery cycle

```mermaid
sequenceDiagram
    autonumber
    participant P as cap-process command
    participant O as core.outbox_events
    participant PUB as publisher (every 1 s)
    participant K as Kestra flow
    participant E as cap-process effect
    participant S as processed_workflow_steps

    P->>O: INSERT event (pending), in the command's transaction
    PUB->>O: claim due event (in_flight, 60 s lease)
    PUB->>K: POST webhook of the flow in core.app_workflows
    alt engine accepts
        PUB->>O: delivered
    else engine refuses or unreachable
        PUB->>O: pending, next attempt after 2^n s (capped near 17 min)
    end
    K->>E: POST /effects/work-item {event_id, step_name} + service token
    E->>S: already ran? return the recorded result
    E->>E: resolve effect from event + manifest, run it
    E->>S: record (event_id, step_name) in the same transaction
```

1. **Persist.** The event carries `event_id`, `event_type`, `app_id`,
   `entity_type`, `entity_id`, `entity_version`, and a `payload` with the
   command, the actor, the acting role, and the `from_status` and `to_status`.
2. **Route.** The publisher looks up the one workflow of the event's application
   that subscribes to its type and sends the event to the webhook recorded for
   it in `core.app_workflows`. The destination never comes from the event. The
   publisher closes an event that no workflow subscribes to with a note; an
   event whose flow is not deployed yet waits and is retried.
3. **Branch.** The flow uses `If` tasks on the event body (for example
   `trigger.body.payload.command == 'submit'`) and sends an HTTP request per
   step. The Operator gives every such request without its own `retry` an
   exponential retry policy: 6 attempts, from 5 s up to 1 min apart, 3 min at
   most.
4. **Effect.** cap-process checks the workflow service credential, loads the
   persisted event, finds the step the manifest declares for that event type,
   command, and step name, and runs it at most once per event and step.

## Effects that did not run

An engine that accepted an event has not necessarily run its effects: the
execution can fail, or stop for good if the engine stops. Every 30 seconds
cap-process looks for delivered events, older than 5 minutes, that miss a step
their application declares for the event's command, and puts up to 50 of them
back in the outbox. The publisher sends them again with the same event id, so a
step that did run is not repeated. After 10 delivery attempts the event stays
`delivered` with an error note, and cap-process logs an error;
[workflow events](../../reference/api/events.md) shows the query that finds such
events and how to send one again.

```mermaid
stateDiagram-v2
    [*] --> pending: command commits
    pending --> in_flight: publisher claims
    in_flight --> delivered: engine accepts, or no subscriber
    in_flight --> pending: send failed (backoff)
    in_flight --> pending: lease expired
    delivered --> pending: declared step missing after 5 min
    delivered --> [*]
```

## Effect kinds

Two effect kinds exist, both on `cap_work.work_items`:

| Kind | What it does |
| --- | --- |
| `create_work_item` | Opens a work item that points at the event's record and version, with the `title`, `description`, `priority`, and optional `assigneeId` the manifest declares |
| `complete_work_item` | Moves the record's open work items created by earlier events to `DONE` and returns how many it closed |

Effects on one record serialize on a lock, and each item remembers the record
version that opened it. A completion closes only items opened by earlier
events, and cap-process skips a creation when a later completion is already
recorded.
The open work items therefore follow the order of the record's events, not the
order in which Kestra happened to call back.

The flow acts as the platform's workflow service account, a `core.users` row
with `role_workflow`. It holds no Keycloak login; it presents the shared
`WORKFLOW_SERVICE_TOKEN`. The gateway answers `404` on the effect route, so
only callers inside the network can reach it.

## Example: the procurement review

`apps/procurement` declares one workflow, `procurement_approval_flow`,
subscribed to `command.committed`, with two steps:

- `create_review` (`create_work_item`) when the command is `submit`, titled
  "Duyệt yêu cầu mua sắm";
- `close_review` (`complete_work_item`) when the command is `approve`, `reject`,
  or `cancel`.

A requester submits a request. The publisher delivers the event, the flow's
`submit_only` branch calls `create_review`, and a review work item appears for
the procurement managers, who read `cap_work.work_items` through
`sharedAccess`. The manager approves; that event's `close_review` closes the
item. The later `approve_budget` event is delivered too, but no step is declared
for it, so the flow does nothing and nothing is redelivered.

If Kestra calls `create_review` twice for the same event, the second call
returns the first work item's id. If the `close_review` call for `approve`
somehow arrived before `create_review` for `submit`, cap-process would skip the
creation as superseded instead of leaving a stale open item.

## What guarantees you get

- A `command.committed` event exists if and only if its command committed, and
  one record version has at most one such event.
- Every event is delivered at least once while a subscribing flow is deployed.
- Each declared step runs at most once per event, and steps on one record
  follow event order.
- A flow cannot reach any host but cap-process's effect endpoints, and cannot
  pick the record or the effect it changes.

## Limits

- The only event type is `command.committed`; the only effects are
  `create_work_item` and `complete_work_item`.
- One application has at most one workflow per event type. Several subscribers
  for one event type are an error, not a fan-out.
- A flow may use only `If`, `http.Request`, and `Log` tasks, with one webhook
  trigger: no scripts, containers, or schedules.
- Effects are eventually consistent with the command. After 10 delivery
  attempts an event with a missing step needs an operator to send it again.
- In procurement, `close_review` closes the review when the manager approves;
  no work item is opened for the finance step.

## Related

- [Workflow deployment and events](../../reference/api/events.md)
- [Workflows in the manifest schema](../../reference/manifest/schema.md#workflows)
- [Runtime rules](../../reference/runtime-rules.md#identity-roles-and-commands)
- [Run workflows](../../tasks/develop/run-workflows.md) and
  [Build an approval workflow](../../tutorials/approval-workflow.md)
- [Commands and states](commands-and-states.md)
