---
title: Control plane
description: The Operator, reconcile, upgrade rules, and the Kubernetes controller.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Control plane

The `dxos-operator` is the control plane. It turns application packages into
database tables, grants, Hasura metadata, Kestra flows, and a published registry
row. It works out of band: no user request waits for it, and installed
applications keep serving while it is stopped.

The `dxos-operator` command-line tool offers `validate`, `plan`, `apply`,
`reconcile`, `export-crd`, and `version`
([command reference](../../reference/cli/dxos-operator.md)).
`validate` and `plan` have no side effects. Under Compose, the `operator`
service runs `reconcile --dir /apps` every 30 seconds by default
(`OPERATOR_RECONCILE_INTERVAL`). An audit verification command is not
implemented. Runtime consumers read published configuration without calling the
Operator for each request.

## Why the control plane is separate

Generating DDL and permissions is slow, needs administrator credentials, and can
fail halfway. Keeping it out of the request path means:

- runtime services connect with database roles that cannot change schemas,
  while the Operator alone holds the rights to;
- a failed or interrupted change never leaves users on a half-applied version,
  because only a finished apply publishes a new registry row;
- the same planner and applier serve the command-line tool, the Compose loop,
  and the Kubernetes controller.

## How one apply runs

```mermaid
sequenceDiagram
    autonumber
    participant OP as Operator
    participant DB as PostgreSQL
    participant H as Hasura
    participant K as Kestra

    OP->>DB: take the apply lock (one apply at a time)
    OP->>DB: record the attempt in core.app_deployments (Applying)
    OP->>DB: compare live tables with the manifest
    alt incompatible change
        OP->>DB: attempt Failed, last_error set, previous version still Ready
    else compatible
        OP->>H: export a metadata snapshot
        OP->>DB: run DDL, revoke grants the plan does not declare
        OP->>H: drop undeclared permissions, apply declared metadata
        Note over OP,H: on error, restore the snapshot and record Failed
        OP->>DB: one transaction: core.apps Ready, roles, capabilities, attempt Ready
        OP->>K: deploy the declared flows, record them in core.app_workflows
    end
```

A first install writes the `core.apps` row as `Applying` and ends `Ready` or
`Failed`. An upgrade keeps the row `Ready` on the previous version until the
final transaction commits; a failure records `last_error` and leaves the old
version serving. Applies from several Operators serialize on one PostgreSQL
advisory lock, so two of them never interleave grants or metadata.

## Reconcile

Reconcile uses the active manifest set to add missing configuration and revoke
excess configuration within managed resources and roles. When several
applications share `core.*`, their combined permissions must stay valid:
reconciling one application must not remove another's grants.

The Operator plans global resources (domain tables, triggers, Hasura metadata)
from the active application definitions in `core.apps`, never from a single
deployment registry. Unpublishing one application does not remove another application's
grants.

Under Compose, each pass installs every new or changed package on its own, so
one refused package does not hold back the others. The loop retries a refused
package that has not changed after 10 minutes. The next pass uninstalls an
installed application whose package was removed from the directory, unless some
package in the directory is invalid, because an unreadable package may be the
installed application being edited.

Before applying, the Operator compares each live domain table with its manifest.
A new nullable column converges automatically; a type or nullability change,
a new required column, or an undeclared live column blocks publication with a
structured error while the previous version keeps serving. A removed state
still used by records is refused the same way. CHECK constraints are not
compared yet.

## AI administration

The Operator does not manage AI providers and models. A current platform
operator (`role_operator`) manages the installation's providers, immutable model revisions, active slots,
and two hosted knowledge switches in Workspace AI Management, and the
Tier 2 runtime applies those decisions at dispatch time. The Operator publishes
application packages, including their knowledge sources, and
`dxos-knowledge-dispatcher` delivers knowledge publication events from the Core
outbox. See the [AI administration guide](../../tasks/administer/ai-models.md).

## Install, upgrade, and uninstall

After an application's DDL and Hasura metadata succeed, install writes the
`core.apps` row (`Ready`), its roles in `core.roles`, and its capabilities in
`core.app_capabilities` in one transaction. `core.app_deployments` records each
attempt. A failed upgrade keeps the previous version `Ready` and
records `last_error`; a failed first install leaves the row `Failed`.

An upgrade may add a table, a nullable column, or a state. A table that is no
longer declared loses its Hasura permissions and keeps its rows. A changed type
or nullability, a new required column, a column that is no longer declared, or a
removed state still used by records refuses the upgrade.

Uninstall marks the row `Removed`, drops Hasura permissions, retires packaged
knowledge, releases capabilities, and deletes the application's flows. Uninstall
keeps domain tables, data, roles, and role assignments. Gateway routes are
static (`platform/apisix/apisix.yaml`) and do not change per application.
Deleting domain data is a separate operation that requires an explicit retention
policy and authorized scope.

## Example: upgrading procurement

Procurement `0.3.0` is installed and serving. A developer adds a nullable
`delivery_date` column to `domain.procurement_requests`, lists it in the
requester's `insert` and `update` columns and in `ui.formFields`, and raises the
version. `dxos-operator plan` prints the generated DDL and permissions without
changing anything. The next reconcile pass adds the column, applies the new
permissions, and publishes the definition; from then on the App Shell shows the
field on the request form.

If the developer instead changed `quoted_amount` from `numeric(14,2)` to `text`,
the comparison before apply would refuse the package with a structured error.
Requesters, managers, and finance would keep working on `0.3.0`, and
`core.app_deployments` would show the failed attempt.
[Upgrade an application](../../tasks/develop/upgrade-an-application.md) covers
the steps.

## Kubernetes controller

On Kubernetes, the `dxos-controller` binary reconciles cluster-scoped
`DXApplication` resources with the same planner and applier as the
`dxos-operator` command-line tool and reports progress in status conditions
([ADR 0004](../../adr/0004-kubernetes-crd-operator.md)). See
[Deploy on Kubernetes](../../tasks/operate/deploy-kubernetes.md). The
command-line tool keeps working without a cluster.

A resource overrides the controller's drift-repair period (5 minutes by default,
`--requeue-interval`) with `spec.interval` and pauses its own reconciliation with
`spec.suspend`; deleting a suspended resource still runs, so an uninstall is not
delayed. Setting or changing the `dxos.io/reconcileAt` annotation requests an
immediate reconciliation, and `status.lastHandledReconcileAt` reports the handled
value. `--reconciliation-timeout` (10 minutes by default) bounds one
reconciliation (converge or uninstall), and the controller emits transitions as
Kubernetes events. Failed reconciliations retry up to ten times a
second apart, then back off to one attempt per minute while the failure stays
reported in conditions. `--concurrency` lets the controller reconcile
several resources at once, and their applies serialize on the database lock.

## Drift repair

Every reconcile, including the periodic requeue of a `Ready` resource and each
`reconcile` pass under Compose, compares the installation with the plan in both
directions. It covers the Hasura metadata (tracked tables, relationships, and
permissions) and the PostgreSQL privileges on the application's tables:

- a declared permission or grant that is missing, or a permission that differs,
  is applied again;
- on an application table, a Hasura permission for a role or of a kind the plan
  does not declare is dropped;
- on an application table, a privilege the plan does not declare, held by any
  role other than the table owner (`PUBLIC` included), is revoked, as is a grant
  option. Column privileges are compared too.

Only the plan grants on application tables, so a role the plan does not know
loses its privileges there. Shared Core and capability tables are not compared.
When the registry already holds the definition, the check costs one metadata
export and one catalog query per reconcile, and only a difference triggers an
apply. Each repair is logged (`repairing drift` and `repaired drift`, with the
object and privilege of each difference) and recorded as a `DriftRepaired`
event. Repeated repairs of one resource form an event series that keeps the
first repair's note; the log names every repair.

The same passes keep Kestra in line: they restore a flow that was deleted,
disabled, or edited in the engine from the definition recorded in
`core.app_workflows`.

## What guarantees you get

- Users get either the previous published version or the new one, never a
  partly applied plan.
- The Operator refuses an incompatible schema change before it changes anything.
- The next pass repairs permissions and grants that drift from the manifests in
  either direction.
- Uninstalling never deletes domain data.

## Limits

- DDL runs before the final transaction. If a later step fails, added tables or
  columns stay in place, unused by the previous version; Hasura metadata is
  restored from the snapshot.
- CHECK constraints are not compared, so a changed `check` in the manifest is not
  detected as drift.
- Shared Core and capability tables are outside drift repair.
- There is no data migration step: a change that needs one is refused, not
  converted.

## Related

- [Manifest lifecycle](../../reference/manifest/lifecycle.md) for the exact
  states and refusals
- [`dxos-operator` command reference](../../reference/cli/dxos-operator.md)
- [Upgrade an application](../../tasks/develop/upgrade-an-application.md) and
  [Troubleshooting](../../tasks/operate/troubleshooting.md#an-application-is-missing-or-not-ready)
- [Applications](../building-blocks/applications.md)
