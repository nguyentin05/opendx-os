---
title: Users and roles
description: Grant roles and place people in departments; create accounts from the Workspace.
diataxis: how-to
status: active
last_reviewed: 2026-12-02
---

# Users and roles

Goal: give a person an account, the roles they need, and a department.

Accounts and permissions come from two places. To learn how the platform mirrors
Keycloak accounts, see [identity](../../concepts/security/identity.md).

- **Keycloak** (or the directory it federates) owns accounts: email, password,
  display name, and whether the account is enabled.
- **The platform** owns roles and departments: who may act as which role, and
  who works in which department.

An operator creates accounts and grants roles. [Manage people](../operate/manage-people.md)
covers creating, editing, disabling and resetting accounts; this page covers
roles and departments.

## Before you begin

- **Platform role.** You need `role_operator`. These pages also call its holder
  the *platform operator*. On a fresh installation, `BOOTSTRAP_OPERATOR_EMAIL`
  in `.env` names the account that receives it on its first sign-in, only
  while nobody holds the role and only if the account's email is verified
  (see *First platform operator* in [Installation](../../get-started/installation.md)).
  If you aren't that account, ask an existing platform operator to grant you
  the role.
- **Account administration.** The Workspace creates accounts through Keycloak
  when the installation sets `KEYCLOAK_IDENTITY_SECRET`; see
  [Manage people](../operate/manage-people.md#before-you-begin). Without it, you
  need the Keycloak administrator login, `KEYCLOAK_ADMIN` and
  `KEYCLOAK_ADMIN_PASSWORD` in `.env` under Compose, or in the `dxos-secrets`
  secret on Kubernetes ([Configuration](../../reference/configuration.md)).

The Workspace sidebar shows these administration screens:

| Screen | Who sees it | Use it to |
| --- | --- | --- |
| **Người dùng & quyền** (Users and permissions, `/people`) | `role_operator` | Find accounts, create, edit, disable and reset them ([Manage people](../operate/manage-people.md)), and grant or revoke roles |
| **Quản trị AI** (AI Management, `/ai-management`) | `role_operator` | Configure models ([AI models](ai-models.md)) |
| **Tổ chức** (Organization, `/organization`) | `role_hr_admin`, the cap-hr administrator role | Maintain departments and place people in them |

An operator without `role_hr_admin` doesn't see **Tổ chức**. To manage
departments too, grant yourself `role_hr_admin`.

## Create an account

Use [Manage people](../operate/manage-people.md#create-an-account). The
Workspace creates the account in Keycloak and shows a temporary password once;
you don't need the Keycloak administrator login.

Without `KEYCLOAK_IDENTITY_SECRET`, create the user in the `dxos` realm of the
Keycloak admin console, or in the directory that realm federates. Under Compose,
the console is at <http://localhost:8085/admin>; on Kubernetes, it isn't public,
so use `kubectl -n dxos port-forward svc/keycloak 8085:8085`. Check
**Người dùng & quyền**: the account appears after its first sign-in. When the
installation also sets `KEYCLOAK_IDENTITY_SECRET`, it can appear as soon as it
exists in Keycloak, so you can grant roles before the first sign-in.

## Disable an account or reset its password

Use [Manage people](../operate/manage-people.md#disable-or-enable-an-account)
and [Reset a password](../operate/manage-people.md#reset-a-password).

Without `KEYCLOAK_IDENTITY_SECRET`, disable the account or reset its password in
the `dxos` realm of the Keycloak admin console. With `KEYCLOAK_IDENTITY_SECRET`
set, a disabled account shows **Đã khoá** (`status: DISABLED`) and is refused
after the next sync; without it, nothing syncs the status, so the account stops
working when its current access token expires (5 minutes in the shipped realm).
The shipped realm's sign-in page has no forgot-password link, so users ask an
administrator.

## Grant or revoke a role

1. Open **Người dùng & quyền**. Type part of the name or email in
   **Tìm theo tên hoặc email** (search by name or email), and choose **Mở**
   (open) on the account's row.
2. Read **Vai trò đang giữ** (roles held). Roles are grouped by owner:
   **Ứng dụng** *app* (an application), **Năng lực** *capability*, or
   **Nền tảng** (the platform). Each role shows its identifier and description.
3. To grant, choose the role in **Vai trò để cấp** (role to grant), then choose
   **Cấp vai trò** (grant role). To revoke, choose **Thu hồi** *role* (revoke)
   next to it.

Expected result: the page shows **Đã cấp vai trò** *role* **cho** *person*
(role granted) or **Đã thu hồi vai trò** *role* **của** *person* (role revoked),
and the role list updates. Every change is audited with the operator who made
it.

### When a change takes effect

- A grant takes effect in GraphQL at the user's next token refresh, at most
  5 minutes later, or at once with **Làm mới quyền** (refresh permissions) in the
  top bar, which forces one. It takes effect at once in cap-process (commands),
  within `ROLE_CACHE_TTL` (default 5 seconds) in cap-hr, and on the next request
  in cap-ai.
- A revocation takes effect at once, on the next request: Hasura's generated
  permissions and every service re-check `core.user_roles`.
- An open GraphQL subscription, such as a list that updates live, returns no new
  rows once its token expires (5 minutes); the client reconnects with a fresh
  token.

The full timing is in
[when changes take effect](../../concepts/security/authorization.md#when-changes-take-effect).

### Use the API instead

Send the operator's access token as `Authorization: Bearer <token>`. The
`{user_id}` in a path is the `id` that `GET /api/auth/users` returns.

| Call | Effect |
| --- | --- |
| `GET /api/auth/users` | Every known account with its status and roles |
| `GET /api/auth/roles` | Every role that can be granted now, with its owner |
| `PUT /api/auth/users/{user_id}/roles/{role}` | Grant; `204`, also when already held |
| `DELETE /api/auth/users/{user_id}/roles/{role}` | Revoke; `204`, also when not held |

| Response | Meaning |
| --- | --- |
| `404` | Unknown user, or a role that doesn't exist or whose application isn't installed |
| `409` | A protected assignment: `role_workflow` belongs to the workflow service, and an operator can't revoke their own `role_operator` |

## Set up the procurement approval chain

The procurement application (**Mua sắm vật tư**) needs three roles and a
department for each person who files or reviews requests. A fourth role,
`role_procurement_knowledge_manager` (**Quản lý tài liệu tri thức của ứng dụng
mua sắm**), maintains the application's knowledge library and needs no
department; see [application knowledge](application-knowledge.md). **Vai trò để cấp**
shows each role's identifier and description; inside the application,
**Vai trò đang dùng** (acting role) shows only the description.

| Job | Role identifier | Shown in the application as | Department needed |
| --- | --- | --- | --- |
| Requester | `role_procurement_requester` | Tạo và gửi yêu cầu mua sắm (create and submit purchase requests) | Yes; without one, saving a new request fails |
| Department manager | `role_procurement_manager` | Duyệt yêu cầu mua sắm của phòng ban mình (approve your department's purchase requests) | Yes; the requester's department |
| Finance | `role_procurement_finance` | Xem xét ngân sách của các yêu cầu đã được phòng ban duyệt (review the budget of department-approved requests) | No; finance sees the whole organization |

The platform has no "manager" field. A person is the department manager of a
request when both of these hold:

- they hold `role_procurement_manager`; and
- **Tổ chức** places them in the same department that the request belongs to
  (the manager role has `department` scope).

A request belongs to its requester's department at the moment it's created. A
department can have more than one manager; any of them can approve. Nobody
approves their own request, so a manager's own request needs a second manager
in the same department. Without one, it waits in **Chờ quản lý duyệt** until
you add one, or until the requester cancels it.

To set up the chain:

1. Grant each role as described in [Grant or revoke a role](#grant-or-revoke-a-role).
2. Place every requester and manager in their department, as described in
   [Place people in departments](#place-people-in-departments).

Expected result: the requester can save and submit a request, and the request
appears in **Chờ tôi xử lý** for the department's managers. See
[Requests](../use/requests.md) and [My Work](../use/my-work.md).

## Place people in departments

Departments come from cap-hr. Every signed-in user can read them; changes need
`role_hr_admin`.

1. Open **Tổ chức**.
2. To create a department, fill in **Tên phòng ban** (name), **Mã phòng ban**
   (code), and optionally **Phòng ban cha** (parent), then choose
   **Tạo phòng ban** (create). To edit one, select it and choose
   **Sửa phòng ban** (edit). Codes are unique, and a department can't be moved
   under itself.
3. Under **Xếp người vào phòng ban** (place a person), choose the person in
   **Người** (person) and the department in **Vào phòng ban** (into
   department), then choose **Xếp phòng ban** (place). **Chức danh** (position) is optional and only a title; it
   doesn't grant anything. A person has one department; placing them again
   moves them. To remove someone, select the department and choose
   **Gỡ** *person* **khỏi phòng ban** (remove from department).
4. From an account in **Người dùng & quyền**, **Xếp phòng ban** opens the same
   screen with that person selected. The link appears only when you also hold
   `role_hr_admin`.

Expected result: the page shows **Đã xếp** *person* **vào** *department*
(placed). Without `role_operator`, **Người** lists only people who already have
a department, because the account list needs that role.

Moving a person changes what they see under the `department` scope from their
next request. Records keep the department they were created in. There is no call
to delete a department.

## Check the result

- Sign in as the user, or ask them to choose **Làm mới quyền**.
- Confirm that the application appears in **Không gian của tôi** (home)
  and the expected tables and commands are available.
- Confirm that the user can't see records outside their scope: another
  department's record answers `404`, not `403`.
- For a department change, check that the user's next request reflects the new
  department.

The platform records roles in `core.user_roles` and departments in
`cap_hr.staff`. The exact identity and scope rules are in
[Identity, roles, and scope](../../reference/data-contracts/identity-and-roles.md)
and [ADR 0016](../../adr/0016-keycloak-holds-roles.md).
