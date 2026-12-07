---
title: Upgrade an application
description: Change an installed application's package and roll the new version out safely.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
---

# Upgrade an application

Goal: change an installed application and roll the new version out without
interrupting it.

An upgrade is a new definition of an installed application: you edit its
package and raise `metadata.version`, and the Operator converges the database,
Hasura, the registry, and the workflows to it. The previous version keeps
serving until the new one is fully applied. The Operator refuses an upgrade that
it can't apply without a data migration.

The Operator compares whole definitions, not version numbers. It applies any
change to the manifest, a workflow file, or the knowledge policy, and
`metadata.version` is free text that is never ordered. Raise it anyway, so that
the registry, the deployment history, and `status.activeVersion` say which
definition is serving.

## Check that the change is allowed

The Operator compares the new manifest with the live tables before it changes
anything.

| Change | Result |
| --- | --- |
| Add a table | Created |
| Add a nullable business column | Added with `ALTER TABLE ... ADD COLUMN` |
| Add a state machine to a plain table | Allowed: `status` is added with the new initial state as its default |
| Add a state, a command, or a transition | Allowed; the `status` CHECK is rewritten to list exactly the declared states |
| Remove a state that no record uses | Allowed |
| Change access rules, record filters, shared access, UI, labels | Applied; Hasura permissions and table grants are regenerated, and permissions and grants the plan doesn't declare are removed |
| Add a role | Registered |
| Remove a role | The role and its assignments are deleted |
| Stop declaring a table | Its Hasura permissions are dropped; the table and its rows are kept |
| Add, change, or remove a workflow | Deployed, redeployed, or deleted in Kestra after the new definition is installed |
| Add a capability | Allowed when the capability is enabled |
| Change a column's type | **Refused** |
| Change a column's nullability | **Refused** |
| Add a `NOT NULL` business column to an existing table | **Refused** |
| Remove a column from the manifest (it still exists in the table) | **Refused** |
| Remove a state that records still use | **Refused** |
| Add `cap-hr` to an application whose tables exist, or turn an existing table into a child table | **Refused**: the new system column (`org_unit_id`, or the parent column) has no default for existing rows |
| Declare a role, or a table, that another application or the platform owns | **Refused** |
| Declare a capability that isn't enabled | **Refused** |

A refused schema change reports every problem, for example
`schema of domain.equipment_loans cannot be converged without data migration:
column "return_date" nullable=false, manifest declares nullable=true`.

A changed `check` expression on an existing column is neither refused nor
applied: the column keeps the constraint it was created with. The rules come
from the Operator planner; see also
[manifest lifecycle](../../reference/manifest/lifecycle.md).

## Prepare the new version

1. Edit the package: the manifest, and the workflow files if they change.
2. Raise `metadata.version`, for example from `0.1.0` to `0.2.0`.
3. Validate and review the plan:

    ```bash
    go -C operator run ./cmd/dxos-operator validate ../apps/<app>/manifest.yaml
    go -C operator run ./cmd/dxos-operator plan ../apps/<app>/manifest.yaml
    go -C operator run ./cmd/dxos-operator plan -format hasura ../apps/<app>/manifest.yaml
    ```

    Expected result: `Valid manifest: <app_id> (v0.2.0)`. `plan` prints the
    full definition (the `CREATE TABLE IF NOT EXISTS` statements, constraints,
    triggers, and grants), not the difference against the installed version. The
    schema comparison above runs only when the Operator applies the package, so
    check your change against the table before you apply it.

## Apply on Compose

The `operator` service installs exactly the packages in `OPERATOR_APPS_DIR`
(default `./apps`, mounted read-only) and checks them every
`OPERATOR_RECONCILE_INTERVAL` (default `30s`).

1. Replace the files of the package in place, for example
   `cp new/manifest.yaml apps/<app>/manifest.yaml`. Don't delete the package
   directory first: a pass that finds no package uninstalls the application
   (its data and roles are kept, but it stops serving until the package is
   back).
2. Follow the Operator:

    ```bash
    docker compose -f deploy/compose/compose.yaml logs -f operator
    ```

    Expected result within one interval: a `reconciled` line with
    `installed=[<app_id>]`, and `workflows=[...]` when a flow changed.

3. Check the registry and the deployment history:

    ```bash
    docker compose -f deploy/compose/compose.yaml exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
      "SELECT version, status, last_error FROM core.apps WHERE app_id = '\''<app_id>'\''" -c \
      "SELECT version, status, last_error, started_at, completed_at FROM core.app_deployments WHERE app_id = '\''<app_id>'\'' ORDER BY started_at DESC LIMIT 5"'
    ```

    Expected result: `core.apps` shows the new version `Ready` with no
    `last_error`, and the latest `core.app_deployments` row for that version is
    `Ready` with a `completed_at`.

If the Operator refuses the upgrade, you see a `reconcile problems` line in the
log, a `Failed` deployment row with the reason in `last_error`, and the same
reason in `core.apps.last_error` while the row stays `Ready` at the previous
version. Fix the package. The Operator tries a changed package again on the next
pass, and an unchanged refused package after 10 minutes. It retries an error
that isn't about the definition, such as an unreachable Hasura, on the next
pass.

Without the `operator` service, `dxos-operator apply apps/<app>/manifest.yaml`
applies one package with the same rules and prints
`Applied application <app_id> (v<version>)`
([command-line environment](../../reference/cli/dxos-operator.md#environment)).

## Apply on Kubernetes

On Kubernetes, an application is a cluster-scoped `DXApplication` resource whose
name is the `app_id` with `_` replaced by `-`.

1. Publish the new package:

    ```bash
    go -C operator run ./cmd/dxos-operator export-crd ../apps/<app> | kubectl apply -f -
    ```

2. Wait for the new generation and read the result:

    ```bash
    kubectl wait dxapplication/<name> --for=condition=Ready
    kubectl get dxapplication <name> -o wide
    kubectl get dxapplication <name> -o jsonpath='{.status.activeVersion}{"\n"}'
    kubectl events --for dxapplication/<name>
    ```

    Expected result: `Ready=True` with reason `InSync`, `observedGeneration`
    equal to the resource's `generation`, `status.activeVersion` equal to the
    new version, and an `Applied` event `applied version <version>`.

The conditions say where an upgrade stopped:

| Condition | `False` means | Reason |
| --- | --- | --- |
| `Valid` | The spec failed validation, conflicts with another application, or the registry refused it | `InvalidSpec`, `PlanConflict`, `RegistryConflict` |
| `SchemaInSync` | A schema change needs a data migration | `SchemaBlocked` |
| `PermissionsInSync` | DDL or Hasura metadata couldn't be applied | `ApplyFailed` |
| `Published` | `core.apps` wasn't updated; the message says `previous version kept` | `ApplyFailed` |
| `RolesInSync` | The role definitions couldn't be copied to Keycloak; the installed version keeps serving | `KeycloakUnavailable` |
| `Ready` | Any of the above, or the workflows couldn't be deployed | `NotReady`, `WorkflowsNotDeployed` |

Each failure is also emitted as a Warning event (`SpecInvalid`,
`PlanConflict`, `RegistryConflict`, `SchemaBlocked`, `ApplyFailed`,
`WorkflowsNotDeployed`, or `RolesSyncFailed`), and `status.activeVersion` keeps
the previous version. A client role of `dxos-runtime` that does not match
`^role_` is removed and reported per role as `ForeignRoleRemoved`, because such
a role would grant the access it names in Hasura.
The controller retries a failed reconciliation within seconds a few times, then
about once a minute. To retry at once after fixing the cause, set or
change the `dxos.io/reconcileAt` annotation
([controller flags](../../reference/cli/dxos-operator.md#dxos-controller-flags)).

## What happens to data and running work

- Existing rows are never rewritten. New nullable columns are empty in old
  rows, and a new `status` column takes the initial state.
- A record in a state the new version no longer offers a command for keeps that
  state. Plan the transitions so that such records can still finish.
- cap-process reads the definition from `core.apps` on each command, so the
  next command after the registry commit uses the new rules. A command that
  arrives during the upgrade runs under the previous definition.
- New workflow files are deployed only once the new definition is installed.
  Until then, the previous flows keep receiving events.
- A revocation stops GraphQL data access at once; a new grant reaches GraphQL at
  the next token refresh (at most 5 minutes, or at once with **Làm mới quyền**),
  and cap-process and cap-hr within `ROLE_CACHE_TTL` (default `5s`; Compose
  doesn't pass it to cap-process, which always uses `5s`).

## Roll back

There is no version-to-version rollback command. Choose the action that fits
what happened:

| Situation | What to do |
| --- | --- |
| The upgrade was refused | Nothing changed. Fix the package, or restore the previous package files: a definition identical to the installed one causes no work |
| The upgrade applied, and you want the old behavior | Roll forward: publish a newer version that restores the old rules, UI, commands, and workflows. Keep any column or table the upgrade added and any state records now use, because removing them is refused |
| The upgrade failed after its DDL ran (an error from Hasura or the database, not a refusal) | Hasura metadata is restored from the snapshot taken before the apply and the registry keeps the previous version, but added columns stay in the table. Fix the cause and apply the new version again; returning to the old manifest is refused until it declares those columns |
| Data must go back to an earlier point | Restore the whole installation from a backup ([Backup and restore](../operate/backup-restore.md)); this affects every application |

To take an application out of service instead, remove its package (Compose) or
delete its `DXApplication` (Kubernetes). The registry row becomes `Removed`, its
permissions and flows are removed, and its tables, data, roles, and role
assignments are kept for a later reinstall.

## Related

- [Manifest schema](../../reference/manifest/schema.md) and
  [lifecycle](../../reference/manifest/lifecycle.md)
- [Ownership and versions](../../concepts/data/ownership-and-versions.md)
- [Run workflows](run-workflows.md)
- [Control plane](../../concepts/architecture/control-plane.md)
