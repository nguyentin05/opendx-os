---
title: Ứng dụng đầu tiên của bạn
description: Xây dựng gói Tier 3 với một bảng, một vai trò, một lệnh và một màn hình.
diataxis: tutorial
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Ứng dụng đầu tiên của bạn

Mục tiêu: thêm một ứng dụng khai báo và mở ứng dụng trong Workspace UI.

Trong hướng dẫn này, bạn viết manifest, xác thực, cài đặt và cấp vai trò,
rồi chạy lệnh của ứng dụng. Bạn không viết mã backend và không thay đổi Tier 1
hay Tier 2.

## Trước khi bắt đầu {#before-you-begin}

- Compose stack đang chạy ([Cài đặt](../get-started/installation.md))
  và tổ chức demo đã được nạp bằng `scripts/seed-demo.py seed`
  ([Khởi đầu nhanh](../get-started/quickstart.md)). Bạn sử dụng hai tài khoản
  demo: `quan.tri`, operator nền tảng người cấp vai trò, và `an.nguyen`, người
  sử dụng ứng dụng.
- Một bản checkout của repository. Chạy mọi lệnh trên trang này từ thư mục gốc.
- Go 1.27.4 trở lên, phiên bản trong `operator/go.mod`. Với Go cũ hơn, giữ
  mặc định `GOTOOLCHAIN=auto` để `go` tải đúng phiên bản.
- Nếu mô hình gói còn mới với bạn, hãy đọc
  [Ứng dụng](../concepts/building-blocks/applications.md).

Bạn xây dựng `visitor_log`, một nhật ký khách với một bảng, một vai trò và một
lệnh. [Mô hình manifest](../reference/manifest/schema.md) là hợp đồng.
`apps/procurement` là mẫu đầy đủ nhất (bảng quy trình, bảng thuần, bảng con,
tệp đính kèm, workflow và knowledge). `apps/process-fixture` là mẫu nhỏ nhất
có workflow.

## 1. Bố trí gói {#1-lay-out-the-package}

Viết gói bên ngoài `apps/`. Dịch vụ Compose `operator` cài đặt mọi gói trong
`apps/` trong vòng 30 giây, ngay cả khi gói chưa hoàn chỉnh, nên bạn chỉ sao
chép gói vào đó khi gói đã hoàn thiện và được rà soát.

```bash
mkdir -p ~/opendx-apps/visitor-log
```

Một gói có bố cục sau:

```text
<app>/
├── manifest.yaml          # required
├── workflows/<flow>.yaml  # optional Kestra flows named in spec.workflows
└── knowledge/*.md|*.pdf   # optional sources named in spec.knowledge (needs cap-ai)
```

Chỉ `manifest.yaml` là bắt buộc. Ứng dụng này không có workflow.

## 2. Khai báo manifest {#2-declare-the-manifest}

Tạo `~/opendx-apps/visitor-log/manifest.yaml`:

```yaml
apiVersion: dxos.io/v1alpha1
kind: DXApplication
metadata:
  name: visitor_log
  displayName: Sổ khách
  version: 0.1.0
spec:
  capabilities:
  - cap-process
  roles:
  - name: role_visitor_log_receptionist
    description: Ghi nhận khách đến
  sharedAccess:
  - table: core.users
    roles: [role_visitor_log_receptionist]
    columns: [id, display_name]
  tables:
  - name: domain.visitor_entries
    columns:
    - name: visitor_name
      type: text
      nullable: false
      check: length(trim(visitor_name)) > 0
    access:
      select:
      - role: role_visitor_log_receptionist
        scope: organization
        columns: [id, created_by, visitor_name, status, version, updated_at]
      insert:                       # insert rules take no scope
      - role: role_visitor_log_receptionist
        columns: [visitor_name]
    stateMachine:
      initial: OPEN
      editableStates: [OPEN]        # required, even with no update rule
      terminalStates: [CLOSED]
      commands:
      - name: close
        from: [OPEN]
        to: CLOSED
        allowedRoles: [role_visitor_log_receptionist]
    ui:
      title: Khách đến
      listColumns: [visitor_name, status, version, updated_at]
      formFields:
      - name: visitor_name
        label: Tên khách
        type: text
        required: true
      actions: [close]
      stateLabels: {OPEN: Đang ở, CLOSED: Đã về}
      actionLabels: {close: Ghi nhận ra về}
```

Từng phần khai báo điều gì:

1. `metadata`: `name` trở thành `app_id` (chữ thường, chữ số và `_`),
   cùng với `displayName` và `version`.
2. `spec.capabilities`: luôn là `cap-process`. Thêm `cap-hr` cho phòng ban và
   phạm vi `department`, `cap-work` cho work items, và `cap-ai` cho knowledge.
3. `spec.roles` (bắt buộc): mọi vai trò mà ứng dụng sử dụng, được đặt tên theo
   quy ước `role_<app>_<role>`, với một `description` bằng tiếng Việt mà
   Workspace UI hiển thị.
4. `spec.sharedAccess`: các bảng và cột dùng chung mà một vai trò đọc, ở đây là
   `table: core.users` với `columns: [id, display_name]`.
5. `spec.tables` (bắt buộc), với từng bảng:
    - các cột nghiệp vụ và khóa ngoại của bảng. Nền tảng thêm `id`,
      `created_by`, `status`, `version` và các timestamp.
    - quy tắc `access` theo từng vai trò. Quy tắc `select`, `update` và `delete`
      nhận một `scope` (`own`, `department` hoặc `organization`) và một
      `recordFilter` tùy chọn. Quy tắc `insert` không nhận scope; cơ sở dữ liệu
      ghi nhận người tạo.
    - một `stateMachine` liệt kê các trạng thái và lệnh của bảng quy trình.
      `editableStates` là bắt buộc.
    - `ui`: các cột danh sách, trường biểu mẫu và nhãn tiếng Việt của trạng thái
      và hành động.

    Bảng quy trình cũng có thể khai báo `attachments` cho các tệp phải được
    quét sạch. Các dòng thuộc về một bản ghi khác, chẳng hạn các dòng của một
    yêu cầu, được lưu trong bảng con với `belongsTo`.

6. `spec.workflows`, nếu lệnh mở hoặc đóng work items. Xem
   [chạy workflow](../tasks/develop/run-workflows.md) và
   [Xây dựng workflow phê duyệt](approval-workflow.md).

Giữ ngưỡng và cách xử lý nghiệp vụ trong các khai báo và workflow. Việc thêm
ứng dụng không được tạo một nhánh theo tên ứng dụng trong shared capabilities,
UI hoặc bootstrap DDL. `make check-architecture` từ chối mọi nhánh như vậy.

## 3. Xác thực và xem lại kế hoạch {#3-validate-and-review-the-plan}

Chạy các lệnh read-only của Operator:

```bash
go -C operator run ./cmd/dxos-operator validate ~/opendx-apps/visitor-log/manifest.yaml
go -C operator run ./cmd/dxos-operator plan ~/opendx-apps/visitor-log/manifest.yaml
go -C operator run ./cmd/dxos-operator plan -format hasura ~/opendx-apps/visitor-log/manifest.yaml
```

Kết quả mong đợi:

- `validate` in ra `Valid manifest: visitor_log (v0.1.0)`.
- `plan` in ra DDL: một bảng `domain.visitor_entries` có cột `status` với
  `DEFAULT 'OPEN'` và một `CHECK` liệt kê `OPEN` và `CLOSED`, cùng owner, version
  và audit triggers.
- `plan -format hasura` in ra quyền của
  `role_visitor_log_receptionist`.

`validate` và `plan` không thay đổi gì. Nếu `validate` từ chối manifest, lỗi
sẽ nêu tên giá trị vi phạm, chẳng hạn vai trò, bảng, capability hoặc workflow
effect. Sửa rồi chạy `validate` lại.
`validate` chỉ kiểm tra manifest; nó không đọc các tệp trong `workflows/`.
`apply` và vòng reconcile tải và kiểm tra từng tệp workflow, và từ chối gói
trước khi có thay đổi nào nếu flow không hợp lệ.

## 4. Cài đặt {#4-install}

Cài đặt gói bằng phương pháp phù hợp với stack của bạn:

- **Compose:** sao chép gói vào `apps/` (hoặc `OPERATOR_APPS_DIR`):

    ```bash
    cp -r ~/opendx-apps/visitor-log apps/
    docker compose logs -f operator
    ```

    Dịch vụ `operator` cài đặt gói trong lượt truyền tiếp tiếp theo, muộn nhất
    sau `OPERATOR_RECONCILE_INTERVAL` (mặc định `30s`) và ghi dòng
    `reconciled` với `installed=[visitor_log]`. Chỉnh sửa gói trong `apps/`
    nâng cấp ứng dụng, còn xóa gói thì gỡ cài đặt ứng dụng.

- **Không dùng Compose:**
  `go -C operator run ./cmd/dxos-operator apply ~/opendx-apps/visitor-log/manifest.yaml`
  với [Môi trường Operator](../reference/cli/dxos-operator.md#environment).
- **Kubernetes:**
  `go -C operator run ./cmd/dxos-operator export-crd ~/opendx-apps/visitor-log | kubectl apply -f -`
  ([cài đặt](../tasks/operate/install-compose.md#kubernetes-operator-development-cluster)).

Kiểm tra registry:

```bash
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
  "SELECT app_id, version, status, last_error FROM core.apps WHERE app_id = '\''visitor_log'\''"'
```

Kết quả mong đợi: `visitor_log | 0.1.0 | Ready` với `last_error` rỗng. Nếu
Operator từ chối gói, Operator ghi lý do vào `last_error`. Bản nâng cấp không
thể áp dụng sẽ để phiên bản trước tiếp tục phục vụ
([vòng đời](../reference/manifest/lifecycle.md)).

## 5. Cấp vai trò và sử dụng ứng dụng {#5-grant-the-role-and-use-the-app}

1. Mở Workspace UI tại <http://localhost:5173> và đăng nhập bằng `quan.tri`.
2. Mở **Người dùng & quyền** (Users and permissions), tìm `an.nguyen`, rồi
   chọn **Mở** (open) trên dòng đó.
3. Trong **Vai trò để cấp** (role to grant), chọn
   `role_visitor_log_receptionist`, rồi chọn **Cấp vai trò** (grant role).
   Kết quả mong đợi: vai trò xuất hiện dưới **Ứng dụng visitor_log**.
   [Người dùng và vai trò](../tasks/administer/users-and-roles.md) trình bày các
   tùy chọn khác.
4. Đăng xuất và đăng nhập bằng `an.nguyen`. Trong **Ứng dụng** (Applications),
   mở **Sổ khách**; nếu ứng dụng chưa xuất hiện, chọn **Làm mới quyền**
   (refresh permissions). Ứng dụng xuất hiện mà không cần rebuild.
5. Mở **Khách đến**, chọn **Tạo mới** (create), điền **Tên khách**, rồi chọn
   **Lưu hồ sơ** (save record). Kết quả mong đợi: bản ghi là **Đang ở** ở
   version `1`.
6. Chọn **Mở** trên bản ghi, rồi **Ghi nhận ra về**, sau đó chọn
   **Xác nhận Ghi nhận ra về** trong hộp thoại. Kết quả mong đợi: bản ghi là
   **Đã về** ở version `2` và không còn lệnh nào nữa.

### Đối với người rà soát {#for-reviewers}

Trước khi phụ thuộc vào một ứng dụng mới, hãy xác minh thêm phạm vi của từng
vai trò, từng lệnh cùng các trường hợp từ chối, phiên bản lỗi thời (`409`),
kiểm tra tệp đính kèm, hiệu ứng workflow an toàn khi thử lại và khả năng không
thể tắt một capability mà ứng dụng cần khi ứng dụng đang được cài đặt (cơ sở dữ
liệu sẽ từ chối). Việc reconcile ứng dụng không được thay đổi các grant của
ứng dụng khác. Ghi lại bằng chứng với
[xác minh](../contribute/verification.md).

## Bước tiếp theo {#next-steps}

[Xây dựng workflow phê duyệt](approval-workflow.md) để thêm quy trình phê duyệt
nhiều bước với vai trò, lệnh và luồng Kestra vào một ứng dụng.
