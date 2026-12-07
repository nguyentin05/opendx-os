---
title: Quickstart
description: Seed the demo organization, run a purchase request through its approval chain, and inspect it in the Workspace UI.
diataxis: tutorial
status: active
last_reviewed: 2026-12-02
---

# Quickstart: approve a purchase request

In this walkthrough, you seed the demo organization, run a script that takes a
purchase request through the whole approval chain of the procurement sample
application, and inspect the result in the Workspace UI. The script signs in as
the demo users and calls the same gateway the UI uses: it uploads a quote that
is scanned for viruses, files the request through GraphQL, and moves it through
its states with commands that carry the record's version. An optional last part has you submit and
approve a request yourself in the UI.

The Workspace UI is in Vietnamese. This page gives each label in **bold** with
an English translation in parentheses.

## Before you begin

- Complete [Installation](installation.md). `scripts/test-compose.sh` ends with
  `[test-compose] PASS` and prints `PASS  procurement Ready`, which means the
  Operator has installed the procurement application.
- Install Python 3.12 or newer to run `scripts/seed-demo.py` (see
  [Installation](installation.md)).

## Seed the demo organization

From the repository root, run:

```bash
scripts/seed-demo.py seed
```

The command waits up to 180 seconds for the Operator to register the
applications' roles. It then creates three departments and six Keycloak
accounts, and prints a line such as
`Demo accounts (password: Demo@2026), sign in at http://localhost:5173`,
followed by a table of the accounts. You can rerun the command safely.

Every demo account uses the password `Demo@2026`, unless you set the
`DEMO_PASSWORD` variable in `deploy/compose/.env` or in your shell before you
run `seed` (the shell wins). When `DEMO_PASSWORD` is set, the script prints the
variable name instead of the password.

| Account | Department | Roles |
| --- | --- | --- |
| `an.nguyen` | Phòng Kinh doanh (Sales) | procurement requester, timesheet employee |
| `cuong.le` | Phòng Kinh doanh (head) | procurement requester, manager, and knowledge manager, timesheet manager |
| `binh.tran` | Phòng Kỹ thuật (Engineering) | procurement requester, maintenance technician, timesheet employee |
| `dung.pham` | Phòng Kỹ thuật (head) | procurement manager, maintenance manager, timesheet manager |
| `giang.vo` | Phòng Tài chính (Finance) | procurement finance, timesheet employee |
| `quan.tri` | Phòng Tài chính | platform operator, auditor, HR administrator |

`ENABLED_CAPABILITIES` in `deploy/compose/.env` includes `cap-ai` by default, so
the five business accounts also get the Personal Library role
(`role_library_user`). The stack already runs the AI services (`ai-migrate`,
`cap-ai`, `cap-ai-worker`); the library and the Assistant work once a platform
operator binds AI models. See
*What is running* in [Installation](installation.md).

## Run the approval flow

Run one request through the whole approval chain:

```bash
scripts/seed-demo.py flow
```

The script does the following:

1. Files a purchase request for a 27-inch monitor (**Màn hình 27 inch**) as
   `an.nguyen`, with a quote uploaded to cap-process and scanned by ClamAV. It
   waits up to 180 seconds for the scan (`SCAN_WAIT_SECONDS`).
2. Shows that the manager can't act on a draft (`404`).
3. Submits the request with a versioned command, and shows the review work item
   (a task in someone's queue) that the workflow in Kestra opens.
4. Shows the refusals: a manager of another department (`404`) and the
   requester trying to approve (`403`).
5. Approves the request as the department manager, which moves it to the state
   `BUDGET_REVIEW`, and then as finance, which moves it to `APPROVED`.
6. Shows that a manager can't approve their own request (`403`).
7. On another request, refuses a rejection without a reason (`400`), rejects
   the request with a reason, and shows the requester reading the reason.

Expected result: the script prints a table with the columns `Step`, `Who`,
`Acting as`, and `Result`. The first row shows the new request in `DRAFT`;
every later row ends with `[ok]`. A row that contains `UNEXPECTED` failed its
check. The last line,
`Audit trail of the first request:`, lists each action on the first request
with the role that took it.

A `404` means the record is outside the caller's scope, such as someone else's
draft or another department's request, so it is hidden rather than refused. A
`403` means the caller can see the record but their role can't run that
command.

If something fails:

- `Keycloak admin sign-in failed`: the stack isn't up, or the Keycloak admin
  password in `deploy/compose/.env` changed after Keycloak first started.
- `roles not registered yet`: the Operator hasn't installed the applications.
  Wait for the next reconcile (30 seconds) or check
  `docker compose -f deploy/compose/compose.yaml logs operator`.
- `the quote was not scanned in time`: ClamAV may still be loading its virus
  database. Check
  `docker compose -f deploy/compose/compose.yaml logs clamav cap-process`, then run `flow`
  again.
- A row marked `UNEXPECTED`: run `flow` again; if it repeats, see
  [Troubleshooting](../tasks/operate/troubleshooting.md).

To try other demo scenarios, run:

```bash
scripts/seed-demo.py scopes   # what each person sees through the gateway
scripts/seed-demo.py admin    # grant and revoke a role
scripts/seed-demo.py org      # add a department and move a person
scripts/seed-demo.py lines    # vendor list and request line items
```

## Inspect the result

1. Open the Workspace UI at <http://localhost:5173> (or the
   `WORKSPACE_UI_PORT` you set in `deploy/compose/.env`), select **Đăng nhập**
   (Sign in), and sign in as `an.nguyen`.
2. In the sidebar, under **Ứng dụng** (Applications), open **Mua sắm vật tư**
   (Procurement), then **Yêu cầu mua sắm** (Purchase requests). Select **Mở**
   (Open) on **Màn hình 27 inch**. Its state is **Đã duyệt** (Approved), and its
   **Lịch sử** (History) lists **Tạo hồ sơ** (Create record), **Gửi duyệt**
   (Submit for approval), **Duyệt** (Approve), and **Duyệt ngân sách**
   (Approve budget), each with who did it and the role they acted in.
3. Select **Đăng xuất** (Sign out) in the top bar, and sign in as `cuong.le`.
   Open **Mua sắm vật tư**. Because `cuong.le` holds several procurement roles,
   the **Vai trò đang dùng** (acting role) control appears. Switch between the
   requester and manager roles (the third, knowledge manager, only maintains
   the application's knowledge library): as a manager, the list also shows the requests
   of other people in his department, such as **Màn hình 27 inch**, but never
   their drafts.
4. Query the rows in PostgreSQL:

    ```bash
    docker compose -f deploy/compose/compose.yaml exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
      -c "SELECT status, version FROM domain.procurement_requests"'
    ```

    The query returns the `status` and `version` of each purchase request.

## Optional: submit and approve a request yourself

This part uses the same chain in the UI. A request can't be submitted until its
quote is scanned clean, so have a PDF, PNG, or JPEG file of up to 20 MiB ready
to use as the quote. [Requests](../tasks/use/requests.md) describes each step
in more detail.

1. Sign in as `an.nguyen` and open **Mua sắm vật tư**, then
   **Yêu cầu mua sắm**. Select **Tạo mới** (Create), fill in **Tên nhà cung cấp** (Vendor name), **Mô tả hàng hoá**
   (Item description), and **Số tiền báo giá** (Quoted amount), and choose your
   file in **Tệp báo giá của nhà cung cấp** (Vendor quote file). Select
   **Lưu hồ sơ** (Save record).

    Expected result: the request is in **Nháp** (Draft).

2. Open the request. The scan can take a minute or two; reopen the request
   until the quote shows **Tệp đã quét xong và an toàn.** (The file was scanned
   and is safe.). Then select **Gửi duyệt** (Submit for approval),
   then **Xác nhận Gửi duyệt** (Confirm Submit for approval).

    Expected result: the state becomes **Chờ quản lý duyệt** (Waiting for
    manager approval).

3. Sign out and sign in as `cuong.le`. Open **Việc của tôi** (My Work) in the
   sidebar. Under **Chờ tôi xử lý** (waiting for your action), open the request; it
   opens in the manager role. Select **Duyệt** (Approve), then
   **Xác nhận Duyệt** (Confirm Approve).

    Expected result: the state becomes **Chờ duyệt ngân sách** (Waiting for
    budget approval).

4. Sign out and sign in as `giang.vo`. In **Việc của tôi**, under
   **Chờ tôi xử lý**, open the request. Select **Duyệt ngân sách** (Approve
   budget), then **Xác nhận Duyệt ngân sách** (Confirm Approve budget).

    Expected result: the state becomes **Đã duyệt** (Approved), and **Lịch sử**
    lists all four steps.

## What you used

| Step | Contract |
| --- | --- |
| Sign-in and acting role | [Identity, roles, and scope](../reference/data-contracts/identity-and-roles.md) |
| Record write and version | [Writes, versions, and audit](../reference/data-contracts/writes-and-versions.md) |
| Command and state transition | [Manifest schema](../reference/manifest/schema.md) |
| Workflow event | [Workflow deployment and events](../reference/api/events.md) |
| File quarantine | [Files, OT, and BI](../reference/data-contracts/files-ot-bi.md) |

Continue with the [tutorials](../tutorials/index.md) to add an application, or
read the [concepts](../concepts/index.md) to understand the tiers.
