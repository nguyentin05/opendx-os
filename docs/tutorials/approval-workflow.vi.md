---
title: Xây dựng workflow phê duyệt
description: Thêm quy trình phê duyệt nhiều bước với vai trò, lệnh và workflow effect vào một ứng dụng.
diataxis: tutorial
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Xây dựng workflow phê duyệt

Mục tiêu: xây dựng ứng dụng cho mượn thiết bị với quy trình phê duyệt gồm hai
người và một workflow theo dõi lượt xem xét.

Người yêu cầu lập phiếu mượn và gửi phiếu, còn người phê duyệt chấp thuận hoặc
từ chối. Khi người yêu cầu gửi phiếu, một workflow mở work item xem xét cho
người phê duyệt và đóng item đó khi có người ra quyết định. Trong hướng dẫn này,
bạn viết state machine, các lệnh, vai trò và luồng Kestra, cài gói trên Compose
stack, rồi chạy quy trình phê duyệt với hai người.

## Trước khi bắt đầu {#before-you-begin}

- Bạn đã hoàn thành [Ứng dụng đầu tiên của bạn](first-application.md), nên đã
  biết bố cục gói và các lệnh `validate` và `plan`.
- Bạn đã biết lệnh và workflow effect là gì. Xem
  [Lệnh và trạng thái](../concepts/building-blocks/commands-and-states.md) và
  [Workflow và sự kiện](../concepts/building-blocks/workflows-and-events.md).
- Compose stack đang chạy ([Cài đặt](../get-started/installation.md)) và tổ
  chức demo đã được nạp bằng `scripts/seed-demo.py seed`
  ([Khởi đầu nhanh](../get-started/quickstart.md)). Bạn sử dụng ba tài khoản
  demo: `an.nguyen` là người yêu cầu, `cuong.le` là người phê duyệt, và
  `quan.tri` là platform operator người cấp vai trò. Mật khẩu của họ là
  `Demo@2026`, trừ khi bạn đặt `DEMO_PASSWORD`.
- Go 1.27.4 trở lên, phiên bản trong `operator/go.mod`, để chạy các lệnh
  `validate` và `plan`. Với Go cũ hơn, giữ mặc định `GOTOOLCHAIN=auto` để
  `go` tải đúng phiên bản.
- `ENABLED_CAPABILITIES` mặc định gồm `cap-process` và `cap-work`, đây là hai
  capability mà ứng dụng cần.

Gói hoàn chỉnh có cùng hình dạng với `apps/process-fixture`, mẫu nhỏ nhất có
workflow, và `apps/procurement`, mẫu cũng đóng các review items.

## 1. Tạo gói {#1-create-the-package}

Làm việc trong một thư mục bên ngoài `apps/`, để Operator không cài gói trước
khi bạn đã rà soát gói. Dịch vụ Compose `operator` cài mọi gói trong `apps/`
trong vòng 30 giây, ngay cả khi gói chưa hoàn chỉnh. Từ thư mục gốc của
repository, tạo thư mục và thư mục workflow:

```bash
mkdir -p ~/opendx-apps/equipment-loan/workflows
```

Bạn thêm hai tệp:

```text
~/opendx-apps/equipment-loan/
├── manifest.yaml
└── workflows/loan_review_flow.yaml
```

## 2. Khai báo ứng dụng, vai trò và bảng dùng chung {#2-declare-the-application-roles-and-shared-tables}

Tạo `~/opendx-apps/equipment-loan/manifest.yaml` với phần đầu tiên sau:

```yaml
apiVersion: dxos.io/v1alpha1
kind: DXApplication
metadata:
  name: equipment_loan          # (1)!
  displayName: Mượn thiết bị
  version: 0.1.0
spec:
  capabilities:
  - cap-process                 # (2)!
  - cap-work
  roles:
  - name: role_equipment_loan_requester
    description: Tạo và gửi yêu cầu mượn thiết bị
  - name: role_equipment_loan_approver
    description: Duyệt yêu cầu mượn thiết bị
  sharedAccess:
  - table: core.users
    roles:
    - role_equipment_loan_requester
    - role_equipment_loan_approver
    columns: [id, display_name]
  - table: cap_work.work_items  # (3)!
    roles:
    - role_equipment_loan_approver
    columns: [id, title, description, priority, board_column, source_type, source_id, created_at]
```

1. `metadata.name` là `app_id`. Namespace của flow được suy ra từ nó:
   `dxos.apps.equipment_loan`.
2. `cap-process` chạy các lệnh. `cap-work` lưu work items mà workflow mở. Cả hai
   loại effect đều yêu cầu nó.
3. **Việc của tôi** chỉ liệt kê work items từ những ứng dụng cho phép vai trò đang
   hành động đọc `cap_work.work_items`.

Manifest không khai báo `cap-hr`, nên không có department scope. Như trong
`apps/process-fixture`, người yêu cầu chỉ xem yêu cầu của chính họ, còn người
phê duyệt xem toàn bộ tổ chức.

## 3. Thêm bảng và state machine {#3-add-the-table-and-its-state-machine}

Nối bảng vào `spec`:

```yaml
  tables:
  - name: domain.equipment_loans
    columns:
    - name: item_name
      type: text
      nullable: false
      check: length(trim(item_name)) > 0
    - name: purpose
      type: text
      nullable: false
      check: length(trim(purpose)) > 0
    - name: return_date
      type: date
      nullable: false
    - name: rejection_reason      # (1)!
      type: text
      nullable: true
    access:
      select:
      - role: role_equipment_loan_requester
        scope: own
        columns: [id, created_by, item_name, purpose, return_date, rejection_reason, status, version, updated_at]
      - role: role_equipment_loan_approver
        scope: organization
        columns: [id, created_by, item_name, purpose, return_date, rejection_reason, status, version, updated_at]
      insert:
      - role: role_equipment_loan_requester
        columns: [item_name, purpose, return_date]
      update:
      - role: role_equipment_loan_requester
        scope: own
        columns: [item_name, purpose, return_date]
    stateMachine:
      initial: DRAFT
      editableStates: [DRAFT]      # (2)!
      terminalStates: [APPROVED, REJECTED, CANCELLED]
      commands:
      - name: submit
        from: [DRAFT]
        to: SUBMITTED
        allowedRoles: [role_equipment_loan_requester]
      - name: approve
        from: [SUBMITTED]
        to: APPROVED
        allowedRoles: [role_equipment_loan_approver]
        recordFilter:              # (3)!
          created_by:
            _neq: X-Hasura-User-Id
      - name: reject
        from: [SUBMITTED]
        to: REJECTED
        allowedRoles: [role_equipment_loan_approver]
        payload:                   # (4)!
        - column: rejection_reason
          required: true
      - name: cancel
        from: [DRAFT, SUBMITTED]
        to: CANCELLED
        allowedRoles: [role_equipment_loan_requester]
    ui:
      title: Yêu cầu mượn thiết bị
      listColumns: [item_name, return_date, status, version, updated_at]
      formFields:
      - name: item_name
        label: Thiết bị
        type: text
        required: true
      - name: purpose
        label: Mục đích
        type: text
        required: true
      - name: return_date
        label: Ngày trả
        type: date
        required: true
      actions: [submit, approve, reject, cancel]
      inboxActions: [submit, approve]  # (5)!
      stateLabels:
        DRAFT: Nháp
        SUBMITTED: Chờ duyệt
        APPROVED: Đã duyệt
        REJECTED: Bị từ chối
        CANCELLED: Đã huỷ
      actionLabels:
        submit: Gửi duyệt
        approve: Duyệt
        reject: Từ chối
        cancel: Huỷ yêu cầu
```

1. Lý do không có trong quy tắc `insert` hoặc `update` nào. Chỉ lệnh `reject`
   ghi giá trị đó thông qua payload.
2. Người yêu cầu chỉ có thể chỉnh sửa yêu cầu khi nó đang ở trạng thái draft.
   Operator bổ sung `status`, `version` và các system columns khác, và không
   cho ghi các cột này.
3. Không ai được tự phê duyệt yêu cầu của mình. Lệnh chỉ được chấp nhận trên
   một bản ghi có `created_by` khác caller, và bị từ chối với `403` trong trường
   hợp ngược lại.
4. Một lượt từ chối phải nêu lý do. Nếu không có lý do, lệnh bị từ chối với
   `400`.
5. Bản ghi xuất hiện trong **Chờ tôi xử lý** khi trạng thái của nó cho phép vai
   trò đang hành động chạy `submit` hoặc `approve`.

Các quy tắc cho từng trường được nêu trong
[mô hình manifest](../reference/manifest/schema.md#state-machine).

## 4. Khai báo workflow và các effect {#4-declare-the-workflow-and-its-effects}

Nối workflow vào `spec`:

```yaml
  workflows:
  - id: loan_review_flow
    file: workflows/loan_review_flow.yaml
    subscribedEvents:
    - command.committed
    effects:
    - stepName: open_review
      kind: create_work_item
      whenCommands: [submit]
      fields:
        title: Duyệt yêu cầu mượn thiết bị
        description: Xem xét yêu cầu đã gửi trong ứng dụng Mượn thiết bị.
        priority: MEDIUM
    - stepName: close_review
      kind: complete_work_item
      whenCommands: [approve, reject, cancel]
```

Manifest, không phải flow, quy định mỗi bước thực hiện điều gì.
`create_work_item` và `complete_work_item` là hai loại effect duy nhất.
`open_review` mở một work item có source là bản ghi đã gửi.
`close_review` đánh dấu các work items đang mở của bản ghi là `DONE`. Một bước
chỉ chạy với các lệnh có trong `whenCommands`, và tối đa một lần cho mỗi event.

## 5. Viết luồng Kestra {#5-write-the-kestra-flow}

Tạo `~/opendx-apps/equipment-loan/workflows/loan_review_flow.yaml`:

```yaml
id: loan_review_flow                      # (1)!
namespace: dxos.apps.equipment_loan
triggers:
  - id: command_webhook
    type: io.kestra.plugin.core.trigger.Webhook
    key: "{{ secret('DXOS_WEBHOOK_KEY') }}"  # (2)!
tasks:
  - id: on_submit
    type: io.kestra.plugin.core.flow.If
    condition: "{{ trigger.body.app_id == 'equipment_loan' and trigger.body.payload.command == 'submit' }}"
    then:
      - id: open_review
        type: io.kestra.plugin.core.http.Request
        uri: "{{ secret('DXOS_PROCESS_URL') }}/api/cap/process/effects/work-item"  # (3)!
        method: POST
        contentType: application/json
        headers:
          Authorization: "Bearer {{ secret('DXOS_WORKFLOW_TOKEN') }}"
          Idempotency-Key: "{{ trigger.body.event_id }}:open_review"
        body: |
          {"event_id":"{{ trigger.body.event_id }}","step_name":"open_review"}
  - id: on_decision
    type: io.kestra.plugin.core.flow.If
    condition: "{{ trigger.body.app_id == 'equipment_loan' and (trigger.body.payload.command == 'approve' or trigger.body.payload.command == 'reject' or trigger.body.payload.command == 'cancel') }}"
    then:
      - id: close_review
        type: io.kestra.plugin.core.http.Request
        uri: "{{ secret('DXOS_PROCESS_URL') }}/api/cap/process/effects/work-item"
        method: POST
        contentType: application/json
        headers:
          Authorization: "Bearer {{ secret('DXOS_WORKFLOW_TOKEN') }}"
          Idempotency-Key: "{{ trigger.body.event_id }}:close_review"
        body: |
          {"event_id":"{{ trigger.body.event_id }}","step_name":"close_review"}
```

1. `id` của flow phải bằng `id` workflow trong manifest, còn `namespace` phải là
   `dxos.apps.<app_id>`.
2. Chỉ có một trigger: webhook được khóa bằng secret `DXOS_WEBHOOK_KEY`.
   cap-process gửi từng committed command event đến webhook đó.
3. Một request chỉ được `POST` đến endpoint effect của cap-process. Body nêu tên
   event và bước. cap-process tra cứu manifest đã cài đặt để biết bước thực hiện
   điều gì.

Giữ flow ở dạng đơn giản này. Operator từ chối flow có bất kỳ trigger khác,
có task type khác `If`, `http.Request` và `Log`, hoặc gửi request đến bất kỳ địa
chỉ nào khác. Operator giữ gói ngoài cho đến khi bạn sửa flow.

Không thêm khối `retry`. Operator triển khai mọi request không có khối này với
một retry policy theo hàm mũ (6 lần thử; khoảng cách ban đầu 5 s, tăng đến tối
đa 1 phút, tối đa 3 phút), nên một lần ngừng hoạt động ngắn của cap-process
không làm thất bại execution.
Các quy tắc đầy đủ nằm trong
[triển khai workflow và sự kiện](../reference/api/events.md#workflow-deployment).

## 6. Xác thực và xem lại kế hoạch {#6-validate-and-review-the-plan}

Từ thư mục gốc của repository:

```bash
go -C operator run ./cmd/dxos-operator validate ~/opendx-apps/equipment-loan/manifest.yaml
go -C operator run ./cmd/dxos-operator plan ~/opendx-apps/equipment-loan/manifest.yaml
go -C operator run ./cmd/dxos-operator plan -format hasura ~/opendx-apps/equipment-loan/manifest.yaml
```

Kết quả mong đợi:

- `validate` in ra `Valid manifest: equipment_loan (v0.1.0)`.
- `plan` in ra DDL. Kiểm tra `domain.equipment_loans` nhận cột `status` với
  `DEFAULT 'DRAFT'`, một `CHECK` liệt kê chính xác năm trạng thái, cùng owner,
  version và audit triggers.
- `plan -format hasura` in ra quyền của hai vai trò. Quy tắc `select` của người
  yêu cầu chỉ giới hạn ở các dòng do họ tạo; quy tắc của người phê duyệt không
  có bộ lọc dòng.

Nếu `validate` từ chối manifest, so sánh trường mà lệnh nêu tên với các đoạn
trong các bước 2 đến 4. `validate` và `plan` chỉ kiểm tra manifest. Operator
kiểm tra tệp flow khi tải gói ở bước tiếp theo và báo cáo một flow bị từ chối
trong nhật ký Operator.

## 7. Cài đặt trên Compose stack {#7-install-on-the-compose-stack}

Dịch vụ `operator` đọc `OPERATOR_APPS_DIR` (mặc định `./apps`). Sao chép gói
hoàn chỉnh vào đó, cùng manifest và flow, rồi theo dõi nhật ký Operator:

```bash
cp -r ~/opendx-apps/equipment-loan apps/
docker compose logs -f operator
```

Operator cài gói trong lượt truyền tiếp tiếp theo, muộn nhất sau
`OPERATOR_RECONCILE_INTERVAL` (mặc định `30s`).

Kết quả mong đợi: một dòng `reconciled` với `installed=[equipment_loan]` và
`workflows=[equipment_loan/loan_review_flow]`. Sau đó kiểm tra registry và
flow đã triển khai:

```bash
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
  "SELECT app_id, version, status, last_error FROM core.apps WHERE app_id = '\''equipment_loan'\''" -c \
  "SELECT workflow_id, namespace, revision FROM core.app_workflows WHERE app_id = '\''equipment_loan'\''"'
```

Kết quả mong đợi: `equipment_loan | 0.1.0 | Ready` với `last_error` rỗng, và
một dòng `loan_review_flow` trong namespace `dxos.apps.equipment_loan`.

Nếu ứng dụng là `Failed`, hoặc nhật ký báo sự cố, hãy sửa gói. Operator thử lại
gói đã thay đổi trong lượt truyền tiếp tiếp theo, còn gói không thay đổi mà bị
từ chối sau 10 phút thì được thử lại.

## 8. Cấp hai vai trò {#8-grant-the-two-roles}

1. Mở Workspace UI tại <http://localhost:5173> và đăng nhập bằng `quan.tri`.
2. Mở **Người dùng & quyền** (Users and permissions), tìm `an.nguyen`, rồi
   chọn **Mở** (open) trên dòng đó.
3. Trong **Vai trò để cấp** (role to grant), chọn
   `role_equipment_loan_requester`, rồi chọn **Cấp vai trò** (grant role).
4. Làm tương tự với `cuong.le` bằng `role_equipment_loan_approver`.

Kết quả mong đợi: mỗi grant xuất hiện dưới tiêu đề
**Ứng dụng equipment_loan** trên tài khoản đó. Bạn có thể thực hiện cùng các
grant này bằng `PUT /api/auth/users/{user_id}/roles/{role}`
([Người dùng và vai trò](../tasks/administer/users-and-roles.md)).

## 9. Chạy quy trình phê duyệt với hai người {#9-run-the-approval-as-two-people}

Mỗi lệnh mở một hộp thoại xác nhận: chọn **Xác nhận** theo sau bởi nhãn của
lệnh, ví dụ **Xác nhận Gửi duyệt** (confirm Submit for approval).

1. Đăng nhập bằng `an.nguyen` (dùng cửa sổ riêng tư để mỗi người giữ phiên riêng).
   Trong **Ứng dụng** (Applications), mở **Mượn thiết bị**. Ứng dụng xuất hiện
   mà không cần rebuild; chọn **Làm mới quyền** (refresh permissions) nếu ứng dụng
   chưa xuất hiện.
2. Mở **Yêu cầu mượn thiết bị**, chọn **Tạo mới** (create), điền
   **Thiết bị**, **Mục đích** và **Ngày trả**, rồi chọn **Lưu hồ sơ**
   (save record). Kết quả mong đợi: yêu cầu là **Nháp** ở version `1`.
3. Mở yêu cầu, chọn **Gửi duyệt**, rồi **Xác nhận Gửi duyệt**.
   Kết quả mong đợi: yêu cầu là **Chờ duyệt** ở version `2`.
4. Đăng nhập bằng `cuong.le` và mở **Mượn thiết bị** trong **Ứng dụng**.
   `cuong.le` chỉ giữ một vai trò trong ứng dụng này, nên anh ta hành động với
   tư cách người phê duyệt mà không cần lựa chọn; điều khiển
   **Vai trò đang dùng** (acting role) chỉ xuất hiện khi bạn giữ hai vai trò
   trở lên trong một ứng dụng. Kết quả mong đợi: yêu cầu được liệt kê trong
   **Chờ tôi xử lý** (waiting for your action), và vài giây sau khi gửi,
   **Việc của tôi** (My Work) hiển thị item **Duyệt yêu cầu mượn thiết bị**,
   liên kết đến yêu cầu.
5. Mở yêu cầu, chọn **Từ chối** (reject), rồi chọn **Xác nhận Từ chối** khi
   **Rejection reason** để trống. Kết quả mong đợi: trang hiển thị
   **Rejection reason là bắt buộc.** (the reason is required) và không gửi gì;
   yêu cầu vẫn ở **Chờ duyệt**. Khi gọi trực tiếp, API trả `400` kèm
   `FIELD_REQUIRED`. Chọn **Huỷ** (cancel) để đóng hộp thoại.
6. Chọn **Duyệt** (approve), rồi **Xác nhận Duyệt**. Kết quả mong đợi: yêu cầu
   là **Đã duyệt** ở version `3`, rời **Chờ tôi xử lý**, và work item rời
   **Việc của tôi** sau khi flow đã đóng item.

Nhãn của trường reason bằng tiếng Anh vì manifest không cung cấp form field cho
`rejection_reason`, nên UI xây dựng nhãn từ tên cột.

## 10. Quan sát work item và các event {#10-observe-the-work-item-and-the-events}

Đọc work items và events của ứng dụng:

```bash
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
  "SELECT title, board_column, source_type, source_id FROM cap_work.work_items WHERE app_id = '\''equipment_loan'\''" -c \
  "SELECT entity_version, delivery_status, attempt_count, last_error FROM core.outbox_events WHERE app_id = '\''equipment_loan'\'' ORDER BY created_at"'
```

Kết quả mong đợi: một work item có `board_column` là `DONE` và `source_id` là
yêu cầu, cùng một event `delivered` cho mỗi committed command (lần gửi ở
version `2`, lần phê duyệt ở version `3`) với `last_error` rỗng. Trong Kestra
UI (<http://localhost:8082>, đăng nhập bằng `KESTRA_USER` và `KESTRA_PASSWORD`
từ `.env`), namespace `dxos.apps.equipment_loan` hiển thị một execution cho mỗi
event: execution gửi chạy `open_review` và execution phê duyệt chạy
`close_review`.

Nếu một bước bị thiếu, hãy theo dõi
[Chạy workflow](../tasks/develop/run-workflows.md#debug). Một event có bước chưa
chạy 5 phút sau khi được giao sẽ được giao lại với cùng event ID, còn bước đã
chạy thì không được lặp lại.

### Tùy chọn: kiểm tra quy tắc tự phê duyệt {#optional-check-the-self-approval-rule}

Cấp cho `an.nguyen` vai trò approver thêm. Với tư cách `an.nguyen`, chọn
**Làm mới quyền**, gửi một yêu cầu mới làm requester, chuyển
**Vai trò đang dùng** sang **Duyệt yêu cầu mượn thiết bị**, rồi chọn **Duyệt**
tiếp theo **Xác nhận Duyệt**. Kết quả mong đợi: lệnh bị từ chối với `403`.
Phép kiểm tra này để work item của yêu cầu mới ở `TODO` và thêm submit event của
nó, nên số lượng ở bước 10 không còn khớp.

## Những gì bạn đã xây dựng {#what-you-built}

| Thành phần | Nơi được định nghĩa | Tham chiếu |
| --- | --- | --- |
| States, commands, quy tắc tự phê duyệt, lý do bắt buộc | `stateMachine` | [Mô hình manifest](../reference/manifest/schema.md#state-machine) |
| Ai xem và chỉnh sửa hàng nào | `access` | [Quy tắc truy cập](../reference/manifest/schema.md#access-rules) |
| Workflow được phép làm gì | `workflows[].effects` | [Workflow](../reference/manifest/schema.md#workflows) |
| Cách triển khai flow và gọi lại | `workflows/*.yaml` | [Triển khai workflow và sự kiện](../reference/api/events.md) |
| Inbox và work items | `ui.inboxActions`, `cap_work.work_items` | [Việc của tôi](../tasks/use/my-work.md) |

Để thay đổi ứng dụng sau này, tăng version như mô tả trong
[Nâng cấp ứng dụng](../tasks/develop/upgrade-an-application.md). Để gỡ ứng dụng,
xóa `apps/equipment-loan`. Ứng dụng được đánh dấu `Removed`, flow của nó bị
xóa, còn bảng, dữ liệu và vai trò của ứng dụng được giữ lại.
