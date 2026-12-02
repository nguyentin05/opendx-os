---
title: Capability
description: Capability Tier 2 sở hữu điều gì, capability nào đang tồn tại và ứng dụng sử dụng chúng ra sao.
diataxis: explanation
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-12-02
---

# Capability

Capability là một dịch vụ Tier 2 dùng lại, sở hữu một lĩnh vực hành vi dùng
chung: một schema, các quy tắc thay đổi schema và API mà các ứng dụng gọi.
Các ứng dụng không triển khai lại hành vi đó; chúng khai báo capability và
nhận bảng, quyền cùng màn hình của capability.

Các chữ cái **H-P-D-I** đặt tên cho các lĩnh vực capability (Human, Process,
Data và Intelligence). `cap-work` là capability xuyên ngang cho work item,
chứ không phải chữ cái thứ năm.

| Capability | Lĩnh vực | Trách nhiệm | Trạng thái |
| --- | --- | --- | --- |
| `cap-hr` | Human | Phòng ban và nhân viên; phạm vi `department` đọc dữ liệu này | Dịch vụ và schema |
| `cap-process` | Process | Command có version, xác thực nghiệp vụ, tải lên và quét file, lịch sử bản ghi và workflow event | Dịch vụ và schema |
| `cap-work` | Cross-cutting | Work item được mở và đóng bởi workflow effect, đọc qua Hasura | Chỉ schema; cap-process ghi các work item. Dịch vụ và bảng Kanban đang được lên kế hoạch |
| `cap-data` | Data | Xác thực và khử trùng lặp OT, export đã đối soát, BI và lineage | Chỉ schema; dịch vụ chuyển sang `cap_data` trong v1.1.0 |
| `cap-ai` | Intelligence | Nhập tri thức, truy xuất theo phạm vi, trích dẫn, thư viện cá nhân và Assistant | FastAPI và Celery worker dùng chung một Python image |
| `workspace-ui` | App Shell | Điều hướng theo registry, danh sách, form, chi tiết bản ghi, inbox, Công việc của tôi, trang tri thức và Assistant | Đã triển khai; Kanban, Calendar và các view OT/BI chưa có |

## Cách capability và ứng dụng gặp nhau {#how-capabilities-and-applications-meet}

```mermaid
flowchart TB
    subgraph APP["apps/procurement/manifest.yaml"]
        CAPS["spec.capabilities:<br/>cap-process, cap-hr, cap-work, cap-ai"]
        SA["spec.sharedAccess:<br/>core.users, cap_hr.org_units,<br/>core.files, cap_work.work_items"]
    end
    subgraph T2["Tier 2"]
        PROC["cap-process<br/>cap_process.*"]
        HR["cap-hr<br/>cap_hr.*"]
        WORK["cap-work<br/>cap_work.*"]
        AI["cap-ai<br/>cap_ai.*"]
    end
    REG[("core.capabilities<br/>enabled per installation")]
    CAPS -- "must be enabled" --> REG
    PROC & HR & WORK & AI -- "registered in" --> REG
    SA -. "read-only columns, per role" .-> HR & WORK
    PROC -- "commands, files, effects" --> APP
```

Một ứng dụng nêu tên các capability mà nó cần và các cột dùng chung mà nó được
phép đọc. Capability cung cấp hành vi; manifest cung cấp dữ liệu và quy tắc.

## Capability sở hữu những gì {#what-a-capability-owns}

- **Schema của nó.** `cap_hr.*`, `cap_process.*`, `cap_work.*`, `cap_data.*`
  và `cap_ai.*` thuộc về capability, không thuộc về ứng dụng. Tham chiếu
  [bảng dùng chung](../../reference/data-contracts/shared-tables.md) liệt kê
  chúng.
- **Registration của nó.** Capability đăng ký chính nó trong
  `core.capabilities`. Các ứng dụng khai báo capability cần dùng trong
  `spec.capabilities`; Operator từ chối gói nêu một capability mà bản cài đặt
  chưa bật.
- **Vòng đời của nó.** Bootstrap tạo schema của mỗi capability được liệt kê
  trong `ENABLED_CAPABILITIES` và đánh dấu capability đó đã bật; cap-ai tự
  đăng ký khi dịch vụ của nó bootstrap AI schema. Cơ sở dữ liệu từ chối tắt
  capability mà một ứng dụng đã cài đặt vẫn đang sử dụng. Tắt một capability
  không dùng không xóa dữ liệu đã lưu, và bật lại không tạo lại các dòng đã
  bị xóa.
- **Hợp đồng của nó.** Bảng, route và event của capability là một hợp đồng.
  Thay đổi chúng là thay đổi Tier 2, cần một quyết định rõ ràng, không phải
  một workaround ở phía ứng dụng.

## Ứng dụng sử dụng capability như thế nào {#how-an-application-uses-a-capability}

| Khai báo | Tác động |
| --- | --- |
| `spec.capabilities: [cap-process]` | Bắt buộc với mọi ứng dụng: lệnh, version, file và event |
| `+ cap-hr` | Thêm phòng ban, phạm vi `department` và `org_unit_id` |
| `+ cap-work` | Cho phép workflow mở và đóng work item |
| `+ cap-ai` | Bật thư viện tri thức của ứng dụng và thư viện cá nhân |
| `spec.sharedAccess` | Quyền truy cập chỉ đọc vào một catalog đóng các bảng dùng chung, kèm cột và vai trò được phép đọc |

Ứng dụng không bao giờ đọc bảng miền của ứng dụng khác. Nó đọc bảng capability
dùng chung thông qua `sharedAccess`, và capability thực thi vai trò cùng phạm vi
hiện tại của người gọi. Xem [schema manifest](../../reference/manifest/schema.md#top-level)
để biết các trường chính xác.

## Ví dụ: procurement nhận được gì miễn phí {#example-what-procurement-gets-for-free}

Procurement khai báo `cap-process`, `cap-hr`, `cap-work` và `cap-ai` mà không
viết code. Từ chúng, ứng dụng nhận được:

- từ `cap-process`: các lệnh `submit`, `approve`, `approve_budget`, `reject`
  và `cancel` kèm kiểm tra version, receipt và audit; tải lên, quét và tải
  xuống báo giá; lịch sử bản ghi; và phân phối event của ứng dụng đến flow;
- từ `cap-hr`: phòng ban của requester được ghi trên mỗi yêu cầu, giúp manager
  chỉ thấy các yêu cầu thuộc phòng ban của mình;
- từ `cap-work`: các work item xem xét mà workflow mở và đóng, hiển thị cho
  manager;
- từ `cap-ai`: thư viện tri thức của ứng dụng mà requester, manager và finance
  có thể tìm kiếm, và vai trò knowledge manager duy trì.

Các ứng dụng bảo trì và chấm công tái sử dụng cùng code `cap-process` cho
các state và lệnh riêng của chúng.

## Capability không phải là gì {#what-a-capability-is-not}

- Nó không phải là ứng dụng: capability không có workflow nghiệp vụ riêng.
- Nó không phải backend riêng cho từng ứng dụng: một `cap-process` phục vụ mọi
  ứng dụng đã cài đặt, còn manifest điều khiển hành vi của nó.
- Nó không phải nơi để đặt nhánh đặc thù ứng dụng. Code dùng chung tiêu thụ
  identifier trong manifest; `make check-architecture` từ chối nhánh theo tên
  ứng dụng ở Tier 1 và Tier 2.

## Chọn nơi đặt một thay đổi {#choosing-where-a-change-belongs}

Đặt thay đổi ở tầng thấp nhất có thể sở hữu nó:

1. Nếu thay đổi đặc thù dữ liệu, state hoặc màn hình của một ứng dụng, nó thuộc
   manifest của ứng dụng đó.
2. Nếu nhiều ứng dụng cần cùng hành vi, nó thuộc về một capability và cần một
   hợp đồng cùng bản ghi quyết định.
3. Nếu đó là hạ tầng mà không ứng dụng nào nên sở hữu, nó thuộc Tier 1.

## Những bảo đảm bạn nhận được {#what-guarantees-you-get}

- Một implementation cho mỗi hành vi phục vụ mọi ứng dụng, nên bản sửa trong một
  capability có tác dụng với tất cả.
- Một ứng dụng không thể được cài đặt với capability chưa bật, và capability
  đang được sử dụng không thể bị tắt.
- Các ứng dụng chỉ đọc bảng dùng chung qua các cột và vai trò mà manifest khai báo.

## Giới hạn {#limits}

- Ứng dụng chỉ có thể sử dụng những gì capability đã cung cấp. Hành vi mới,
  chẳng hạn một loại effect mới, là thay đổi Tier 2.
- Việc bật capability xảy ra trong bootstrap; không có API hoặc màn hình để
  bật hoặc tắt capability.
- `cap-work` chưa có dịch vụ, và `cap-data` chưa vào trạng thái dịch vụ.

## Liên quan {#related}

- [Ba tầng](../architecture/tiers.md) để xem sơ đồ thành phần đầy đủ
- [Ứng dụng](applications.md)
- [Bảng dùng chung](../../reference/data-contracts/shared-tables.md) và
  [route capability](../../reference/api/capability-routes.md)
- [Cấu hình](../../reference/configuration.md)
