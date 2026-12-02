---
title: Khối xây dựng
description: "Các thành phần tạo nên một ứng dụng: khả năng, lệnh và trạng thái, quy trình và sự kiện, cùng tệp."
diataxis: explanation
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-12-02
---

# Khối xây dựng

Một ứng dụng được lắp ráp từ một vài khối. Gói phần mềm khai báo ứng dụng;
các khả năng của Tier 2 cung cấp hành vi; lệnh chuyển các bản ghi của ứng dụng
giữa các trạng thái; sự kiện phát sinh từ các lệnh này thúc đẩy quy trình; và
các tệp được đính kèm vào bản ghi. Tác giả ứng dụng chỉ viết khai báo: một
manifest, các luồng Kestra tùy chọn và các tài liệu tri thức tùy chọn. Gói phần
mềm không chứa mã ứng dụng; App Shell hiển thị các màn hình từ manifest, và các
luồng chỉ được phép rẽ nhánh, ghi log và yêu cầu `cap-process` thực hiện một hiệu
ứng đã khai báo. Xem [Ứng dụng](applications.md) để biết manifest có thể
khai báo những gì.

| Trang | Giải thích |
| --- | --- |
| [Ứng dụng](applications.md) | Gói phần mềm: những gì nó khai báo và cách cài đặt |
| [Khả năng](capabilities.md) | Các dịch vụ Tier 2 dùng chung mà ứng dụng sử dụng |
| [Lệnh và trạng thái](commands-and-states.md) | Cách một bản ghi thay đổi trạng thái qua một lần ghi có kiểm tra, có phiên bản và có kiểm toán |
| [Workflow và sự kiện](workflows-and-events.md) | Cách thay đổi đã commit đến các luồng đã khai báo và chạy hiệu ứng của chúng đúng một lần |
| [Tệp](files.md) | Cách tệp bị cách ly, quét, đính kèm và phục vụ |

## Các khối kết nối với nhau {#how-the-blocks-connect}

```mermaid
flowchart LR
    PKG["Application package<br/>manifest, workflows, knowledge"]
    PROC["cap-process"]
    REC["Record<br/>state + version"]
    FILE["File<br/>QUARANTINED → CLEAN"]
    SCAN["ClamAV scan"]
    EVT["Outbox event<br/>command.committed"]
    FLOW["Kestra flow"]
    EFF["Effect<br/>cap-work work item"]

    PKG -- "declares commands,<br/>files, flows" --> PROC
    PROC -- "command" --> REC
    SCAN -- "marks" --> FILE
    FILE -- "attached, must be CLEAN" --> REC
    REC -- "same transaction" --> EVT
    EVT -- "delivered" --> FLOW
    FLOW -- "requests, via cap-process" --> EFF
    EFF -- "points back at" --> REC
```

Các mũi tên là những liên kết duy nhất giữa các khối; mỗi khối cũng dựa vào các
dịch vụ Tier 1, chẳng hạn PostgreSQL và Keycloak. Một bản ghi không biết luồng
nào phản ứng với nó, và một luồng không thể thay đổi bản ghi trực tiếp. Một tệp
được tải lên chỉ có thể truy cập được bởi người tải lên hoặc thông qua bản ghi
lưu giữ tệp đó. Các tài liệu tri thức do gói phần mềm cung cấp không phải là
tệp đính kèm của bản ghi: `cap-ai` chỉ phục vụ chúng cho các vai trò mà gói
phần mềm nêu tên ([Nguồn tri thức](../intelligence/knowledge-sources.md)).

## Ví dụ: một yêu cầu mua sắm {#example-one-procurement-request}

| Khối | Trong mua sắm |
| --- | --- |
| Ứng dụng | `apps/procurement`: bốn vai trò, yêu cầu, nhà cung cấp, mục dòng và thư viện tri thức |
| Khả năng | `cap-process` (lệnh và tệp), `cap-hr` (bộ phận), `cap-work` (mục công việc) và `cap-ai` (tri thức ứng dụng) |
| Lệnh và trạng thái | `submit`, `approve`, `approve_budget`, `reject` và `cancel`, chuyển yêu cầu từ `DRAFT` qua `SUBMITTED` và `BUDGET_REVIEW` tới `APPROVED`, hoặc tới `REJECTED` hoặc `CANCELLED` |
| Workflow và sự kiện | `procurement_approval_flow` mở một mục công việc xét duyệt khi `submit` và đóng mục đó khi `approve`, `reject` hoặc `cancel` |
| Tệp | Báo giá nhà cung cấp trong `quote_file_id`, bắt buộc `CLEAN` trước `submit` và cả hai lượt phê duyệt |

Một người yêu cầu gửi yêu cầu, quản lý của bộ phận họ phê duyệt, và bộ phận tài
chính xem xét ngân sách. Mỗi bước là một lệnh; mục xét duyệt của quản lý là một
hiệu ứng quy trình; báo giá là một tệp đã được quét. Tài chính không nhận mục
công việc: yêu cầu xuất hiện trong hộp thư bản ghi của tài chính vì trạng thái
`BUDGET_REVIEW` cho phép vai trò tài chính chạy `approve_budget`.

## Những gì được bảo đảm {#what-guarantees-you-get}

- Backend thực thi quy tắc của từng khối: `cap-process` kiểm tra mọi lệnh và
  tệp đính kèm, cơ sở dữ liệu ghi nhận quyền sở hữu và phiên bản, và chỉ trình
  quét mới đánh dấu tệp là `CLEAN`.
- Các khối gặp nhau qua các bản ghi bền vững (hàng bản ghi, outbox, hàng tệp).
  Một workflow engine bị dừng làm trễ hiệu ứng nhưng không làm mất hiệu ứng nào.
  Một trình quét bị dừng để các tệp mới ở trạng thái `QUARANTINED`, nên các
  lệnh yêu cầu tệp `CLEAN`, chẳng hạn `submit`, sẽ bị từ chối bằng `422` cho
  đến khi quét tiếp tục.

## Giới hạn {#limits}

- Một ứng dụng chỉ có thể kết hợp các khối đã tồn tại. Một loại hiệu ứng, sự
  kiện hoặc kiểu tệp mới là thay đổi của Tier 2.
- Các khối `cap-data` (sự kiện OT, xuất dữ liệu và business intelligence) chưa
  được đưa vào dịch vụ, dù `ENABLED_CAPABILITIES` liệt kê `cap-data` và cơ sở
  dữ liệu đã tạo schema của nó. Xem
  [Chưa được triển khai](../architecture/index.md#not-yet-implemented).

## Liên quan {#related}

- [Kiến trúc](../architecture/index.md)
- [Tham chiếu Manifest](../../reference/manifest/index.md)
- [Hợp đồng dữ liệu](../../reference/data-contracts/index.md)
- [Xây dựng ứng dụng đầu tiên](../../tutorials/first-application.md)
