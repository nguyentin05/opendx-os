---
title: Dữ liệu
description: Dữ liệu được lưu ở đâu trong một cài đặt, ai được phép ghi từng phần và cách thay đổi được quản lý phiên bản và ghi nhận.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Dữ liệu

Một cài đặt phục vụ một tổ chức và lưu dữ liệu của tổ chức đó trong một cơ sở
dữ liệu PostgreSQL. Cơ sở dữ liệu có ba tầng. Mỗi tầng có một chủ sở hữu và chỉ
chủ sở hữu mới được ghi vào tầng đó. Các ứng dụng có bảng riêng và không bao giờ
ghi vào bảng của ứng dụng khác. Một bản ghi thay đổi sẽ nhận phiên bản mới và
một hàng kiểm toán trong cùng một giao dịch; một lệnh cũng thêm một sự kiện
bền vững.

## Ba tầng dữ liệu {#three-layers-of-data}

```mermaid
flowchart TB
    subgraph Core["core: Tier 1 kernel"]
        U["users, roles, user_roles"]
        R["apps, capabilities, app_deployments"]
        F["files"]
        A["audit_logs, outbox_events"]
    end
    subgraph Cap["Capability schemas: Tier 2"]
        HR["cap_hr: org_units, staff"]
        WK["cap_work: work_items"]
        PR["cap_process: command_receipts"]
        AI["cap_ai: knowledge, models"]
    end
    subgraph Dom["domain: Tier 3, tables per application"]
        PQ["procurement_requests, procurement_items, procurement_vendors"]
        TS["timesheet tables"]
    end
    Dom -- "created_by" --> U
    Dom -- "org_unit_id (with cap-hr)" --> HR
    Dom -- "attachments" --> F
    Cap --> Core
```

| Tầng | Lưu trữ | Được ghi bởi |
| --- | --- | --- |
| `core` | Danh tính, vai trò và người nắm vai trò, registry ứng dụng và khả năng, tệp, nhật ký kiểm toán và event outbox | Các dịch vụ nền tảng qua quyền hạn hẹp và hàm được kiểm toán (`dxos-authz`, `cap-process`, Operator) |
| Schema khả năng (`cap_*`) | Những gì một khả năng cần: bộ phận và nhân viên, mục công việc, command receipt, tri thức và thiết lập model | Dịch vụ riêng của khả năng; thay đổi bộ phận và nhân viên chỉ qua hàm cơ sở dữ liệu được kiểm toán |
| `domain` | Các bảng mỗi ứng dụng khai báo trong manifest | Hasura (tạo và chỉnh sửa, theo quyền của vai trò) và `cap-process` (lệnh) |

Các phụ thuộc chỉ trỏ xuống dưới. `core` không bao giờ tham chiếu đến khả năng
hay bảng ứng dụng, và một khả năng không bao giờ tham chiếu đến bảng ứng dụng.
Một bảng ứng dụng có thể tham chiếu `core.users`, `core.files` và, khi ứng dụng
khai báo `cap-hr`, `cap_hr.org_units`.

## Hai nhãn trên dữ liệu {#two-labels-on-data}

Dữ liệu mang hai nhãn độc lập
([ADR 0005](../../adr/0005-department-and-application-data-model.md)):

- **Ứng dụng.** Mọi bảng miền thuộc về ứng dụng duy nhất khai báo bảng đó.
  Các hàng dùng chung do ứng dụng tạo ra, chẳng hạn tệp, mục công việc, hàng
  kiểm toán và sự kiện, mang `app_id`. Vai trò của một ứng dụng chỉ xem các hàng
  thuộc ứng dụng đó trong các bảng này.
- **Bộ phận.** Khi một ứng dụng khai báo `cap-hr`, mỗi bản ghi cấp cao nhất của
  ứng dụng nhận một `org_unit_id`. Một trigger cơ sở dữ liệu đặt giá trị này từ
  bộ phận của người tạo trong `cap_hr.staff`. Phạm vi `department` đọc nhãn này.

Cơ sở dữ liệu đặt cả hai nhãn và `created_by`. Khách hàng không thể chọn chúng,
và chúng không bao giờ thay đổi sau khi bản ghi được chèn.

## Cách một bản ghi thay đổi {#how-a-record-changes}

Một bản ghi thay đổi theo một trong hai cách, và cả hai đều đi qua các trigger
cơ sở dữ liệu giống nhau:

- **Chỉnh sửa nội dung** qua GraphQL. Hasura kiểm tra quyền chèn hoặc cập nhật
  của vai trò. Đối với bảng quy trình, chỉ cho phép chỉnh sửa trong các trạng
  thái có thể chỉnh sửa.
- **Thay đổi trạng thái** qua lệnh gửi tới `cap-process`. Lệnh kiểm tra vai trò,
  phạm vi, bộ lọc bản ghi, trạng thái và `expected_version`, sau đó ghi trạng
  thái mới cùng mọi cột payload đã khai báo trong một câu lệnh.

Dù bằng cách nào, một trigger cũng tăng `version` và ghi hàng kiểm toán trong
cùng giao dịch. Một lệnh còn ghi sự kiện và receipt idempotency trong giao dịch
đó. [Quyền sở hữu và phiên bản](ownership-and-versions.md) giải thích lý do.

## Ví dụ: một yêu cầu mua sắm {#example-a-procurement-request}

Một người yêu cầu tạo một yêu cầu. Cơ sở dữ liệu ghi người đó là `created_by`,
đặt bộ phận của người đó làm `org_unit_id`, khởi tạo bản ghi ở trạng thái
`DRAFT` ở phiên bản 1 và ghi một hàng kiểm toán `INSERT` trong chuỗi
`procurement`. Người đó thêm hai dòng mục hàng trong bảng con
`procurement_items`; mỗi dòng làm tăng phiên bản của yêu cầu cấp cha. Người đó
gửi yêu cầu bằng phiên bản lần cuối đã đọc. Bản ghi chuyển sang `SUBMITTED`, và
`cap-process` ghi hàng kiểm toán, sự kiện `command.committed` và receipt cùng
nhau.

Yêu cầu chỉ tồn tại trong `domain.procurement_requests`, một bảng chỉ do ứng dụng
mua sắm khai báo. Quản lý của người đó đọc bản ghi qua một bộ lọc theo bộ phận
trên cùng bảng đó. Không có bản sao nào được gửi sang ứng dụng khác.

## Những gì được bảo đảm {#what-guarantees-you-get}

- Mỗi bảng có một chủ sở hữu. Operator từ chối ứng dụng thứ hai khai báo cùng
  bảng hoặc vai trò.
- Nhãn danh tính, quyền sở hữu và bộ phận đến từ máy chủ, không bao giờ từ phần
  thân yêu cầu.
- Mọi thay đổi đối với bản ghi miền đều có phiên bản và hàng kiểm toán trong
  cùng giao dịch. Một thay đổi bị từ chối không ghi gì cả.
- Các bản ghi của bảng quy trình và bảng thường không bao giờ bị xóa. Chúng kết
  thúc ở trạng thái cuối như `CANCELLED`. Chỉ hàng con mới có thể bị xóa, và
  chỉ khi bản ghi cha vẫn ở trạng thái có thể chỉnh sửa.

## Giới hạn {#limits}

- Các ứng dụng không chia sẻ dữ liệu ghi được. Một khái niệm được chia sẻ giữa
  các ứng dụng với một chủ sở hữu ghi được được chấp nhận như một thiết kế
  nhưng chưa được triển khai; xem
  [semantic concepts](semantic-concepts.md).
- Một bản ghi giữ bộ phận mà bản ghi được tạo trong đó. Khi một người chuyển sang
  bộ phận khác, các bản ghi trước đó của họ không bị di chuyển.
- Trong một ứng dụng sử dụng `cap-hr`, người không có bộ phận không thể tạo bản
  ghi: thao tác chèn bị từ chối cho đến khi quản trị viên đặt bộ phận cho họ.
- Lưu trữ OT và BI trong `cap-data` chỉ tồn tại dưới dạng schema; dịch vụ của nó
  dự kiến cho phiên bản v1.1.0.

## Liên quan {#related}

- [Quyền sở hữu và phiên bản](ownership-and-versions.md) và
  [khái niệm ngữ nghĩa](semantic-concepts.md)
- [Bảng dùng chung](../../reference/data-contracts/shared-tables.md),
  [bảng miền](../../reference/data-contracts/domain-tables.md) và
  [ghi dữ liệu, phiên bản và kiểm toán](../../reference/data-contracts/writes-and-versions.md)
- [Danh tính, vai trò và phạm vi](../../reference/data-contracts/identity-and-roles.md)
- [Schema Manifest](../../reference/manifest/schema.md)
- [Kiểm toán](../security/audit.md)
- [Yêu cầu](../../tasks/use/requests.md)
