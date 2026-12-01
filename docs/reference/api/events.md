---
title: Workflow deployment and events
description: How flows are deployed, routed events, and workflow effect callbacks.
diataxis: reference
status: active
last_reviewed: 2026-11-30
---

# Workflow deployment and events

This page is the contract for how application flows are deployed, how events
reach them, and how flows call back. For the model behind it, see
[workflows and events](../../concepts/building-blocks/workflows-and-events.md).

## Workflow deployment

An application's flows are Kestra flows in its package (`workflows/*.yaml`). The
Operator deploys them; you upload nothing by hand, and no service restarts.

**What a flow may contain.** An application package ships no code, so the
Operator refuses a flow it cannot reason about:

- `id` equals the workflow id of the manifest and `namespace` is
  `dxos.apps.<app_id>`, so an application cannot replace another's flow;
- exactly one trigger, the webhook keyed by `{{ secret('DXOS_WEBHOOK_KEY') }}`;
- tasks of type `io.kestra.plugin.core.flow.If`,
  `io.kestra.plugin.core.http.Request`, and `io.kestra.plugin.core.log.Log` only;
- a request is a `POST` to
  `{{ secret('DXOS_PROCESS_URL') }}/api/cap/process/effects/work-item`, the only
  effect route.

The webhook body is the `command.committed` event that
`contracts/events-v1.schema.json` defines; a flow tests its fields, such as
`trigger.body.app_id` and `trigger.body.payload.command`.

The Operator deploys every request that sets no `retry` of its own with an
exponential retry policy (6 attempts, 5 s apart at first and up to 1 min apart,
3 min at most), so a short cap-process outage does not fail the execution.

The Operator refuses scripts, containers, schedules, and requests to any other
host, and leaves the package out until its flow is acceptable.

**Deployment and repair.** When the Operator is given a workflow engine
(`KESTRA_URL`, `KESTRA_USER`, `KESTRA_PASSWORD`), every reconcile pass makes the
engine hold the flows of the installed applications and records each one in
`core.app_workflows` (`app_id`, `workflow_id`, `namespace`, `flow_id`, the
deployed `definition`, and the engine's `revision`). The Operator redeploys a
changed workflow file without reinstalling the application, and restores a flow
that was deleted, disabled, or edited in the engine from the recorded definition.
Uninstalling an application or dropping a workflow from its manifest deletes
the flow and its row. Without an engine the Operator installs applications and
leaves workflows alone.

**Routing events.** `core.app_workflows` is the route. cap-process sends a
persisted event to the webhook of the flow recorded for the one workflow of the
event's application that subscribes to its type:
`<KESTRA_URL>/api/v1/executions/webhook/<namespace>/<flow_id>/<KESTRA_WEBHOOK_KEY>`.
The destination never comes from the event or its caller. While the flow is not
recorded yet, the application is not installed, or the engine refuses, the event
stays in the outbox and is retried with backoff; `last_error` keeps the reason
without the destination. An event of an application that declares
no workflow for it is closed with the note "no workflow subscribes to this
event". Several subscribers for one event type are an error, not a choice.

**Calling back.** A flow asks cap-process to run an effect with
`{"event_id", "step_name"}`. The workflow engine is a service, not a person: it
has no Keycloak login and authenticates with the workflow service credential
(`WORKFLOW_SERVICE_TOKEN`, the Kestra secret `DXOS_WORKFLOW_TOKEN`) as a bearer
token. With it the caller acts as the platform's workflow service account, a
`core.users` row seeded with `role_workflow`, which is the actor of the work
items and audit rows it creates. The credential only allows what installed
applications declare: the effect is resolved from the persisted event and the
manifest, and runs at most once per event and step. The gateway does not route
the effect endpoints.

**Effects that did not run.** An engine that accepted an event has not
necessarily run its effects: the execution can fail, or stop for good when the
engine stops while it runs. Every 30 s cap-process looks for delivered
events, older than 5 minutes, that miss a step their application declares for
the event's command (no `cap_process.processed_workflow_steps` row), at most 50
at a time, and puts each back in the outbox (`pending`, `last_error` "workflow
effect missing; delivering again"). The publisher sends it again with the same
event id; a step that already ran is not repeated. After 10 delivery attempts
the event stays `delivered` with `last_error` "workflow effect missing after the
last delivery attempt", and cap-process logs an error with the event id. The
events in that state:

```sql
SELECT id, app_id, attempt_count, delivered_at FROM core.outbox_events
 WHERE last_error = 'workflow effect missing after the last delivery attempt';
```

Setting such an event back to `pending`, with `last_error` and `delivered_at`
cleared and a lower `attempt_count`, delivers it again once the cause is fixed.

| Setting | Used by | Meaning |
| --- | --- | --- |
| `KESTRA_URL`, `KESTRA_USER`, `KESTRA_PASSWORD` | operator, cap-process | Base URL and basic credentials of the engine |
| `KESTRA_WEBHOOK_KEY` | cap-process, Kestra (`DXOS_WEBHOOK_KEY`) | Key of the webhook trigger of application flows |
| `WORKFLOW_SERVICE_TOKEN` | cap-process, Kestra (`DXOS_WORKFLOW_TOKEN`) | Workflow service credential, at least 32 characters |
| `DXOS_PROCESS_URL` (Kestra secret) | Kestra | Where flows reach cap-process inside the network |
