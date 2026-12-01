---
title: My Work
description: Approve, reject, and track the records and work items waiting for you.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
---

# My Work

Goal: act on the records and work items that wait for you.

Choose **Việc của tôi** (My Work) in the Workspace sidebar. The page has two
lists. They look similar but come from different sources:

- **Chờ tôi xử lý** (waiting for your action), the record inbox, is derived from record
  state. It lists records whose current state lets one of your roles run a
  command.
- The work item list below it shows tasks that a workflow opened, such as
  **Duyệt yêu cầu mua sắm** (review purchase request).

The home page, **Không gian của tôi** (home), shows a preview of both: the three most
recent inbox records under **Chờ tôi xử lý**, and up to five work items under
**Cần bạn chú ý** (needs your attention). Each preview links to
**Xem tất cả trong Việc của tôi** (see all in My Work).

Depending on your roles and the applications that you can open, you might see
one, both, or neither.

## Which list to use

Approvers should work from **Chờ tôi xử lý**:

- It shows the records that your roles can act on now, up to 20 per
  application, table, and role (see below). This holds for both managers and
  finance.
- It applies each command's record filter, so a record appears only if you may
  run a command on it. A requester sees their own drafts (**Nháp**), ready to
  submit.
- A record leaves it as soon as its state changes.

Work items are a reminder. In procurement, only department managers receive
one, and it closes when the request is approved, rejected, or cancelled. Finance
receives none.

## Chờ tôi xử lý

For each application and role you hold, the page queries the tables whose
commands you may run and shows the records whose state is a starting state of
one of those commands. The list is ordered by the most recently updated record.

- It shows at most 20 records per application, table, and role. The list has no
  "more" button: to find an older record, open the application's list (for
  example **Yêu cầu mua sắm**) and sort or filter it.
- The same row permissions as the record scope the list, so you never see a
  record that you can't read.
- If a query fails, the list shows **Một số hồ sơ chưa tải được. Hãy thử lại.**
  (some records didn't load) with **Thử lại** (retry) rather than hiding the
  failure.

Choose a record to open it with the role that can act on it. The actions you may
run appear on the record.

## Work items

The work item list loads items from the applications where your role may read
work items. Each item has a title, description, priority, board column, source
record, and creation time.

- Finished items (board column **Hoàn tất**, `DONE`) are hidden.
- Filter the loaded items by **Ứng dụng** (application) and **Mức ưu tiên**
  (priority).
- The list loads 20 items at a time. Choose **Tải thêm** (load more) for the
  next 20.

A work item links to its source record. Opening the item reloads your roles
before it reads the record, so a revoked role already stops you from reading it.
Actions on the record follow within 5 seconds
([When a change takes effect](../administer/users-and-roles.md#when-a-change-takes-effect)).

## Approve a request

1. Open the request from **Chờ tôi xử lý**, the work item, or the application's
   list.
2. Check the fields, the quote attachment, and **Lịch sử** (history). The quote
   should show **Tệp đã quét xong và an toàn.** (scanned and safe).
3. As the department manager, choose **Duyệt** (approve), then
   **Xác nhận Duyệt** (confirm). The request moves from **Chờ quản lý duyệt** to
   **Chờ duyệt ngân sách**.
4. As finance, choose **Duyệt ngân sách** (approve budget), then
   **Xác nhận Duyệt ngân sách**. The request moves to **Đã duyệt**.

Expected result: the page shows **Duyệt đã hoàn tất.** or
**Duyệt ngân sách đã hoàn tất.** (done), and the record leaves your inbox.

### If an approval is refused

| Message (English gloss) | Code | Usual cause | What to do |
| --- | --- | --- | --- |
| Vai trò hiện tại không được thực hiện hành động này trên hồ sơ. (Your acting role can't run this action on this record.) | `403` | The wrong acting role, or you are the requester: nobody approves their own request | Switch **Vai trò đang dùng** (acting role). If it's your own request, another manager must approve it |
| Hồ sơ này không khả dụng với vai trò hiện tại. (This record isn't available to your acting role.) | `404` | The request is outside your scope, for example another department, or you were moved to another department | Check the acting role. If you should see it, ask an operator to check your department |
| Hồ sơ vừa được người khác thay đổi. Hãy tải lại rồi thử lại. (Someone else changed the record.) | `409` | Someone acted on the record since you loaded it | Choose **Tải lại hồ sơ** (reload record). If it's still waiting for you, try again |
| Tệp đính kèm chưa được quét xong hoặc bị chặn. Hãy chờ quét xong hoặc tải tệp khác. (The attachment isn't scanned yet or was blocked.) | `422` | The quote isn't scanned clean | Reject the request with a reason, or ask the requester to replace the quote. Only the requester can change it, and only in a draft |

## Reject a request

1. Choose **Từ chối** (reject).
2. Fill in **Rejection reason** (bắt buộc, required) and choose
   **Xác nhận Từ chối** (confirm).

Expected result: the state becomes **Bị từ chối**. The reason is stored with the
state change and shown to the requester. A rejected request is terminal. An empty
reason is refused with **Rejection reason là bắt buộc.** (the reason is
required). The label is in English because the procurement manifest gives
this field no Vietnamese label, so the UI builds one from the column name
`rejection_reason`.

## When a list is empty

- **No applications:** **Tài khoản của bạn chưa có ứng dụng nào.** (your account
  has no application). You hold no role in an installed application. Ask an
  operator to grant one.
- **No inbox entries:** **Không có hồ sơ nào đang chờ bạn xử lý.** No record is
  in a state your role can act on. Drafts are private to their requester and
  don't appear to managers.
- **No work items:** **Chưa có việc nào dành cho tài khoản của bạn.** The
  workflow hasn't opened one yet. Items appear a few seconds after the command
  that triggers the flow.
- **A grant changed recently:** choose **Làm mới quyền** (refresh permissions)
  in the top bar. You don't need to sign in again. Reading uses the change at
  once, actions follow within 5 seconds, and a live-updating list within 60
  seconds ([When a change takes effect](../administer/users-and-roles.md#when-a-change-takes-effect)).

## Related

- [Requests](requests.md): create and submit a request.
- [Workflow deployment and events](../../reference/api/events.md): how a command
  opens a work item.
- [Integrate the UI](../develop/integrate-the-ui.md#7-work-items): the
  calls behind both lists.
