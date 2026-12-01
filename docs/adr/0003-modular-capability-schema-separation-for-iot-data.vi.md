---
title: Tách biệt schema của capability đối với dữ liệu IoT
description: Tách biệt schema của nhân Core với các schema dữ liệu do capability quản lý.
diataxis: explanation
status: active
last_reviewed: 2026-11-05
source_reviewed: 2026-11-05
---


# ADR 0003: Tách biệt schema của nhân Core và các schema dữ liệu capability có thể tích hợp linh hoạt (cap-data)

- **Trạng thái:** Đã chấp thuận
- **Ngày:** 2026-11-05

> **Được thay thế một phần:** [ADR 0005](0005-department-and-application-data-model.md) thay thế cơ chế cô lập theo workspace và cách bố trí các thực thể dùng chung bằng mô hình một tổ chức. Các nguyên tắc kiến trúc không bị ảnh hưởng vẫn tiếp tục có hiệu lực; những ví dụ bên dưới được xem là ví dụ lịch sử nếu có nội dung mâu thuẫn với ADR 0005.

## Bối cảnh {#context}

Trong OpenDX-OS, chúng tôi phân biệt hai nhóm:

1. **Nhân hệ thống doanh nghiệp phổ quát (Universal Enterprise Kernel):** Các thành phần nền tảng cần thiết cho *mọi* tổ chức, bất kể ngành nghề hoạt động (tenant, nhân viên, định tuyến tác vụ công việc, tệp, nhật ký kiểm toán chỉ cho phép ghi nối tiếp, outbox giao dịch, registry dịch vụ/ứng dụng).
2. **Công nghệ vận hành chuyên biệt (OT) và dữ liệu đo từ xa (Telemetry):** Các tài sản máy móc vật lý (`devices`) và dữ liệu cảm biến được ghi nhận với tần suất cao (`ot_events`).

Trong các môi trường triển khai không thuộc lĩnh vực sản xuất (chẳng hạn như quản trị văn phòng thuần túy, mua sắm, phê duyệt tài chính, chấm công), máy móc vật lý và luồng dữ liệu cảm biến không tồn tại. Việc đưa cố định `devices` và `ot_events` vào schema nhân hệ thống cơ sở sẽ vi phạm **Nguyên tắc Microkernel (Microkernel Principle)**, đồng thời buộc các môi trường triển khai chỉ phục vụ công tác hành chính phải gánh thêm những khái niệm về IoT công nghiệp.

## Quyết định {#decision}

Chúng tôi tách biệt về mặt vật lý quá trình khởi tạo cơ sở dữ liệu thành hai lớp riêng biệt:

### 1. Schema nhân Core thuần túy (`01_core_schema.sql`) {#1-pure-core-kernel-schema-01_core_schemasql}

Chỉ chứa các thành phần nền tảng phổ quát của hệ thống:

- `core.workspaces`: Ranh giới cô lập đa tenant.
- `core.employees`: Định danh nhân sự phổ quát (`id, workspace_id, full_name, email, department`).
- `core.work_items`: Cơ chế định tuyến công việc cốt lõi với khả năng gán cho nhân viên theo cách tổng quát (`id, workspace_id, title, description, priority, assigned_employee_id`). Không chứa bất kỳ cột nào dành riêng cho thiết bị, qua đó thực thi Nguyên tắc đặc quyền tối thiểu trên tất cả các miền nghiệp vụ không thuộc lĩnh vực sản xuất.
- `core.file_objects`: Metadata về việc cách ly blob và quét bằng ClamAV.
- `core.audit_logs`: Nhật ký kiểm toán dạng chuỗi liên kết bằng mã băm SHA-256, được tuần tự hóa.
- `core.outbox_events`: Bus sự kiện giao dịch phổ quát phục vụ các workflow bất đồng bộ và hoạt động tích hợp.
- `core.bump_domain_record_version()`: Trigger OCC tăng phiên bản ở phía máy chủ.

### 2. Các registry của nhân Core và phần mở rộng được đánh số (`platform/postgres/init/`) {#2-numbered-core-kernel-extension-registries-platformpostgresinit}

Được tổ chức thành các tệp khởi tạo theo thứ tự tuần tự, do Docker PostgreSQL thực thi nguyên bản:

- `01_core_schema.sql`: Cô lập tenant ở cấp Core, định danh nhân viên phổ quát, work item tổng quát, blob được cách ly, chuỗi liên kết mã băm kiểm toán được tuần tự hóa, bus outbox lưu trữ bền vững và hàm tăng phiên bản OCC.
- `02_capability_registry.sql`: Danh mục capability Tier 2 động (`core.capability_registry`).
- `03_app_registry.sql`: Danh mục manifest ứng dụng Tier 3 động (`core.app_registry`).
- `04_capabilities.sh`: Bộ nạp capability động, thực thi các capability đã được bật.

### 3. Các module capability có thể tích hợp linh hoạt (`platform/postgres/capabilities/`) {#3-pluggable-capability-modules-platformpostgrescapabilities}

Được tách thành các schema capability độc lập và chỉ được nạp có điều kiện khi khởi động thông qua `04_capabilities.sh` (được lọc theo `ENABLED_CAPABILITIES`):

- `cap_process.sql` ([P]): Điều phối quy trình và các chuyển đổi OCC, biên nhận idempotency của lệnh (`core.command_receipts`) và theo dõi idempotency của các bước workflow (`core.processed_workflow_steps`).
- `cap_data.sql` ([D]): Danh mục máy móc vật lý (`core.devices`), liên kết tác vụ IoT (`core.device_work_items`), tiếp nhận dữ liệu đo từ xa (`core.ot_events`) và xuất dữ liệu sang lakehouse/truy vết nguồn gốc dữ liệu (`core.export_batches`, `core.data_lineage`).
- `cap_ai.sql` ([I]): Đăng ký capability OCR bằng AI và RAG theo chính sách workspace.

### 4. Quyền truy cập ứng dụng được kiểm soát theo capability {#4-capability-gated-application-access}

Các ứng dụng miền nghiệp vụ (Tier 3) khai báo những capability cần thiết trong `manifest.yaml`:

```yaml
capabilities:
  - name: cap-data
    required: true
```

Các ứng dụng không khai báo `cap-data` (ví dụ: `procurement`, `timesheet`) sẽ không được cấp bất kỳ quyền Hasura nào hoặc khả năng truy vấn thông qua relationship đối với các bảng thiết bị hay dữ liệu đo từ xa.

## Hệ quả {#consequences}

- **Nhân hệ thống thuần túy:** Schema cơ sở dữ liệu Core luôn rõ ràng, gọn nhẹ và có thể áp dụng phổ quát cho mọi miền nghiệp vụ.
- **Khởi tạo Docker nguyên bản:** Schema Core ban đầu và các registry được thực thi tuần tự (`01`, `02`, `03`) trực tiếp thông qua `/docker-entrypoint-initdb.d/`, không cần các script runner phức tạp trong thư mục con.
- **Capability có thể tích hợp linh hoạt:** Chỉ các capability Tier 2 tùy chọn mới được đặt trong `platform/postgres/capabilities/`.
- **Nạp capability có điều kiện:** Các môi trường triển khai doanh nghiệp không sử dụng máy móc IoT sẽ không nạp `cap_data.sql` và không có bất kỳ bảng IoT nào trong PostgreSQL.
