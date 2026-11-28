---
title: Kiến trúc kết hợp theo ba tầng
description: Core dùng chung với các bảng miền nghiệp vụ được cô lập, quyết định kiến trúc ba tầng ban đầu.
diataxis: explanation
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-05
---


# ADR 0001: Kiến trúc kết hợp ba tầng với Core dùng chung và các bảng miền nghiệp vụ được cô lập

- **Trạng thái:** Đã chấp thuận; quy tắc mỗi ứng dụng chỉ có một bảng trong quyết định 2 đã được [ADR 0008](0008-an-application-declares-several-tables.vi.md) thay thế.
- **Ngày:** 2026-11-05

> **Đã được thay thế một phần:** [ADR 0005](0005-department-and-application-data-model.vi.md) thay thế cơ chế cô lập theo workspace và cách bố trí các thực thể dùng chung bằng mô hình một tổ chức. Các nguyên tắc kiến trúc không bị ảnh hưởng vẫn tiếp tục có hiệu lực; những ví dụ bên dưới chỉ mang tính lịch sử nếu có nội dung mâu thuẫn với ADR 0005.

## Bối cảnh

Các nền tảng chuyển đổi số doanh nghiệp phải đối mặt với mâu thuẫn cơ bản giữa:

1. **Các ốc đảo dữ liệu (Data Silos):** Các ứng dụng riêng biệt của từng phòng ban tạo ra các bản ghi dữ liệu gốc về nhân viên/work item trùng lặp và không thể liên kết các workflow liên phòng ban.
2. **Các bảng dùng chung rộng nhưng thưa dữ liệu (Wide Sparse Shared Tables) (`shared.tasks`):** Việc nhồi nhét các cột từ nhiều ứng dụng thuộc các miền nghiệp vụ khác nhau vào một bảng cơ sở dữ liệu duy nhất gây xung đột trạng thái giữa các miền, vi phạm nguyên tắc chuẩn hóa quan hệ và làm hỏng các truy vấn chỉ lấy một phần cột.

## Quyết định

1. **Ranh giới kiến trúc kết hợp ba tầng:**
   - **Tier 1 (`platform/` + `operator/`):** Các dịch vụ hạ tầng không có giao diện người dùng (`PostgreSQL`, `Hasura`, `Keycloak`, `APISIX`, `Kestra`, `SeaweedFS + ClamAV`, `OpenBao`), được cấu hình theo cơ chế ngoài luồng bởi `dxos-operator`.
   - **Tier 2 (`capabilities/` + `workspace-ui/`):** Các capability H-P-D-I có thể tích hợp linh hoạt (`cap-process`, `cap-data`, `cap-ai`) và App Shell giao diện người dùng được điều khiển bằng schema, đọc dữ liệu từ `core.app_registry` và `core.capability_registry`.
   - **Tier 3 (`apps/*`):** Các gói miền nghiệp vụ theo hướng khai báo (`maintenance`, `procurement`, `timesheet`), được định nghĩa thông qua `manifest.yaml`, `workflows/*.yaml` và `knowledge/*.md`.
2. **Các thực thể Core dùng chung (`core.*`) + Các bảng miền nghiệp vụ được cô lập (`domain.*`):**
   - Các thực thể dữ liệu gốc dùng chung (`core.employees`, `core.devices`, `core.work_items`) được lưu trong `core.*` với ràng buộc duy nhất kết hợp `(workspace_id, id)`.
   - Mỗi ứng dụng Tier 3 sở hữu một bảng riêng biệt trong `domain.*`, sử dụng khóa ngoại kết hợp trong cùng workspace `(workspace_id, <foreign_id>)` và có `status` độc lập cùng `version` do server tăng.
3. **Tách biệt CRUD và các lệnh chuyển trạng thái có kiểm soát version:**
   - Hasura xử lý các thao tác đọc có lọc và những chỉnh sửa bản nháp được cho phép, trong khi trigger `BEFORE UPDATE` tăng `version` chính xác một lần cho mỗi lần sửa đổi.
   - Tất cả các thao tác chuyển trạng thái được thực thi nguyên tử thông qua các Command của `cap-process`, với `expected_version` và biên nhận idempotency.

## Hệ quả

- Các ứng dụng thuộc những miền nghiệp vụ khác nhau có thể dùng chung ngữ cảnh dữ liệu gốc (`core.employees`, `core.work_items`) với cơ chế cô lập quan hệ nghiêm ngặt, đồng thời không bao giờ ghi đè trạng thái vòng đời của ứng dụng khác (`S01`, `S04`, `S05`).
- Có thể tích hợp các ứng dụng miền nghiệp vụ mới thông qua `dxos-operator` mà không cần chỉnh sửa mã runtime của Tier 1 hoặc Tier 2.
