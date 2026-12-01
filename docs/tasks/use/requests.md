---
title: Requests
description: Create, submit, and follow a purchase request in the Workspace UI.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
---

# Requests

Goal: create, submit, and follow a purchase request in the Workspace UI.

This page uses the procurement application (**Mua sắm vật tư**) as the example.
A request moves through a fixed approval chain: you create it and submit it,
your department manager reviews it, and finance approves the budget. Nobody may
approve their own request.
[Commands and states](../../concepts/building-blocks/commands-and-states.md)
explains the model behind states, commands, and versions.

## Before you begin

1. Open the Workspace UI and sign in.
2. Open **Mua sắm vật tư** from **Không gian của tôi** (home) or from
   **Ứng dụng** (applications) in the sidebar.
3. If you hold more than one role in the application, choose
   **Vai trò đang dùng** (acting role) and pick **Tạo và gửi yêu cầu mua sắm**.
   That is the requester role, `role_procurement_requester`. With one role, the
   control doesn't appear.

If the application is missing, you don't hold a role in it yet. You also need a
department: without one, a new request can't be saved. Ask a platform operator
for both ([Set up the procurement approval chain](../administer/users-and-roles.md#set-up-the-procurement-approval-chain)).

## Create a request

1. Open **Yêu cầu mua sắm** and choose **Tạo mới** (new).
2. Fill in the fields:

    | Field | To save | To submit | Meaning |
    | --- | --- | --- | --- |
    | **Tên nhà cung cấp** | Required | Required | The vendor's name |
    | **Mô tả hàng hoá** | Required | Required | What you want to buy |
    | **Số tiền báo giá** | Required | Required | The quoted amount, greater than zero |
    | **Tệp báo giá của nhà cung cấp** | Optional | Required, scanned clean | The vendor's quote, a file ([Attach the quote](#attach-the-quote)) |
    | **Nhà cung cấp** | Optional | Optional | A vendor from the application's vendor list |

3. Choose **Lưu hồ sơ** (save record).

Expected result: the request is in **Nháp** (draft) at version `1`. Only you can
read a draft. Each edit increases the version. To change a draft, open it and
choose **Sửa hồ sơ** (edit record).

## Attach the quote

You can save a draft without the quote, but you can't submit it until the quote
is attached and scanned clean.

1. In the create or edit form, choose the file in **Tệp báo giá của nhà cung
   cấp**. Use a PDF, PNG, or JPEG file up to 20 MiB. The upload starts as soon
   as you choose the file; **Đang tải tệp…** (uploading) shows while it runs.
2. Wait for the scan. The field shows the scan status and updates by itself:

    | Message | Status | What to do |
    | --- | --- | --- |
    | Đang chờ quét tệp. | Waiting for the scan (`QUARANTINED`) | Wait; you can still save the draft |
    | Tệp đã quét xong và an toàn. | Clean (`CLEAN`) | Nothing; **Tải tệp** (download) now works |
    | Tệp bị chặn vì phát hiện mã độc. | Rejected (`INFECTED`) | Choose a different file. **Lưu hồ sơ** stays disabled while the rejected file is selected |
    | Không lấy được trạng thái quét tệp. | The status couldn't be read | Choose **Kiểm tra lại trạng thái quét** (check again) |

3. Choose **Lưu hồ sơ**.

Expected result: the request shows the file name and **Tệp đã quét xong và an
toàn.** The platform keeps the file in quarantine until the scanner clears it.
The attachment is immutable: choosing another file creates a new file identity
and a new scan. To learn how quarantine and scanning work, see
[files](../../concepts/building-blocks/files.md).

## Submit

1. Open the request while it's **Nháp** and choose **Gửi duyệt** (submit).
2. Choose **Xác nhận Gửi duyệt** (confirm).

The command checks:

- that your acting role is the requester role and you can read the record;
- that the version you saw is still current;
- that every required field is present;
- that the quote is attached and scanned clean.

Expected result: the page shows **Gửi duyệt đã hoàn tất.** (submitted), the
state becomes **Chờ quản lý duyệt**, and the workflow opens a review work item
for your department's managers.

### If the action is refused

The page shows one of these messages instead:

| Message (English gloss) | Code | What to do |
| --- | --- | --- |
| Cần đính kèm Tệp báo giá của nhà cung cấp trước khi Gửi duyệt. (Attach the quote before submitting.) | — | Attach the quote, save, then submit again |
| Tệp đính kèm chưa được quét xong hoặc bị chặn. Hãy chờ quét xong hoặc tải tệp khác. (The attachment isn't scanned yet or was blocked.) | `422` | Open the request. If the file shows **Đang chờ quét tệp.**, wait; if it was blocked, choose another file, save, and submit again |
| Hồ sơ vừa được người khác thay đổi. Hãy tải lại rồi thử lại. (Someone else changed the record.) | `409` | Choose **Tải lại hồ sơ** (reload record), check the change, then try again |
| Vai trò hiện tại không được thực hiện hành động này trên hồ sơ. (Your acting role can't run this action on this record.) | `403` | Switch **Vai trò đang dùng** to **Tạo và gửi yêu cầu mua sắm**; if you don't have it, ask an operator |
| Hồ sơ này không khả dụng với vai trò hiện tại. (This record isn't available to your acting role.) | `404` | Check the acting role. Only the requester can read their own draft |
| Dữ liệu của hành động không hợp lệ… or *field* là bắt buộc. (Invalid data, or a required field is missing.) | `400` | Correct the named field and try again |
| Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại. (Your session expired.) | `401` | Sign in again |

The same messages apply to every action on the record, including approval in
[My Work](my-work.md#if-an-approval-is-refused).

## Follow the state

| State | Label in the UI | Who acts next |
| --- | --- | --- |
| `DRAFT` | Nháp | You: edit, submit, or cancel |
| `SUBMITTED` | Chờ quản lý duyệt | Your department manager approves or rejects; you can still cancel |
| `BUDGET_REVIEW` | Chờ duyệt ngân sách | Finance: approve the budget or reject |
| `APPROVED` | Đã duyệt | Nobody; the request is terminal |
| `REJECTED` | Bị từ chối | Nobody; read the reason |
| `CANCELLED` | Đã huỷ | Nobody; you cancelled it |

A rejection stores a reason. Open the record to read it. You can't edit or
resubmit a rejected or cancelled request. Create a new request instead.

If you're also a manager in your department, another manager there must approve
your request. If there is none, ask an operator, or cancel the request.

## Read the history

Open a request and use the **Lịch sử** (history) section. It shows each change
with the time, actor, action, resulting state, and acting role, in order. It
reloads when the record version changes. A role that can't read the record sees
no history.

## Cancel

1. While the request is **Nháp** or **Chờ quản lý duyệt**, choose
   **Huỷ yêu cầu** (cancel request).
2. Choose **Xác nhận Huỷ yêu cầu** (confirm).

Expected result: the state becomes **Đã huỷ**, and the request leaves the
approval chain.

## What you can see

- A requester sees their own requests (`own` scope).
- A manager sees requests of their department, but not drafts.
- Finance sees requests across the organization once they leave draft.

The backend enforces these rules, not the screen. See
[Writes, versions, and audit](../../reference/data-contracts/writes-and-versions.md)
for the command contract and
[Identity, roles, and scope](../../reference/data-contracts/identity-and-roles.md)
for the scope rules.

Next: [approve or reject what is waiting for you](my-work.md).
