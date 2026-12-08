---
title: Your first application
description: Build a Tier 3 package with a table, a role, a command, and a screen.
diataxis: tutorial
status: active
last_reviewed: 2026-11-30
---

# Your first application

Goal: add a declarative application and open it in the Workspace UI.

In this tutorial, you write a manifest, validate it, install it, grant a role,
and run its command. You don't write backend code or change Tier 1 or Tier 2.

## Before you begin

- The Compose stack is running ([Installation](../get-started/installation.md))
  and the demo organization is seeded with `scripts/seed-demo.py seed`
  ([Quickstart](../get-started/quickstart.md)). You use two demo accounts:
  `quan.tri`, the platform operator who grants the role, and `an.nguyen`, who
  uses the application.
- A checkout of the repository. Run every command on this page from its root.
- Go 1.27.4 or later, the version in `operator/go.mod`. With an older Go, keep
  the default `GOTOOLCHAIN=auto` so that `go` downloads the right version.
- If the package model is new to you, read
  [Applications](../concepts/building-blocks/applications.md).

You build `visitor_log`, a visitor log with one table, one role, and one
command. The [manifest schema](../reference/manifest/schema.md) is the contract.
`apps/procurement` is the fullest sample (a process table, a plain table, a child
table, attachments, a workflow, and knowledge). `apps/process-fixture` is the
smallest sample with a workflow.

## 1. Lay out the package

Write the package outside `apps/`. The Compose `operator` service installs every
package in `apps/` within 30 seconds, even a half-written one, so you copy the
package there only when it is complete and reviewed.

```bash
mkdir -p ~/opendx-apps/visitor-log
```

A package has this layout:

```text
<app>/
├── manifest.yaml          # required
├── workflows/<flow>.yaml  # optional Kestra flows named in spec.workflows
└── knowledge/*.md|*.pdf   # optional sources named in spec.knowledge (needs cap-ai)
```

Only `manifest.yaml` is required. This application has no workflow.

## 2. Declare the manifest

Create `~/opendx-apps/visitor-log/manifest.yaml`:

```yaml
apiVersion: dxos.io/v1alpha1
kind: DXApplication
metadata:
  name: visitor_log
  displayName: Sổ khách
  version: 0.1.0
spec:
  capabilities:
  - cap-process
  roles:
  - name: role_visitor_log_receptionist
    description: Ghi nhận khách đến
  sharedAccess:
  - table: core.users
    roles: [role_visitor_log_receptionist]
    columns: [id, display_name]
  tables:
  - name: domain.visitor_entries
    columns:
    - name: visitor_name
      type: text
      nullable: false
      check: length(trim(visitor_name)) > 0
    access:
      select:
      - role: role_visitor_log_receptionist
        scope: organization
        columns: [id, created_by, visitor_name, status, version, updated_at]
      insert:                       # insert rules take no scope
      - role: role_visitor_log_receptionist
        columns: [visitor_name]
    stateMachine:
      initial: OPEN
      editableStates: [OPEN]        # required, even with no update rule
      terminalStates: [CLOSED]
      commands:
      - name: close
        from: [OPEN]
        to: CLOSED
        allowedRoles: [role_visitor_log_receptionist]
    ui:
      title: Khách đến
      listColumns: [visitor_name, status, version, updated_at]
      formFields:
      - name: visitor_name
        label: Tên khách
        type: text
        required: true
      actions: [close]
      stateLabels: {OPEN: Đang ở, CLOSED: Đã về}
      actionLabels: {close: Ghi nhận ra về}
```

What each section declares:

1. `metadata`: `name` becomes the `app_id` (lowercase letters, digits, and `_`),
   plus `displayName` and `version`.
2. `spec.capabilities`: always `cap-process`. Add `cap-hr` for departments and
   the `department` scope, `cap-work` for work items, and `cap-ai` for knowledge.
3. `spec.roles` (required): every role the app uses, named `role_<app>_<role>`
   by convention, with a Vietnamese `description` that the Workspace UI shows.
4. `spec.sharedAccess`: the shared tables and columns a role reads, here
   `table: core.users` with `columns: [id, display_name]`.
5. `spec.tables` (required), for each table:
    - its business columns and foreign keys. The platform adds `id`,
      `created_by`, `status`, `version`, and the timestamps.
    - per-role `access` rules. `select`, `update`, and `delete` rules take a
      scope (`own`, `department`, or `organization`) and an optional
      `recordFilter`. `insert` rules take no scope; the database stamps the
      creator.
    - a `stateMachine` that lists the states and commands of a process table.
      `editableStates` is required.
    - `ui`: list columns, form fields, and the Vietnamese labels of states and
      actions.

    A process table can also declare `attachments` for files that must be
    scanned clean. Rows that are part of another record, such as the lines of
    a request, go in a child table with `belongsTo`.

6. `spec.workflows`, if commands open or close work items. See
   [running workflows](../tasks/develop/run-workflows.md) and
   [Build an approval workflow](approval-workflow.md).

Keep thresholds and business handling in declarations and workflows. Adding an
app must not add an app-name branch to shared capabilities, the UI, or bootstrap
DDL. `make check-architecture` refuses such a branch.

## 3. Validate and review the plan

Run the read-only Operator commands:

```bash
go -C operator run ./cmd/dxos-operator validate ~/opendx-apps/visitor-log/manifest.yaml
go -C operator run ./cmd/dxos-operator plan ~/opendx-apps/visitor-log/manifest.yaml
go -C operator run ./cmd/dxos-operator plan -format hasura ~/opendx-apps/visitor-log/manifest.yaml
```

Expected result:

- `validate` prints `Valid manifest: visitor_log (v0.1.0)`.
- `plan` prints the DDL: a `domain.visitor_entries` table whose `status`
  column has `DEFAULT 'OPEN'` and a `CHECK` that lists `OPEN` and `CLOSED`,
  plus the owner, version, and audit triggers.
- `plan -format hasura` prints the permissions of
  `role_visitor_log_receptionist`.

`validate` and `plan` change nothing. If `validate` refuses the manifest, its
error names the offending value, such as a role, table, capability, or workflow
effect. Fix it and run `validate` again.
`validate` checks the manifest only; it doesn't read the files in `workflows/`.
`apply` and the reconcile pass load and check each workflow file, and refuse the
package before any change when a flow isn't acceptable.

## 4. Install

Install the package with the method that matches your stack:

- **Compose:** copy the package into `apps/` (or `OPERATOR_APPS_DIR`):

    ```bash
    cp -r ~/opendx-apps/visitor-log apps/
    docker compose -f deploy/compose/compose.yaml logs -f operator
    ```

    The `operator` service installs it on its next pass, at most
    `OPERATOR_RECONCILE_INTERVAL` (default `30s`) later, and logs a
    `reconciled` line with `installed=[visitor_log]`. Editing the package in
    `apps/` upgrades the app, and removing it uninstalls the app.

- **Without Compose:**
  `go -C operator run ./cmd/dxos-operator apply ~/opendx-apps/visitor-log/manifest.yaml`
  with the [Operator environment](../reference/cli/dxos-operator.md#environment).
- **Kubernetes:**
  `go -C operator run ./cmd/dxos-operator export-crd ~/opendx-apps/visitor-log | kubectl apply -f -`
  ([installation](../tasks/operate/install-compose.md#kubernetes-operator-development-cluster)).

Check the registry:

```bash
docker compose -f deploy/compose/compose.yaml exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
  "SELECT app_id, version, status, last_error FROM core.apps WHERE app_id = '\''visitor_log'\''"'
```

Expected result: `visitor_log | 0.1.0 | Ready` with an empty `last_error`. If
the Operator refuses the package, it records the reason in `last_error`. An
upgrade that can't be applied leaves the previous version serving
([lifecycle](../reference/manifest/lifecycle.md)).

## 5. Grant the role and use the app

1. Open the Workspace UI at <http://localhost:5173> and sign in as `quan.tri`.
2. Open **Người dùng & quyền** (Users and permissions), find `an.nguyen`, and
   choose **Mở** (open) on the row.
3. In **Vai trò để cấp** (role to grant), pick
   `role_visitor_log_receptionist`, and choose **Cấp vai trò** (grant role).
   Expected result: the role appears under **Ứng dụng visitor_log**.
   [Users and roles](../tasks/administer/users-and-roles.md) covers the other
   options.
4. Sign out and sign in as `an.nguyen`. Under **Ứng dụng** (Applications),
   open **Sổ khách**; if it isn't listed yet, choose **Làm mới quyền** (refresh
   permissions). The app appears with no rebuild.
5. Open **Khách đến**, choose **Tạo mới** (create), fill in **Tên khách**, and
   choose **Lưu hồ sơ** (save record). Expected result: the entry is
   **Đang ở** at version `1`.
6. Choose **Mở** on the entry, then **Ghi nhận ra về**, then
   **Xác nhận Ghi nhận ra về** in the dialog. Expected result: the entry is
   **Đã về** at version `2`, and it offers no more commands.

### For reviewers

Before you rely on a new application, also verify each role's scope, each
command with its refusals, a stale version (`409`), attachment checks,
retry-safe workflow effects, and that a capability the app needs cannot be
disabled while the app is installed (the database refuses it). Reconciling the
app must not change other apps' grants. Record evidence with
[verification](../contribute/verification.md).

## Next steps

[Build an approval workflow](approval-workflow.md) to add a multi-step approval
with roles, commands, and a Kestra flow to an application.
