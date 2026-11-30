---
title: Control plane
description: The Operator, reconcile, upgrade rules, and the Kubernetes controller.
diataxis: explanation
audience: [platform-developer, operator]
status: active
owner: platform
last_reviewed: 2026-11-29
---

# Control plane

The `dxos-operator` is the control plane. It plans and applies application
configuration out of band; it is not on the synchronous request path.

The `dxos-operator` CLI offers `validate`, `plan`, `apply`, `reconcile`,
`export-crd` and `version` ([CLI reference](../reference/cli/dxos-operator.md)).
`validate` and `plan` have no side effects. Under Compose, the `operator`
service runs `reconcile --dir /apps --interval 30s`; a package removed from the
directory is uninstalled by the next pass. An audit verification command is not
implemented. Configuration progresses through
`Pending -> Applying -> Ready | Failed`, with manifest versions and structured
errors. Only ready configuration is published; a failed update keeps the
previous version serving. Runtime consumers read published configuration
without calling the Operator for each request.

## Reconcile

Reconcile adds missing and revokes excess configuration within managed resources
and roles, using the active manifest set. Multiple applications sharing `core.*`
require combined valid permissions; reconciling one application must not remove
another's grants.

Global resources (domain tables, triggers, Hasura metadata) are planned from the
active application definitions in `core.apps`, never from a single deployment
registry. Unpublishing one application does not remove another application's
grants.

Before applying, the Operator compares each live domain table with its manifest.
Adding a nullable column is converged automatically; a type or nullability change,
a new required column, or an undeclared live column blocks publication with a
structured error while the previous version keeps serving. A removed state
still used by records is refused the same way. CHECK constraints are not
compared yet.

## AI administration

A current Platform Admin manages the installation's providers, immutable model
revisions, active slots and two hosted knowledge switches in Workspace AI
Management. The Tier 2 runtime applies those decisions at dispatch time. The
Go Operator continues to publish application packages and the dispatcher
delivers notifications from the Core outbox.
[AI administration guide](../guides/knowledge/models.md).

## Install, upgrade, and uninstall

Installing an application writes, in one transaction after its DDL and Hasura
metadata succeed, the `core.apps` row (`Ready`), its roles in `core.roles`, and
its capabilities in `core.app_capabilities`. Each attempt is recorded in
`core.app_deployments`. A failed upgrade keeps the previous version `Ready` and
records `last_error`; a failed first install leaves the row `Failed`.

An upgrade may add a table, a nullable column, or a state. A table that is no
longer declared loses its Hasura permissions and keeps its rows. A changed type
or nullability, a new required column, a column that is no longer declared, or a
removed state still used by records refuses the upgrade.

Uninstall marks the row `Removed`, drops Hasura permissions, retires packaged
knowledge, releases capabilities, and deletes the application's flows. Domain
tables, data, roles, and role assignments are kept. Gateway routes are static
(`platform/apisix/apisix.yaml`) and are not changed per application. Deleting domain data is a separate operation requiring
an explicit retention policy and authorized scope.

## Kubernetes controller

On Kubernetes, the `dxos-controller` binary reconciles cluster-scoped
`DXApplication` resources with the same planner and applier as the
`dxos-operator` CLI and reports
progress in status conditions. See
[installation](../operations/installation.md#kubernetes-operator-development-cluster).
The CLI keeps working without a cluster.

A resource overrides the controller's drift-repair period with `spec.interval`
and pauses its own reconciliation with `spec.suspend`; deleting a suspended
resource still runs so an uninstall is not delayed. Setting or changing the
`dxos.io/reconcileAt` annotation requests an immediate reconciliation; the
handled value is reported in `status.lastHandledReconcileAt`. One reconciliation
(converge or uninstall) is bounded by `--reconciliation-timeout`, and
transitions are emitted as Kubernetes events. Failed reconciliations retry
quickly a few times, then back off to one attempt per minute while the failure
stays reported in conditions; `--concurrency` allows several resources to be
reconciled at once, and their applies serialize on a database lock.

## Drift repair

Every reconcile, including the periodic requeue of a `Ready` resource and each
`reconcile` pass under Compose, compares the installation with the plan in both
directions. It covers the Hasura metadata (tracked tables, relationships and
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

For the exact lifecycle rules, see [Manifest lifecycle](../reference/manifest/lifecycle.md).
