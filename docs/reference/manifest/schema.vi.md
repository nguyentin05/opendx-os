---
title: Lược đồ Manifest
description: Các trường trong manifest DXApplication và phần khai báo bảng.
diataxis: reference
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Lược đồ Manifest

Bộ xác thực của Operator (`operator/internal/manifest`) là phần triển khai
tham chiếu cho cách tuần tự hóa này. `contracts/manifest-v1.schema.json` chỉ
kiểm tra cấu trúc; bộ xác thực thực thi các quy tắc bên dưới có tham chiếu đến
các trường khác. `apps/*/manifest.yaml` là các mẫu đã được xác thực, còn
`contracts/fixtures/app-ready.json` là hàng `core.apps` tương ứng. Mỗi bản cài
đặt phục vụ một tổ chức, vì vậy manifest không khai báo workspace.

Kiểm tra một gói bằng `dxos-operator validate <manifest>` và xem DDL cùng các
thao tác Hasura được tạo ra bằng `dxos-operator plan <manifest>`
([tài liệu tham chiếu `dxos-operator`](../cli/dxos-operator.md)).

## Cấp cao nhất {#top-level}

| Trường | Ý nghĩa và dữ liệu bắt buộc |
| --- | --- |
| `apiVersion`, `kind` | `dxos.io/v1alpha1` và `DXApplication` |
| `metadata` | `name` (chính là `app_id`, theo mẫu `^[a-z][a-z0-9_]*$`), `displayName` và `version` của gói ứng dụng. Cả ba trường đều bắt buộc |
| `spec.capabilities` | Danh sách không rỗng, không trùng lặp các capability Tier 2: `cap-process`, `cap-hr`, `cap-work`, `cap-data`, `cap-ai`. Bắt buộc có `cap-process` vì nó chạy command của ứng dụng. `cap-hr` bổ sung phòng ban (`org_unit_id`, phạm vi `department`); hiệu ứng work item cần `cap-work`, còn tri thức cần `cap-ai`. Mỗi capability phải được bật (`ENABLED_CAPABILITIES`) khi cài ứng dụng |
| `spec.roles` | Ít nhất một vai trò do ứng dụng sở hữu: `name` (bắt đầu bằng `role_`, theo sau là chữ thường, chữ số hoặc `_`) và `description` tùy chọn để Workspace UI hiển thị thay cho tên. Mọi vai trò được dùng ở bất kỳ đâu trong manifest đều phải khai báo tại đây. Mỗi vai trò thuộc đúng một ứng dụng; `role_operator`, `role_auditor` và `role_workflow` là các vai trò dành riêng |
| `spec.sharedAccess` | Tùy chọn. Quyền đọc các bảng dùng chung (xem [bên dưới](#shared-access)). Không có quyền ghi |
| `spec.tables` | Các bảng miền (xem [bên dưới](#tables)). Bắt buộc có ít nhất một bảng, trừ ứng dụng chỉ có tri thức khai báo `spec.knowledge` và không có workflow |
| `spec.workflows` | Tùy chọn. Các flow Operator triển khai lên workflow engine (xem [bên dưới](#workflows)) |
| `spec.knowledge` | Chính sách `version: 1` tùy chọn, yêu cầu `cap-ai`. `application: {allowedRoles, manageRoles}` bật thư viện ứng dụng và cũng yêu cầu `cap-process`. `personalLibrary: {enabled, allowedRoles}` cấu hình Personal Library. Xem [hợp đồng tri thức](../rag/knowledge-contract.md) |

## Quyền truy cập dùng chung {#shared-access}

Mỗi mục trong `spec.sharedAccess` chỉ định một `table`, các `roles` được phép
đọc bảng đó và các `columns` mà họ được phép đọc. Bảng phải thuộc một danh mục
đóng; bảng thuộc về capability thì capability đó phải có trong
`spec.capabilities`.

| Bảng | Các cột được phép đọc | Yêu cầu |
| --- | --- | --- |
| `core.users` | `id`, `email`, `display_name`, `status` | |
| `core.files` | `id`, `file_name`, `mime_type`, `size_bytes`, `scan_status`, `sha256_hash`, `uploaded_by`, `scanned_at`, `created_at` | |
| `cap_hr.org_units` | `id`, `parent_id`, `code`, `name` | `cap-hr` |
| `cap_hr.staff` | `user_id`, `org_unit_id`, `position`, `joined_at` | `cap-hr` |
| `cap_work.work_items` | `id`, `title`, `description`, `priority`, `board_column`, `assignee_id`, `source_type`, `source_id`, `created_by`, `created_at`, `updated_at` | `cap-work` |
| `cap_data.devices` | `id`, `device_code`, `name`, `location`, `status`, `last_reading` | `cap-data` |

Các hàng của `core.files` và `cap_work.work_items` bị giới hạn theo `app_id`
của ứng dụng. Một vai trò chỉ thấy các tệp do người dùng của vai trò đó tải lên
hoặc tệp đính kèm vào bản ghi mà họ có thể đọc; vai trò chỉ thấy work item có
bản ghi nguồn (một hàng thuộc bảng cấp cao nhất) mà họ có thể đọc. Các work
item không có nguồn vẫn hiển thị trong phạm vi toàn ứng dụng.

## Các bảng {#tables}

Mỗi mục trong `spec.tables`:

| Trường | Ý nghĩa và dữ liệu bắt buộc |
| --- | --- |
| `name` | Có dạng `domain.<name>`, duy nhất trong ứng dụng. Mỗi bảng thuộc một ứng dụng |
| `columns` | Phải có ít nhất một cột nghiệp vụ: `name`, `type` (`uuid`, `text`, `date`, `numeric(14,2)` hoặc `numeric(4,2)`), `nullable` và `check` tùy chọn thuộc danh sách cho phép: `length(trim(<column>)) > 0` với `text`; `<column> > 0` hoặc `<column> > 0 AND <column> <= 24` với `numeric`. Cột numeric không chấp nhận NaN. Operator quản lý các cột hệ thống `id`, `created_by`, `version`, `created_at`, `updated_at`, cùng `org_unit_id` trên bảng cấp cao nhất của ứng dụng cap-hr, `status` trên bảng process và cột parent trên bảng con. `status` và `org_unit_id` là tên dành riêng trong mọi bảng |
| `foreignKeys` | Tùy chọn. `column` (cột `uuid` nghiệp vụ, chỉ được tham chiếu một lần) → `references`: `core.users`, `core.files`, `cap_hr.org_units`, `cap_work.work_items`, `cap_data.devices` (cùng capability sở hữu bảng đó), hoặc bảng khác trong cùng ứng dụng. Không thể tham chiếu bảng của ứng dụng khác. Khóa ngoại đến `core.files` phải khai báo trong `attachments` |
| `access` | Danh sách cho phép vai trò và cột cho `select` và `insert` (cả hai đều bắt buộc), cùng `update` tùy chọn; chỉ bảng con mới được có `delete`. Xem [quy tắc truy cập](#access-rules) |
| `belongsTo` | Tùy chọn; biến bảng thành bảng con (xem [bảng con](#child-tables)) |
| `stateMachine` | Tùy chọn; biến bảng thành bảng process (xem [máy trạng thái](#state-machine)) |
| `attachments` | Tùy chọn, chỉ dành cho bảng process. Mỗi `column` là khóa ngoại đến `core.files`; `requireCleanOnCommands` liệt kê các command của bảng yêu cầu trạng thái quét tệp là `CLEAN` |
| `ui` | Gợi ý hiển thị; không tạo quyền (xem [UI](#ui)) |

### Quy tắc truy cập {#access-rules}

Mỗi quy tắc chỉ định một `role`, các `columns` mà vai trò đó đọc hoặc ghi và
`recordFilter` tùy chọn.

- Quy tắc `select` và `update` khai báo `scope`:
    - `own`: `created_by` là người gọi;
    - `department`: `org_unit_id` của bản ghi là phòng ban của người gọi trong
      `cap_hr.staff`; yêu cầu `cap-hr`;
    - `organization`: mọi bản ghi.
- `recordFilter` tùy chọn thu hẹp phạm vi.
- Quy tắc `insert` không có scope: trigger cơ sở dữ liệu ghi nhận người tạo và
  phòng ban.
- Quy tắc `insert` có thể khai báo `presets`, đặt một cột `uuid` nghiệp vụ thành
  `X-Hasura-User-Id`. Cột preset không được đồng thời có trong `columns` của
  quy tắc đó.
- Mỗi vai trò có tối đa một quy tắc cho mỗi thao tác; cột hệ thống không bao
  giờ được phép ghi.
- `columns: "*"` đại diện cho mọi cột thao tác có thể dùng: với `select` là
  mọi cột của bảng, bao gồm cột hệ thống; với `insert` và `update` là mọi cột
  nghiệp vụ, trừ các preset của quy tắc `insert`. Trên bảng con, cột parent vẫn
  đọc được và chỉ được thêm vào `insert`. Operator mở rộng `"*"` thành danh
  sách cụ thể trước khi tạo quyền Hasura và lưu spec vào `core.apps`, nên dịch
  vụ và UI đọc các danh sách thông thường. Tài nguyên `DXApplication` giữ giá
  trị này dưới dạng `["*"]`. Cột được thêm ở phiên bản sau sẽ có thể đọc hoặc
  ghi bằng quy tắc `"*"` sau khi cài phiên bản đó; plan thể hiện các quyền được
  mở rộng. Không thể kết hợp `"*"` với tên cột, và `columns` bị bỏ qua hoặc để
  trống vẫn bị từ chối.

Bộ lọc (`recordFilter` trên quy tắc hoặc command) dùng `_and`, `_or` và các cột
đã khai báo, so sánh bằng `_eq` hoặc `_neq`, lồng tối đa 32 cấp. Giá trị phải là
literal có kiểu của cột, `null` (`_eq: null` nghĩa là IS NULL và `_neq: null`
nghĩa là IS NOT NULL), hoặc, với cột `uuid`, giá trị phiên
`X-Hasura-User-Id`; không chấp nhận giá trị phiên nào khác.

### Bảng con {#child-tables}

`belongsTo` đặt tên một `table` thuộc cùng ứng dụng và bản thân không phải
bảng con, cùng một `column` là cột parent do Operator thêm vào.

- Bảng con không có `stateMachine` hoặc `attachments`; các hàng của nó đi theo
  bản ghi parent.
- Quy tắc `select`, `insert` và `update` của bảng con chỉ chỉ định vai trò và
  cột: không có `scope`, `recordFilter` hoặc `presets`. Có thể thêm quy tắc
  `delete` chỉ định vai trò.
- Vai trò trong quy tắc `select` phải có quy tắc `select` trên bảng parent.
  Vai trò trong quy tắc `insert`, `update` hoặc `delete` phải có quy tắc
  `update` trên bảng parent.
- Cột parent có thể được insert nhưng không bao giờ được update.

### Máy trạng thái {#state-machine}

`stateMachine` khai báo `initial`, `editableStates`, `terminalStates` và
`commands`. Mọi trạng thái trong `editableStates` và `terminalStates` phải đạt
được qua máy trạng thái; một trạng thái không thể vừa editable vừa terminal.
CHECK của bảng trên `status` liệt kê chính xác các trạng thái.

Mỗi command khai báo:

- `name`, duy nhất trong ứng dụng;
- `from` và `to`; trạng thái terminal không có command đi ra;
- `allowedRoles`;
- `recordFilter` tùy chọn. Ví dụ, `created_by _neq X-Hasura-User-Id` ngăn tự
  phê duyệt;
- `payload` tùy chọn: các cột nghiệp vụ người gọi đặt bằng command (`column`,
  `required`). Các cột này không được là cột hệ thống, attachment hoặc khóa
  ngoại ([ADR 0006](../../adr/0006-where-application-business-logic-lives.md)).

### UI {#ui}

| Trường | Ý nghĩa |
| --- | --- |
| `listColumns` | Bắt buộc. Các cột đã khai báo hiển thị trong danh sách |
| `formFields` | Bắt buộc. Các trường nhập liệu: `name` (cột nghiệp vụ), `label`, `type` (`text`, `number`, `date`, `uuid` hoặc `file`; `file` chỉ dành cho cột attachment) và `required` |
| `actions` | Các command của bảng; bảng process liệt kê command, các bảng khác không liệt kê |
| `title` | Tên tùy chọn của bảng trên portal |
| `inboxActions` | Tập con tùy chọn của `actions`, đưa bản ghi vào inbox của người dùng; nếu không khai báo thì mọi action đều được tính |
| `stateLabels`, `actionLabels` | Các map tùy chọn đặt tên hiển thị cho trạng thái và action được liệt kê |

## Workflows {#workflows}

Mỗi mục trong `spec.workflows`:

- `id`: định danh duy nhất trong ứng dụng.
- `file`: `workflows/<name>.yaml`, Kestra flow trong gói mà Operator triển khai
  ([triển khai workflow](../api/events.md#workflow-deployment)).
- `subscribedEvents`: chính xác là `[command.committed]`.
- `effects`: cần ít nhất một effect, mỗi effect có:
    - `stepName`, duy nhất giữa các flow của ứng dụng;
    - `kind`;
    - `whenCommands`, là các command của ứng dụng.

Cả hai loại effect đều yêu cầu `cap-work`:

- `create_work_item` yêu cầu `fields`: `title`, `description`, `priority`
  (`LOW`, `MEDIUM`, `HIGH` hoặc `CRITICAL`) và `assigneeId` tùy chọn (UUID).
  Effect này mở work item có source là bản ghi của command.
- `complete_work_item` không khai báo `fields` và đánh dấu các work item đang
  mở của bản ghi thành `DONE`. Cả hai loại tuân theo thứ tự sự kiện trên cùng
  một bản ghi; xem [quy tắc runtime](../runtime-rules.md#identity-roles-and-commands).

Phân phối sự kiện yêu cầu chính xác một subscriber. Bộ xác thực chấp nhận nhiều
flow, nhưng cap-process không phân phối sự kiện của ứng dụng nếu có hơn một
flow đăng ký `command.committed`.
