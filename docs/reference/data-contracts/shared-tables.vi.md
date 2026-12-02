---
title: Các bảng dùng chung
description: Các bảng core và vùng lưu trữ do các chức năng (capabilities) quản lý mà mọi bản cài đặt đều sử dụng chung.
diataxis: reference
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-11-30
---


# Các bảng dùng chung

Tier 1 (`core`) không bao giờ tham chiếu đến các bảng Tier 2 hoặc Tier 3. ID
thực thể là UUID; ID kiểm toán là BIGSERIAL.

| Bảng | Các trường và ràng buộc |
| --- | --- |
| `core.users` | `id` (= Keycloak `sub`), `email` (duy nhất, không phân biệt chữ hoa/thường), `display_name`, `status` (`ACTIVE`/`DISABLED`). Bản sao một chiều của danh tính Keycloak: `dxos-authz` thêm hàng khi người dùng gửi yêu cầu lần đầu và cập nhật `email`, `display_name` khi token cho thấy có thay đổi. Chỉ khi đặt `KEYCLOAK_DIRECTORY_SECRET` (client `dxos-directory`), dịch vụ mới đồng bộ `email`, `display_name` và `status` với directory theo chu kỳ `ACCOUNT_SYNC_INTERVAL` (mặc định 5 phút); nếu không, tài khoản bị vô hiệu hóa trong Keycloak vẫn hoạt động cho đến khi access token hết hạn. Tài khoản `DISABLED` bị từ chối. Không vai trò runtime nào được xóa hàng. Đồng bộ `DISABLED` cần `core.mirror_account_status`, được cài bởi `0008_account_status.sql`; bản cài đặt hiện có áp dụng bằng `scripts/migrate-core.sh --database-url-env DATABASE_URL --through 0008` |
| `core.roles` | `name`, chủ sở hữu `app_id` hoặc `cap_id` (nhiều nhất một; cả hai đều vắng mặt với vai trò nền tảng), `description` |
| `core.user_roles` | `(user_id, role_name)`, `granted_by`, `granted_at`: bản ghi duy nhất cho biết ai đang giữ vai trò nào. Platform operator thay đổi bảng qua `dxos-authz`, gọi `core.grant_role` và `core.revoke_role`; mọi thay đổi được kiểm toán trong chuỗi `core` |
| `core.apps` | `app_id`, `display_name`, `version`, `spec` đã được xác thực, `status` (`Pending`/`Applying`/`Ready`/`Failed`/`Removed`), `last_error`. Các bản ghi không bao giờ bị xóa. |
| `core.capabilities` | `cap_id`, `display_name`, `category_hpdi` (`H`, `P`, `D` hoặc `I`), `base_route`, `enabled`. |
| `core.app_capabilities` | `(app_id, cap_id)`; không thể vô hiệu hóa một chức năng khi vẫn còn ứng dụng đã cài đặt đang sử dụng chức năng đó. |
| `core.app_deployments` | Một hàng cho mỗi lần thử cài đặt hoặc nâng cấp: bắt đầu ở trạng thái `Applying`, kết thúc ở `Ready` hoặc `Failed`, kèm `last_error` |
| `core.app_workflows` | Các flow Operator triển khai cho từng workflow của ứng dụng (`namespace`, `flow_id`, `definition`, `revision`); cap-process định tuyến sự kiện qua bảng này |
| `core.schema_migrations` | Sổ migration của `platform/postgres/migrations/core/` (scope `core`) đã áp dụng cho cơ sở dữ liệu, kèm checksum để phát hiện migration bị sửa |
| `core.files` | `id`, `app_id`, `bucket`, `object_key`, `file_name`, `scan_status`, `sha256_hash`, `uploaded_by`, `mime_type`, `size_bytes`, `read_policy` (`APP_ATTACHMENT` hoặc `OWNER_ONLY`) và thông tin lập lịch quét; các cột định danh, nội dung và `read_policy` là bất biến |
| `core.audit_logs` | Nhật ký chỉ cho phép ghi nối tiếp (append-only), được liên kết bằng chuỗi hash riêng cho từng ứng dụng (`chain` = `app_id` hoặc `core`): `actor_id`, `acting_role`, `action`, `entity_type`, `entity_id`, `entity_version`, `payload`. |
| `core.outbox_events` | Các sự kiện được lưu trữ bền vững, bao gồm `app_id`, thông tin định danh và phiên bản thực thể, nội dung sự kiện (`payload`) và trạng thái gửi. |

Các bảng registry, audit và outbox được ghi bởi Operator hoặc dịch vụ được phân công; các vai trò người dùng chỉ được đọc những dữ liệu mà ứng dụng của họ cấp quyền thông qua `sharedAccess`.

Theo [ADR 0002](../../adr/0002-semantic-schema-governance-and-cross-app-data-sync.md), các thuộc tính thuộc miền nghiệp vụ như `skill_level` và `work_shift` phải được đặt trong các bảng của ứng dụng; việc dùng chung thông tin người dùng không đồng nghĩa với việc được phép truy cập xuyên ứng dụng.

## Lưu trữ của capability {#capability-storage}

[ADR 0003](../../adr/0003-modular-capability-schema-separation-for-iot-data.md) tách kernel khỏi các câu lệnh SQL của từng chức năng trong `platform/postgres/capabilities/`. Các câu lệnh này được tải dựa trên danh sách chức năng trong `ENABLED_CAPABILITIES`. Mỗi chức năng sở hữu schema riêng và tự đăng ký trong `core.capabilities`.

| Chức năng | Các bảng |
| --- | --- |
| `cap-hr` | `cap_hr.org_units` (phòng ban, có thể có phòng ban cha), `cap_hr.staff` (mỗi người dùng thuộc một phòng ban, có `position`). Người dùng có vai trò capability `role_hr_admin` quản lý các bảng này qua dịch vụ cap-hr; thay đổi chỉ được thực hiện bằng các hàm đã kiểm toán (`cap_hr.create_org_unit`, `update_org_unit`, `assign_staff`, `remove_staff`) và mỗi thay đổi được ghi trong chuỗi kiểm toán `core` |
| `cap-work` | `cap_work.work_items`: `app_id`, `title`, `description`, `priority`, `board_column`, `assignee_id`, bản ghi nguồn (`source_type`, `source_id`), `created_by`. |
| `cap-process` | `cap_process.command_receipts` (tính idempotency của command), `cap_process.processed_workflow_steps` (khử trùng lặp effect) |
| `cap-data` | `cap_data.devices`, `cap_data.ot_events`, `cap_data.export_batches`, `cap_data.data_lineage`. Handler của dịch vụ cap-data vẫn nhắm đến các bảng core đã ngừng sử dụng; dự kiến dịch vụ được đưa vào hoạt động ở v1.1.0 (#111) |
| `cap-ai` | `cap_ai.*`: tài liệu, phiên bản, grants và chunks; ingestion jobs; providers, models, slots và operations của model; thiết lập xử lý toàn cục; các cuộc hội thoại và tin nhắn của Assistant. Các migration Alembic trong `capabilities/ai/migrations/` tạo những bảng này ([tài liệu tham chiếu RAG](../rag/index.md)) |

Các ứng dụng không khai báo một chức năng sẽ không được cấp quyền hoặc thiết lập mối quan hệ trên các bảng thuộc chức năng đó. Việc thu hồi quyền truy cập hoặc vô hiệu hóa một chức năng không đồng nghĩa với việc được phép xóa dữ liệu đã lưu trữ của chức năng đó.
