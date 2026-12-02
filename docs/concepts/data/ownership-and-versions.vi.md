---
title: Quyền sở hữu và các phiên bản
description: Tại sao mỗi bảng và cột chỉ có một chủ thể được phép ghi, và cách các phiên bản bản ghi ngăn các thay đổi đồng thời ghi đè lẫn nhau.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Quyền sở hữu và các phiên bản

Hai quy tắc giúp dữ liệu nhất quán mà không cần giữ khóa trên suốt thời gian
người dùng thao tác trên màn hình. Thứ nhất, mỗi bảng và cột chỉ có một chủ thể
ghi: một ứng dụng sở hữu bảng miền nghiệp vụ, còn cơ sở dữ liệu sở hữu các cột
mang định danh, trạng thái và phiên bản. Thứ hai, mỗi thay đổi đều tăng phiên
bản của bản ghi, và một lệnh phải nêu phiên bản mà nó dựa trên. Nền tảng từ
chối thay đổi dựa trên phiên bản cũ thay vì cho phép nó âm thầm ghi đè thay
đổi mới hơn.

## Một chủ thể cho mỗi bảng {#one-owner-per-table}

Operator lập kế hoạch cho mọi ứng dụng đã cài đặt cùng nhau. Nó từ chối kế
hoạch trong đó hai ứng dụng khai báo cùng một bảng miền nghiệp vụ hoặc cùng một
vai trò, và từ chối vai trò đã thuộc về một capability hoặc nền tảng. Một ứng
dụng có thể đọc một tập cố định các bảng dùng chung, chẳng hạn `core.users`,
`cap_hr.org_units` và `core.files`, thông qua `sharedAccess`, nhưng
`sharedAccess` chỉ tạo ra quyền đọc.

Trong cơ sở dữ liệu, chỉ hai kết nối runtime được phép ghi bảng của một ứng
dụng: của Hasura và của cap-process. Operator cấp đúng những quyền đó (`SELECT`,
`INSERT`, `UPDATE` trên các bảng cấp cao nhất và `DELETE` trên các bảng con chỉ
dành cho Hasura) và cấp cho vai trò cơ sở dữ liệu chỉ đọc `dxos_reader`
`SELECT`. Việc sửa chữa drift so sánh các đặc quyền đang hoạt động và quyền của
Hasura với kế hoạch. Nó thu hồi mọi đặc quyền và xóa mọi quyền không được kế
hoạch khai báo.

## Một chủ thể cho mỗi cột {#one-owner-per-column}

| Cột | Chủ thể | Cách |
| --- | --- | --- |
| `id`, `created_by`, `org_unit_id` | Cơ sở dữ liệu | Gán khi insert bởi trigger lấy từ session, sau đó không thay đổi |
| `version`, `updated_at` | Cơ sở dữ liệu | Tăng bởi trigger sau mỗi update |
| `status` | Lệnh | Bắt đầu ở trạng thái ban đầu; chỉ lệnh cap-process mới thay đổi |
| Cột nghiệp vụ | Các vai trò manifest nêu ra | Allowlist insert và update theo vai trò; lệnh cũng có thể ghi các cột payload mà nó khai báo |

Validator của manifest từ chối quy tắc làm cho cột hệ thống có thể ghi, và quy
tắc insert không thể nêu một scope, vì cơ sở dữ liệu ghi người tạo và phòng ban.
Quyền update của một bảng quy trình chỉ chấp nhận các bản ghi ở trạng thái có
thể chỉnh sửa, do đó nội dung và trạng thái không thể lệch nhau.

## Cách một phiên bản bảo vệ thay đổi {#how-a-version-protects-a-change}

```mermaid
sequenceDiagram
    participant A as Manager A
    participant B as Manager B
    participant P as cap-process
    participant DB as PostgreSQL
    A->>DB: read request (SUBMITTED, version 2)
    B->>DB: read request (SUBMITTED, version 2)
    A->>P: approve, expected_version 2
    P->>DB: lock row, check access, state, version
    P->>DB: status BUDGET_REVIEW, trigger sets version 3, audit row, event, receipt
    P-->>A: 200, version 3
    B->>P: approve, expected_version 2
    P->>DB: lock row, check access
    P-->>B: 409, nothing written
``+

Một lệnh khóa bản ghi, kiểm tra quyền truy cập hiện tại, rồi so sánh phiên bản
và trạng thái đã lưu với request. Nếu một trong hai khác nhau, nó trả `409` và
không ghi trạng thái, audit row hoặc event. Manager B tải lại, thấy
`BUDGET_REVIEW` và phiên bản 3, và biết rằng request đã được tiếp tục xử lý.

GraphQL edit không nhận expected version, nhưng vẫn tăng nó. Đây là lý do một
lệnh an toàn sau edit: nếu người yêu cầu thay đổi số tiền đã trích dẫn sau khi
một người xem xét đã đọc bản ghi, lệnh của người xem xét mang phiên bản cũ và
bị từ chối.

Các dòng con đi theo cha. Việc thêm, thay đổi hoặc xóa một dòng của request khóa
bản ghi cha, tăng phiên bản của bản ghi cha, và bị từ chối sau khi cha rời khỏi
các trạng thái có thể chỉnh sửa. Một lệnh không bao giờ xử lý các dòng đã được
ai đó thay đổi sau khi caller đọc chúng.

## Thử lại không lặp lại một thay đổi {#retries-do-not-repeat-a-change}

Mỗi lệnh mang một `Idempotency-Key`. cap-process lưu một receipt cùng response
trong transaction của lệnh, được xác định bằng actor, application, record,
command và key, cùng fingerprint của request. Một lần retry với cùng key và
request trả về response đã lưu sau khi quyền truy cập được kiểm tra lại, vì vậy
một retry do mạng không chạy lệnh hai lần, và mất vai trò không bị bỏ qua. Cùng
key với request khác là `409`.

## Lịch sử xuất phát từ ghi có phiên bản {#history-follows-from-the-versioned-write}

Vì mọi thay đổi đều đi qua cùng trigger, mỗi phiên bản có một audit row với
actor, acting role, action và phiên bản. Audit row của một lệnh nêu tên lệnh,
vì vậy lịch sử của một bản ghi được đọc như "created, edited, submitted,
approved", mỗi mục đều nêu ai đã thực hiện trong vai trò nào. Xem
[lệnh và trạng thái](../building-blocks/commands-and-states.md) để biết cách
lệnh kiểm tra phiên bản và ghi audit row, và
[kiểm toán](../security/audit.md) để biết nội dung được ghi.

## Ví dụ: một đề nghị mua sắm {#example-a-procurement-request}

1. Người yêu cầu tạo một request ở `DRAFT` (phiên bản 1) và thêm hai dòng
   (phiên bản 3: mỗi dòng tăng phiên bản của bản ghi cha).
2. Trong tab trình duyệt thứ hai, cô ấy vẫn mở phiên bản 1 và nhấn **Submit**.
   Lệnh mang `expected_version` 1, và cap-process từ chối với `409`. Cô ấy tải
   lại và gửi phiên bản 3 cùng báo giá của nhà cung cấp được đính kèm.
3. Hai quản lý của phòng ban cô ấy xem request. Người phê duyệt đầu tiên thành
   công; người thứ hai nhận `409`.
4. Một quản lý tự tạo một request không thể phê duyệt nó: record filter của
   lệnh `approve` yêu cầu `created_by` khác với caller, vì vậy lệnh trả `403`
   trước khi kiểm tra phiên bản.

## Những bảo đảm bạn nhận được {#what-guarantees-you-get}

- Một lệnh dựa trên phiên bản cũ hoặc trạng thái nằm ngoài danh sách `from`
  không thay đổi gì.
- Thay đổi trạng thái, các cột payload, audit row, event và receipt cùng được
  commit hoặc không commit gì cả.
- Thử lại lệnh với cùng key không bao giờ áp dụng nó hai lần.
- Không client nào có thể đặt hoặc thay đổi người tạo, phòng ban, trạng thái
  hoặc phiên bản của bản ghi.

## Giới hạn {#limits}

- Nền tảng phát hiện xung đột; nó không hợp nhất chúng. Caller tải lại và đưa ra
  quyết định mới.
- GraphQL edit không so sánh phiên bản. Khi hai người cùng lúc chỉnh sửa một
  draft, bản ghi được ghi sau thắng; phiên bản bảo vệ lệnh, không bảo vệ các
  chỉnh sửa đồng thời trên cột nghiệp vụ.
- Chỉ lệnh mới thay đổi trạng thái. Không có edit chung dạng "set status".

## Liên quan {#related}

- [Ghi dữ liệu, phiên bản và kiểm toán](../../reference/data-contracts/writes-and-versions.md)
- [Quy tắc runtime](../../reference/runtime-rules.md#identity-roles-and-commands)
- [Schema manifest: quy tắc truy cập](../../reference/manifest/schema.md#access-rules)
  và [máy trạng thái](../../reference/manifest/schema.md#state-machine)
- [Lệnh và trạng thái](../building-blocks/commands-and-states.md)
- [Tổng quan dữ liệu](index.md) và [các khái niệm ngữ nghĩa](semantic-concepts.md)
- [Tích hợp UI: lệnh](../../tasks/develop/integrate-the-ui.md#5-change-a-records-state-commands)
