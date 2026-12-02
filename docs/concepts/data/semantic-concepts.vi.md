---
title: Quyền sở hữu khái niệm ngữ nghĩa
description: Cách quản trị khái niệm miền dùng chung, chủ thể ghi dữ liệu và bản sao, cũng như phần thiết kế đã được triển khai.
diataxis: explanation
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-11-30
---

# Quyền sở hữu các khái niệm ngữ nghĩa

[ADR 0002](../../adr/0002-semantic-schema-governance-and-cross-app-data-sync.md#3-three-scenario-governance-for-domain-attributes-tier-3)
giữ dữ liệu miền trong bảng của ứng dụng và chỉ cho phép các ứng dụng chia sẻ ý
nghĩa khi chúng khai báo rõ ràng. Hai ứng dụng thường có dữ liệu trông giống
nhau, chẳng hạn mã số thuế nhà cung cấp, chứng chỉ kỹ thuật viên hoặc trung
tâm chi phí. Tên cột giống nhau không có nghĩa dữ liệu mang cùng ý nghĩa; đưa
cột vào bảng Core dùng chung cũng sẽ khiến Core phình to theo từng ứng dụng.

Hiện nền tảng triển khai trường hợp đầu tiên bên dưới và từ chối xung đột bảng
cũng như vai trò. Các khái niệm dùng chung là thiết kế đã được chấp thuận nhưng
chưa được triển khai.

## Ba trường hợp {#three-cases}

| Trường hợp | Điều gì xảy ra | Trạng thái |
| --- | --- | --- |
| Thuộc tính độc lập | Mỗi ứng dụng giữ các cột riêng trong bảng `domain.*` của mình. Không có ghép nối hoặc đồng bộ. | Đã triển khai: mặc định cho mọi ứng dụng |
| Khái niệm dùng chung | Các cột trong nhiều ứng dụng liên kết với cùng một URI `semanticType`. Một ứng dụng là chủ thể ghi; các ứng dụng khác giữ bản sao chỉ đọc được cập nhật từ sự kiện của chủ thể ghi. | Thiết kế đã chấp thuận, chưa triển khai |
| Xung đột | Hai khai báo của cùng một khái niệm có kiểu không tương thích hoặc có hai chủ thể ghi sẽ bị từ chối trước khi áp dụng bất kỳ thay đổi nào. | Thiết kế đã chấp thuận, chưa triển khai cho khái niệm; xung đột bảng và vai trò hiện bị từ chối |

Chỉ tên cột giống nhau không bao giờ xác lập ý nghĩa dùng chung.

## Luồng của một khái niệm dùng chung {#how-a-shared-concept-would-flow}

```mermaid
flowchart LR
    O["Ứng dụng chủ thể ghi<br/>bảng domain có khái niệm"] -- "ghi có phiên bản,<br/>cùng transaction" --> E["core.outbox_events"]
    E -- "gửi đến flow đã triển khai" --> W["Workflow"]
    W -- "cập nhật bản sao" --> R1["Ứng dụng đọc A<br/>cột bản sao"]
    W -- "cập nhật bản sao" --> R2["Ứng dụng đọc B<br/>cột bản sao"]
```

Thiết kế tái sử dụng một số phần đã tồn tại: thao tác ghi có phiên bản, outbox
giao dịch và việc gửi workflow vốn đã mang các sự kiện command. Phần còn thiếu
là khai báo khái niệm: trường manifest, registry chủ thể sở hữu, hợp đồng gửi
bản sao và validator từ chối xung đột.

## Những gì hiện có {#what-exists-today}

- Parser manifest từ chối các trường không xác định; vì vậy manifest có trường
  `semanticType` sẽ bị từ chối thay vì bị bỏ qua âm thầm.
- Operator từ chối kế hoạch trong đó hai ứng dụng khai báo cùng một bảng domain
  hoặc vai trò. Mỗi bảng thuộc sở hữu của một ứng dụng.
- `sharedAccess` cấp quyền đọc cho các vai trò của ứng dụng đối với tập hợp cố
  định các bảng nền tảng và capability: `core.users`, `core.files`,
  `cap_hr.org_units`, `cap_hr.staff`, `cap_work.work_items` và
  `cap_data.devices`. Cơ chế này không cấp quyền ghi và không hiển thị bảng
  domain của ứng dụng khác.

## Ví dụ {#example}

Procurement lưu nhà cung cấp trong `domain.procurement_vendors`, do vai trò
tài chính duy trì. Giả sử một ứng dụng accounts-payable trong tương lai cũng
cần mã số thuế của từng nhà cung cấp. Hiện tại, ứng dụng này khai báo bảng nhà
cung cấp riêng và cột `tax_code` riêng; hai dữ liệu không liên quan với nhau.
Thiết kế dự kiến sẽ cho phép procurement sở hữu `urn:...:vendor_tax_code` và
accounts payable giữ một bản sao được cập nhật theo thay đổi từ procurement.
Nếu accounts payable cũng tự khai báo là chủ thể sở hữu, Operator sẽ từ chối kế
hoạch.

## Các bảo đảm {#what-guarantees-you-get}

- Chỉ vai trò và command của chính ứng dụng mới ghi dữ liệu domain của ứng dụng
  đó.
- Không có ghép nối ngầm: các ứng dụng chỉ chia sẻ dữ liệu qua những bảng nền
  tảng được liệt kê trong `sharedAccess`.

## Giới hạn {#limits}

- Hiện chưa có bản sao hoặc đồng bộ liên ứng dụng. Ứng dụng cần dữ liệu của ứng
  dụng khác phải tự duy trì bản sao do người dùng hoặc workflow của mình cập
  nhật.
- Định dạng URI khái niệm, registry quyền sở hữu và quy tắc xung đột chưa được
  quy định trong hợp đồng manifest.

## Liên quan {#related}

- [ADR 0002](../../adr/0002-semantic-schema-governance-and-cross-app-data-sync.md)
  và [ADR 0005](../../adr/0005-department-and-application-data-model.md)
- [Quyền sở hữu và phiên bản](ownership-and-versions.md) và
  [tổng quan dữ liệu](index.md)
- [Các bảng dùng chung](../../reference/data-contracts/shared-tables.md)
- [Schema manifest: shared access](../../reference/manifest/schema.md#shared-access)
- [Workflow và sự kiện](../building-blocks/workflows-and-events.md)
