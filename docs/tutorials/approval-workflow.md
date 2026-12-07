---
title: Build an approval workflow
description: Add a multi-step approval with roles, commands, and a workflow effect to an application.
diataxis: tutorial
status: active
last_reviewed: 2026-11-30
---

# Build an approval workflow

Goal: build an equipment loan application with a two-person approval and a
workflow that tracks the review.

A requester files a loan request and submits it, and an approver approves or
rejects it. When the requester submits, a workflow opens a review work item for
the approver and closes the item when somebody decides. In this tutorial, you
write the state machine, the commands, the roles, and the Kestra flow, install
the package on the Compose stack, and run the approval as two people.

## Before you begin

- You have finished [Your first application](first-application.md), so you know
  the package layout and the `validate` and `plan` commands.
- You know what a command and a workflow effect are. See
  [Commands and states](../concepts/building-blocks/commands-and-states.md) and
  [Workflows and events](../concepts/building-blocks/workflows-and-events.md).
- The Compose stack is running ([Installation](../get-started/installation.md))
  and the demo organization is seeded with `scripts/seed-demo.py seed`
  ([Quickstart](../get-started/quickstart.md)). You use three demo accounts:
  `an.nguyen` as the requester, `cuong.le` as the approver, and `quan.tri` as
  the platform operator who grants the roles. Their password is `Demo@2026`
  unless you set `DEMO_PASSWORD`.
- Go 1.27.4 or later, the version in `operator/go.mod`, for the `validate` and
  `plan` commands. With an older Go, keep the default `GOTOOLCHAIN=auto` so
  that `go` downloads the right version.
- The default `ENABLED_CAPABILITIES` includes `cap-process` and `cap-work`,
  which this application needs.

The finished package has the same shape as `apps/process-fixture`, the smallest
sample with a workflow, and `apps/procurement`, which also closes its review
items.

## 1. Create the package

Work in a folder outside `apps/`, so that the Operator doesn't install the
package before you've reviewed it. The Compose `operator` service installs every
package in `apps/` within 30 seconds, even a half-written one. From the
repository root, create the directory and its workflow folder:

```bash
mkdir -p ~/opendx-apps/equipment-loan/workflows
```

You add two files:

```text
~/opendx-apps/equipment-loan/
├── manifest.yaml
└── workflows/loan_review_flow.yaml
```

## 2. Declare the application, roles, and shared tables

Create `~/opendx-apps/equipment-loan/manifest.yaml` with this first part:

```yaml
apiVersion: dxos.io/v1alpha1
kind: DXApplication
metadata:
  name: equipment_loan          # (1)!
  displayName: Mượn thiết bị
  version: 0.1.0
spec:
  capabilities:
  - cap-process                 # (2)!
  - cap-work
  roles:
  - name: role_equipment_loan_requester
    description: Tạo và gửi yêu cầu mượn thiết bị
  - name: role_equipment_loan_approver
    description: Duyệt yêu cầu mượn thiết bị
  sharedAccess:
  - table: core.users
    roles:
    - role_equipment_loan_requester
    - role_equipment_loan_approver
    columns: [id, display_name]
  - table: cap_work.work_items  # (3)!
    roles:
    - role_equipment_loan_approver
    columns: [id, title, description, priority, board_column, source_type, source_id, created_at]
```

1. `metadata.name` is the `app_id`. The flow namespace is derived from it:
   `dxos.apps.equipment_loan`.
2. `cap-process` runs the commands. `cap-work` stores the work items that the
   workflow opens. Both effect kinds require it.
3. **Việc của tôi** lists work items only from applications that let the acting
   role read `cap_work.work_items`.

The manifest declares no `cap-hr`, so there is no department scope. As in
`apps/process-fixture`, requesters see their own requests, and approvers see the
whole organization.

## 3. Add the table and its state machine

Append the table to `spec`:

```yaml
  tables:
  - name: domain.equipment_loans
    columns:
    - name: item_name
      type: text
      nullable: false
      check: length(trim(item_name)) > 0
    - name: purpose
      type: text
      nullable: false
      check: length(trim(purpose)) > 0
    - name: return_date
      type: date
      nullable: false
    - name: rejection_reason      # (1)!
      type: text
      nullable: true
    access:
      select:
      - role: role_equipment_loan_requester
        scope: own
        columns: [id, created_by, item_name, purpose, return_date, rejection_reason, status, version, updated_at]
      - role: role_equipment_loan_approver
        scope: organization
        columns: [id, created_by, item_name, purpose, return_date, rejection_reason, status, version, updated_at]
      insert:
      - role: role_equipment_loan_requester
        columns: [item_name, purpose, return_date]
      update:
      - role: role_equipment_loan_requester
        scope: own
        columns: [item_name, purpose, return_date]
    stateMachine:
      initial: DRAFT
      editableStates: [DRAFT]      # (2)!
      terminalStates: [APPROVED, REJECTED, CANCELLED]
      commands:
      - name: submit
        from: [DRAFT]
        to: SUBMITTED
        allowedRoles: [role_equipment_loan_requester]
      - name: approve
        from: [SUBMITTED]
        to: APPROVED
        allowedRoles: [role_equipment_loan_approver]
        recordFilter:              # (3)!
          created_by:
            _neq: X-Hasura-User-Id
      - name: reject
        from: [SUBMITTED]
        to: REJECTED
        allowedRoles: [role_equipment_loan_approver]
        payload:                   # (4)!
        - column: rejection_reason
          required: true
      - name: cancel
        from: [DRAFT, SUBMITTED]
        to: CANCELLED
        allowedRoles: [role_equipment_loan_requester]
    ui:
      title: Yêu cầu mượn thiết bị
      listColumns: [item_name, return_date, status, version, updated_at]
      formFields:
      - name: item_name
        label: Thiết bị
        type: text
        required: true
      - name: purpose
        label: Mục đích
        type: text
        required: true
      - name: return_date
        label: Ngày trả
        type: date
        required: true
      actions: [submit, approve, reject, cancel]
      inboxActions: [submit, approve]  # (5)!
      stateLabels:
        DRAFT: Nháp
        SUBMITTED: Chờ duyệt
        APPROVED: Đã duyệt
        REJECTED: Bị từ chối
        CANCELLED: Đã huỷ
      actionLabels:
        submit: Gửi duyệt
        approve: Duyệt
        reject: Từ chối
        cancel: Huỷ yêu cầu
```

1. The reason is in no `insert` or `update` rule. Only the `reject` command
   writes it, through its payload.
2. A requester can edit a request only while it's a draft. The Operator adds
   `status`, `version`, and the other system columns, and they're never
   writable.
3. Nobody approves their own request. The command is accepted only on a record
   whose `created_by` isn't the caller, and refused with `403` otherwise.
4. A rejection must state a reason. Without one, the command is refused with
   `400`.
5. A record appears in **Chờ tôi xử lý** when its state lets the acting role run
   `submit` or `approve`.

The rules for each field are in the
[manifest schema](../reference/manifest/schema.md#state-machine).

## 4. Declare the workflow and its effects

Append the workflow to `spec`:

```yaml
  workflows:
  - id: loan_review_flow
    file: workflows/loan_review_flow.yaml
    subscribedEvents:
    - command.committed
    effects:
    - stepName: open_review
      kind: create_work_item
      whenCommands: [submit]
      fields:
        title: Duyệt yêu cầu mượn thiết bị
        description: Xem xét yêu cầu đã gửi trong ứng dụng Mượn thiết bị.
        priority: MEDIUM
    - stepName: close_review
      kind: complete_work_item
      whenCommands: [approve, reject, cancel]
```

The manifest, not the flow, says what each step does. `create_work_item` and
`complete_work_item` are the only effect kinds. `open_review` opens a work item
whose source is the submitted record. `close_review` marks the record's open
work items `DONE`. A step runs only for the commands in its `whenCommands`, and
at most once per event.

## 5. Write the Kestra flow

Create `~/opendx-apps/equipment-loan/workflows/loan_review_flow.yaml`:

```yaml
id: loan_review_flow                      # (1)!
namespace: dxos.apps.equipment_loan
triggers:
  - id: command_webhook
    type: io.kestra.plugin.core.trigger.Webhook
    key: "{{ secret('DXOS_WEBHOOK_KEY') }}"  # (2)!
tasks:
  - id: on_submit
    type: io.kestra.plugin.core.flow.If
    condition: "{{ trigger.body.app_id == 'equipment_loan' and trigger.body.payload.command == 'submit' }}"
    then:
      - id: open_review
        type: io.kestra.plugin.core.http.Request
        uri: "{{ secret('DXOS_PROCESS_URL') }}/api/cap/process/effects/work-item"  # (3)!
        method: POST
        contentType: application/json
        headers:
          Authorization: "Bearer {{ secret('DXOS_WORKFLOW_TOKEN') }}"
          Idempotency-Key: "{{ trigger.body.event_id }}:open_review"
        body: |
          {"event_id":"{{ trigger.body.event_id }}","step_name":"open_review"}
  - id: on_decision
    type: io.kestra.plugin.core.flow.If
    condition: "{{ trigger.body.app_id == 'equipment_loan' and (trigger.body.payload.command == 'approve' or trigger.body.payload.command == 'reject' or trigger.body.payload.command == 'cancel') }}"
    then:
      - id: close_review
        type: io.kestra.plugin.core.http.Request
        uri: "{{ secret('DXOS_PROCESS_URL') }}/api/cap/process/effects/work-item"
        method: POST
        contentType: application/json
        headers:
          Authorization: "Bearer {{ secret('DXOS_WORKFLOW_TOKEN') }}"
          Idempotency-Key: "{{ trigger.body.event_id }}:close_review"
        body: |
          {"event_id":"{{ trigger.body.event_id }}","step_name":"close_review"}
```

1. The flow `id` must equal the manifest's workflow `id`, and the `namespace`
   must be `dxos.apps.<app_id>`.
2. Exactly one trigger: the webhook keyed by the `DXOS_WEBHOOK_KEY` secret.
   cap-process delivers each committed command event to it.
3. A request may only `POST` to the cap-process effect endpoint. The body names
   the event and the step. cap-process looks up what the step does in the
   installed manifest.

Keep the flow this plain. The Operator refuses a flow with any other trigger,
with a task type other than `If`, `http.Request`, and `Log`, or with a request
to any other address. It leaves the package out until you fix the flow.

Don't add a `retry` block. The Operator deploys each request that has none with
an exponential retry policy (6 attempts; 5 s apart at first, up to 1 min
apart, 3 min at most), so a short cap-process outage doesn't fail the execution.
The full rules are in
[workflow deployment and events](../reference/api/events.md#workflow-deployment).

## 6. Validate and review the plan

From the repository root:

```bash
go -C operator run ./cmd/dxos-operator validate ~/opendx-apps/equipment-loan/manifest.yaml
go -C operator run ./cmd/dxos-operator plan ~/opendx-apps/equipment-loan/manifest.yaml
go -C operator run ./cmd/dxos-operator plan -format hasura ~/opendx-apps/equipment-loan/manifest.yaml
```

Expected result:

- `validate` prints `Valid manifest: equipment_loan (v0.1.0)`.
- `plan` prints the DDL. Check that `domain.equipment_loans` gets a `status`
  column with `DEFAULT 'DRAFT'`, a `CHECK` that lists exactly the five states,
  and the owner, version, and audit triggers.
- `plan -format hasura` prints the permissions of the two roles. The requester's
  `select` rule is limited to rows it created; the approver's has no row filter.

If `validate` refuses the manifest, compare the field it names with the
snippets in steps 2 to 4. `validate` and `plan` check the manifest only. The
Operator checks the flow file when it loads the package in the next step, and
reports a refused flow in the Operator log.

## 7. Install on the Compose stack

The `operator` service reads `OPERATOR_APPS_DIR` (default `../../apps`, the
repository's `apps/` relative to `deploy/compose/`). Copy the complete package
there, with its manifest and its flow, and follow the Operator log:

```bash
cp -r ~/opendx-apps/equipment-loan apps/
docker compose -f deploy/compose/compose.yaml logs -f operator
```

The Operator installs the package on the next pass, at most
`OPERATOR_RECONCILE_INTERVAL` (default `30s`) later.

Expected result: a `reconciled` line with `installed=[equipment_loan]` and
`workflows=[equipment_loan/loan_review_flow]`. Then check the registry and the
deployed flow:

```bash
docker compose -f deploy/compose/compose.yaml exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
  "SELECT app_id, version, status, last_error FROM core.apps WHERE app_id = '\''equipment_loan'\''" -c \
  "SELECT workflow_id, namespace, revision FROM core.app_workflows WHERE app_id = '\''equipment_loan'\''"'
```

Expected result: `equipment_loan | 0.1.0 | Ready` with an empty `last_error`,
and one `loan_review_flow` row in namespace `dxos.apps.equipment_loan`.

If the app is `Failed`, or the log reports a problem, fix the package. The
Operator tries a changed package again on the next pass, and an unchanged
package that it refused after 10 minutes.

## 8. Grant the two roles

1. Open the Workspace UI at <http://localhost:5173> and sign in as `quan.tri`.
2. Open **Người dùng & quyền** (Users and permissions), find `an.nguyen`, and
   choose **Mở** (open) on the row.
3. In **Vai trò để cấp** (role to grant), pick
   `role_equipment_loan_requester`, and choose **Cấp vai trò** (grant role).
4. Do the same for `cuong.le` with `role_equipment_loan_approver`.

Expected result: each grant appears under the heading
**Ứng dụng equipment_loan** on that account. You can
make the same grants with `PUT /api/auth/users/{user_id}/roles/{role}`
([Users and roles](../tasks/administer/users-and-roles.md)).

## 9. Run the approval as two people

Each command opens a confirmation dialog: choose **Xác nhận** followed by the
command's label, for example **Xác nhận Gửi duyệt** (confirm Submit for
approval).

1. Sign in as `an.nguyen` (use a private window so that each person keeps their
   own session). Under **Ứng dụng** (Applications), open **Mượn thiết bị**. It
   appears without a rebuild; choose **Làm mới quyền** (refresh permissions) if
   it doesn't show yet.
2. Open **Yêu cầu mượn thiết bị**, choose **Tạo mới** (create), fill in
   **Thiết bị**, **Mục đích**, and **Ngày trả**, and choose **Lưu hồ sơ**
   (save record). Expected result: the request is **Nháp** at version `1`.
3. Open the request, choose **Gửi duyệt**, then **Xác nhận Gửi duyệt**.
   Expected result: the request is **Chờ duyệt** at version `2`.
4. Sign in as `cuong.le` and open **Mượn thiết bị** under **Ứng dụng**.
   `cuong.le` holds one role in this application, so he acts as the approver
   without a choice; the **Vai trò đang dùng** (acting role) control appears
   only when you hold two or more roles in an application. Expected result:
   the request is listed in **Chờ tôi xử lý** (waiting for your action), and a
   few seconds after the submit **Việc của tôi** (My Work) shows the item
   **Duyệt yêu cầu mượn thiết bị**, linked to the request.
5. Open the request, choose **Từ chối** (reject), and choose
   **Xác nhận Từ chối** with **Rejection reason** empty. Expected result: the
   page shows **Rejection reason là bắt buộc.** (the reason is required) and
   sends nothing; the request stays **Chờ duyệt**. Called directly, the API
   answers `400` with `FIELD_REQUIRED`. Choose **Huỷ** (cancel) to close the
   dialog.
6. Choose **Duyệt** (approve), then **Xác nhận Duyệt**. Expected result: the
   request is **Đã duyệt** at version `3`, it leaves **Chờ tôi xử lý**, and the
   work item leaves **Việc của tôi** once the flow has closed it.

The reason field's label is in English because the manifest gives
`rejection_reason` no form field, so the UI builds the label from the column
name.

## 10. Observe the work item and the events

Read the work items and the events of the application:

```bash
docker compose -f deploy/compose/compose.yaml exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
  "SELECT title, board_column, source_type, source_id FROM cap_work.work_items WHERE app_id = '\''equipment_loan'\''" -c \
  "SELECT entity_version, delivery_status, attempt_count, last_error FROM core.outbox_events WHERE app_id = '\''equipment_loan'\'' ORDER BY created_at"'
```

Expected result: one work item with `board_column` `DONE` whose `source_id` is
the request, and one `delivered` event for each committed command (the submit
at version `2`, the approval at version `3`) with no `last_error`. In the Kestra
UI (<http://localhost:8082>, signed in with `KESTRA_USER` and `KESTRA_PASSWORD`
from `deploy/compose/.env`), namespace `dxos.apps.equipment_loan` shows one execution per
event: the submit execution ran `open_review` and the approval execution ran
`close_review`.

If a step is missing, follow
[Run workflows](../tasks/develop/run-workflows.md#debug). An event whose step
hasn't run 5 minutes after delivery is delivered again with the same event ID,
and a step that already ran isn't repeated.

### Optional: check the self-approval rule

Grant `an.nguyen` the approver role too. As `an.nguyen`, choose
**Làm mới quyền**, submit a new request as the requester, switch
**Vai trò đang dùng** to **Duyệt yêu cầu mượn thiết bị**, and choose **Duyệt**,
then **Xác nhận Duyệt**. Expected result: the command is refused with `403`.
This check leaves the new request's work item in `TODO` and adds its submit
event, so the counts in step 10 no longer match.

## What you built

| Piece | Where it is defined | Reference |
| --- | --- | --- |
| States, commands, self-approval rule, required reason | `stateMachine` | [Manifest schema](../reference/manifest/schema.md#state-machine) |
| Who sees and edits which rows | `access` | [Access rules](../reference/manifest/schema.md#access-rules) |
| What the workflow may do | `workflows[].effects` | [Workflows](../reference/manifest/schema.md#workflows) |
| How the flow is deployed and called back | `workflows/*.yaml` | [Workflow deployment and events](../reference/api/events.md) |
| Inbox and work items | `ui.inboxActions`, `cap_work.work_items` | [My Work](../tasks/use/my-work.md) |

To change the application later, raise its version as described in
[Upgrade an application](../tasks/develop/upgrade-an-application.md). To remove
it, delete `apps/equipment-loan`. The app is marked `Removed`, its flow is
deleted, and its table, data, and roles are kept.
