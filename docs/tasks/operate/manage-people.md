---
title: Manage people
description: Create, edit, disable and reset accounts in the Workspace.
diataxis: how-to
status: active
last_reviewed: 2026-12-05
---

# Manage people

Goal: create an account and maintain it from the Workspace instead of the
Keycloak admin console.

Keycloak still owns accounts, passwords and sign-in. The Workspace calls
`dxos-identity`, which uses the confidential Keycloak client
`dxos-identity-admin` to create, edit, disable and reset accounts, then records
the account mirror and an audit row in the platform. [Users and roles](../administer/users-and-roles.md)
covers roles and departments.

## Before you begin

- **Enable account administration.** Set `KEYCLOAK_IDENTITY_SECRET` to a random
  value:

    - Compose: in `.env`. `scripts/init-env.sh` writes one. It is a required
      secret: the realm import sets the client secret from it, so a fresh stack
      refuses to start without it. Recreate `identity` with
      `docker compose up -d identity`.
    - Kubernetes: in the `dxos-secrets` Secret, which `deploy/k8s/apply.sh`
      reads from the secrets file. The realm import sets the client secret from
      it in the Keycloak Pod; apply it on a fresh install and restart Keycloak.

  The realm import declares the client with this secret; changing it on an
  existing Keycloak store is out of scope, because the realm file is imported
  only into an empty store. Every `/api/identity/*` call that the client cannot
  serve answers `503`. The screens stay visible.

- **Platform role.** You need `role_operator`, the platform operator role that
  also opens **Người dùng & quyền** (`/people`).
- **Departments.** The **Phòng ban (không bắt buộc)** field appears only when
  you also hold a cap-hr role, and saving the placement needs cap-hr's
  `role_hr_admin`. Without it, create the account first and place the person
  under **Tổ chức**, as
  [Users and roles](../administer/users-and-roles.md#place-people-in-departments)
  describes.

## Create an account

1. Open **Người dùng & quyền** and choose **Thêm nhân viên**.
2. Enter **Tên đăng nhập** (3 to 255 characters, no spaces), **Email**, **Họ**
   and **Tên**. Optionally choose a department.
3. Choose **Tạo tài khoản**.

Expected result: Keycloak creates the account enabled, the platform records it,
and the dialog shows a temporary password. Choose **Sao chép mật khẩu tạm** and
give the password to the person over a secure channel. It is shown only in this
dialog, and the user must change it at the first sign-in.

If the username or email already belongs to an account, the dialog shows
**Tên đăng nhập hoặc email đã tồn tại.** and nothing is created. If the dialog
says the account was created in Keycloak but not recorded, the platform
database did not accept the mirror; reset that account's password to recover it
(the next listing shows it) instead of
creating it again.

## Edit an account

1. Choose **Sửa** on the account's row.
2. Change **Email**, **Họ** or **Tên**. The username cannot be changed.
3. Choose **Lưu thay đổi**.

Expected result: Keycloak and the platform mirror hold the new values, and the
page shows **Đã lưu thay đổi cho** *name*. A changed email is unverified again
in Keycloak.

## Disable or enable an account

1. Choose **Vô hiệu hóa** on the account's row, then confirm.

Expected result: Keycloak disables the account and ends its sessions, the
platform records the new status in the same request, and the row shows
**Đã khoá**. Every service refuses a disabled account. Choose **Kích hoạt** to
allow it again.

You cannot disable your own account: the action is not offered on your row, and
the API refuses it with `409`. Another platform operator has to do it.

There is no delete, and that is deliberate. Records, audit rows and work items
refer to the platform user id, so the account keeps its identity in history.
Disabling stops access and leaves that history readable; the account API has no
delete call.

## Reset a password

1. Choose **Đặt lại mật khẩu** on the account's row, then confirm.

Expected result: the dialog shows a new temporary password and the account's
current sessions end. Give the password to the person over a secure channel.
It is shown once, the previous password stops working immediately, and the user
must change it at the next sign-in.

## When Keycloak is unavailable

Every account change goes to Keycloak first. If Keycloak does not answer,
`dxos-identity` returns `503`, and the Workspace shows **Dịch vụ tài khoản tạm thời
không phản hồi. Hãy thử lại sau ít phút.** Nothing is recorded; retry when
Keycloak is back. If Keycloak does answer but the platform cannot record the
change, the call also fails; for a create, the body names the account so a
password reset can recover it.

The account list does not depend on Keycloak: it reads the platform mirror, so
it stays available. With `KEYCLOAK_IDENTITY_SECRET` set, listing also reads the
realm; a failed read is logged and the recorded state stays as it was.

## Use the API instead

Send the operator's access token as `Authorization: Bearer <token>`.

| Call | Effect |
| --- | --- |
| `POST /api/identity/users` | Creates an account; `201` with `temporary_password` |
| `GET /api/identity/users/{user_id}` | Reads one account |
| `PATCH /api/identity/users/{user_id}` | Changes `email`, `first_name`, `last_name` or `enabled` |
| `POST /api/identity/users/{user_id}/password-reset` | Replaces the password; `200` with `temporary_password` |

A refusal carries `{"error":"<text>"}`. `403` means the caller is not a platform
operator, `404` an unknown account, and `409` a taken username or email or the
caller's own account. A create `503` whose body also has `id` means Keycloak
created the account but the platform did not record it.

The routes are in `contracts/runtime-v1.openapi.yaml`.
