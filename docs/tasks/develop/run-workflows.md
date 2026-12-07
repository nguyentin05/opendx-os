---
title: Run workflows
description: Declare, deploy, and debug application flows executed by Kestra.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
---

# Run workflows

Goal: declare a workflow in an application package, deploy it, and trace an
event through it.

An application package ships no code. Its workflows are Kestra flows in
`workflows/*.yaml`. The Operator deploys them, and cap-process feeds them durable
events.

[Workflows and events](../../concepts/building-blocks/workflows-and-events.md)
explains how commands, events, and effects fit together.
The [approval workflow tutorial](../../tutorials/approval-workflow.md) builds a
complete flow step by step.

## Declare a workflow

Add a flow file to the application package and reference it from
`spec.workflows`. The flow must:

- use the manifest's workflow id and the `dxos.apps.<app_id>` namespace;
- declare exactly one webhook trigger keyed by `DXOS_WEBHOOK_KEY`;
- use only `If`, `http.Request`, and `Log` tasks;
- call effects with `POST` to
  `{{ secret('DXOS_PROCESS_URL') }}/api/cap/process/effects/work-item`, the only
  effect route.

The webhook body is the `command.committed` event defined in
`contracts/events-v1.schema.json`; a flow branches on its fields, such as
`trigger.body.payload.command`.

The Operator refuses scripts, containers, schedules, and requests to other
hosts, and leaves the package out until its flow is acceptable.

## Deploy and repair

The Operator deploys flows during reconcile and records each one in
`core.app_workflows`. A changed workflow file is redeployed without reinstalling
the application. A flow deleted, disabled, or edited in Kestra is put back from
the recorded definition on the next pass. Removing a workflow from the manifest
or uninstalling the application deletes the flow and its row.

Without a workflow engine configured, the Operator installs applications and
leaves workflows alone.

## Follow an event

`core.app_workflows` is the route. cap-process sends a persisted event to the one
flow of the event's application that subscribes to its type. The destination never
comes from the event or its caller. If no flow is recorded, the event stays in the
outbox and is retried with backoff.

A flow calls back with `{"event_id", "step_name"}` using the workflow service
credential, not a user token. The effect is resolved from the persisted event and
the manifest and runs at most once per event and step.

A request step that sets no `retry` of its own is deployed with an exponential
retry policy, so a short cap-process outage doesn't fail the execution. An
event whose declared step hasn't run 5 minutes after delivery is put back in the
outbox and delivered again with the same event ID, up to 10 delivery attempts. A
step that already ran isn't repeated. The exact policy and the query for events
that ran out of attempts are in
[workflow events](../../reference/api/events.md).

Effects on one record follow event order, not the order in which workers call
back; see [runtime rules](../../reference/runtime-rules.md#identity-roles-and-commands).

## Debug

1. Follow the Operator and cap-process logs:

    ```bash
    docker compose -f deploy/compose/compose.yaml logs -f operator
    docker compose -f deploy/compose/compose.yaml logs -f cap-process
    ```

2. Check that the package was accepted and that `core.app_workflows` has a row.
3. Check that the flow exists in Kestra with the expected namespace and ID.
4. Check that the outbox row has no `last_error`, or that the error names a
   refused destination.
5. Check that the event ID and step name match the flow's callback payload.

The full contract is in
[workflow deployment and events](../../reference/api/events.md).
