---
title: Kiểm toán
description: Nền tảng ghi lại những gì về từng thay đổi, hành động quản trị và thao tác mô hình, và ai có thể đọc từng bản ghi.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Kiểm toán

Nền tảng ghi lại ai đã làm gì, với vai trò nào, lên bản ghi và phiên bản nào.
Mỗi thay đổi dữ liệu ứng dụng, mỗi thay đổi vai trò hoặc phòng ban, và mỗi thay
đổi trạng thái tài khoản đều ghi một dòng vào `core.audit_logs` trong cùng
transaction với thay đổi. Một thay đổi bị từ chối không ghi dòng nào. Các dòng
chỉ được append và được nối hash theo từng ứng dụng. Xung quanh nhật ký đó, vài
record chuyên dụng bổ sung chi tiết: command receipt, delivered event, workflow
step, model administration và Operator deployment.

## Một lệnh ghi những gì {#what-one-command-writes}

```mermaid
flowchart LR
    CMD["approve, expected_version 2,<br/>Idempotency-Key"] --> TX
    subgraph TX["one transaction"]
        S["status BUDGET_REVIEW<br/>version 3"]
        AU["core.audit_logs<br/>actor, acting role, approve, version 3"]
        EV["core.outbox_events<br/>command.committed"]
        RC["cap_process.command_receipts<br/>response for the key"]
    end
```

Cơ sở dữ liệu ghi audit row từ trigger trên bảng ứng dụng, do đó không Hasura
cũng không cap-process có thể bỏ qua nó hoặc chọn actor của nó. Actor và acting
role đến từ session mà runtime service thiết lập từ token đã xác minh và vai trò
được chấp nhận. Xem
[lệnh và trạng thái](../building-blocks/commands-and-states.md) để hiểu chính
lệnh và [quyền sở hữu và phiên bản](../data/ownership-and-versions.md) để hiểu
kiểm tra phiên bản.

## Nhật ký kiểm toán {#the-audit-log}

Mỗi dòng của `core.audit_logs` chứa:

| Trường | Ý nghĩa |
| --- | --- |
| `chain`, `seq` | Chain (ứng dụng, hoặc `core` cho thay đổi nền tảng) và vị trí của dòng trong chain |
| `actor_id` | Người hoặc service account thực hiện thay đổi |
| `acting_role` | Vai trò mà họ hoạt động |
| `action` | Tên lệnh, `INSERT`, `UPDATE` hoặc `DELETE` cho GraphQL edit, hoặc hành động quản trị |
| `entity_type`, `entity_id`, `entity_version` | Bảng, record và phiên bản sau thay đổi |
| `payload` | Snapshot của dòng hoặc chi tiết hành động quản trị |
| `prev_hash`, `row_hash` | SHA-256 trên các trường của dòng và hash của dòng trước |

Append vào một chain được tuần tự hóa, do đó mỗi dòng chỉ liên kết tới đúng một
tiền nhiệm. Trigger từ chối update và delete audit row. Chỉ trusted runtime
connection mới có thể ghi audit row của miền nghiệp vụ, và chỉ với authenticated
actor.

## Nội dung được ghi {#what-is-recorded}

| Hoạt động | Nơi ghi | Nội dung ghi |
| --- | --- | --- |
| Tạo, chỉnh sửa, lệnh trên record; dòng con được thêm, thay đổi hoặc xóa | `core.audit_logs`, chain của ứng dụng | Actor, acting role, action, record, phiên bản, snapshot dòng |
| Vai trò được cấp hoặc thu hồi; operator đầu tiên | `core.audit_logs`, chain `core` | `GRANT_ROLE`, `REVOKE_ROLE`, `BOOTSTRAP_OPERATOR`, cùng operator, vai trò của họ và vai trò thay đổi |
| Tài khoản bị vô hiệu hóa hoặc kích hoạt trong Keycloak | `core.audit_logs`, chain `core` | `DISABLE_ACCOUNT`, `ENABLE_ACCOUNT`, acting role `identity_provider` |
| Phòng ban được tạo hoặc thay đổi; người được gán hoặc xóa khỏi phòng ban | `core.audit_logs`, chain `core` | HR administrator, acting role của họ và action: `CREATE_ORG_UNIT`, `UPDATE_ORG_UNIT`, `ASSIGN_STAFF` hoặc `REMOVE_STAFF` |
| Lệnh được trả lời | `cap_process.command_receipts` | Actor, application, record, command, idempotency key, request fingerprint, response |
| Lệnh được commit | `core.outbox_events` | Event id, record và phiên bản, command, actor, acting role, trạng thái từ và đến, trạng thái delivery |
| Workflow step được chạy | `cap_process.processed_workflow_steps` | Event, step, outcome, result, time |
| Provider, model, slot hoặc setting của model thay đổi | `cap_ai.model_audit` | Operator, action (`ADD_PROVIDER`, `UPDATE_PROVIDER`, `ADD_MODEL`, `BIND_SLOT`, `REMOVE_ENTRY`, `SET_PROCESSING_SETTINGS`, `SET_ASSISTANT_SETTINGS`), target, details |
| Model được gọi | `cap_ai.model_operations` | Purpose, model revision, outcome, token counts, time; không có prompt hoặc answer text |
| Ứng dụng được cài đặt hoặc nâng cấp | `core.app_deployments`, `core.apps` | Ứng dụng, phiên bản, trạng thái, lỗi, thời gian bắt đầu và kết thúc; stored definition |
| File được upload và quét | `core.files` | Uploader, application, hash, size, type, trạng thái và thời gian quét; xem [file](../building-blocks/files.md) |

## Ai có thể đọc nó {#who-can-read-it}

- **Người dùng ứng dụng** đọc lịch sử của một record qua cap-process, với cùng
  kiểm tra read như lệnh. Họ nhận một projection cố định: time, action, actor,
  acting role, phiên bản và, với process table, status. Actor chỉ được hiển thị
  khi vai trò có thể đọc `created_by`, và status chỉ hiển thị khi vai trò có thể
  đọc `status`. Row snapshot, chain position và hash không bao giờ được trả.
- **Platform operator** xem các mục model administration mới nhất và model
  operation trong model registry.
- **Database administrator** và vai trò cơ sở dữ liệu chỉ đọc `dxos_reader`
  có thể đọc toàn bộ bảng để điều tra và báo cáo.

Không application role nào đọc `core.audit_logs` qua GraphQL.

## Ví dụ: một đề nghị mua sắm {#example-a-procurement-request}

Màn hình lịch sử của một request trong dữ liệu demo (`scripts/seed-demo.py`:
`an.nguyen` tạo request, `cuong.le` phê duyệt, `giang.vo` phê duyệt ngân sách)
hiển thị tên hiển thị của từng actor:

| Phiên bản | Action | Actor | Acting role | Status |
| --- | --- | --- | --- | --- |
| 1 | `INSERT` | Nguyễn Văn An | `role_procurement_requester` | `DRAFT` |
| 2, 3 | `UPDATE` | Nguyễn Văn An | `role_procurement_requester` | `DRAFT` |
| 4 | `submit` | Nguyễn Văn An | `role_procurement_requester` | `SUBMITTED` |
| 5 | `approve` | Lê Minh Cường | `role_procurement_manager` | `BUDGET_REVIEW` |
| 6 | `approve_budget` | Võ Hoàng Giang | `role_procurement_finance` | `APPROVED` |

Phiên bản 2 và 3 là hai item line mà `an.nguyen` đã thêm: mỗi line tăng phiên
bản của request, và chính line có audit row riêng. Dòng `approve` cho thấy
`cuong.le` hoạt động với tư cách manager, và vì lệnh từ chối người tạo, người
phê duyệt khác người yêu cầu. Khi auditor hỏi ai đã cấp cho `cuong.le` vai trò
manager, chain `core` trả lời bằng một dòng `GRANT_ROLE` nêu operator đã cấp.

## Những bảo đảm bạn nhận được {#what-guarantees-you-get}

- Mọi thay đổi dữ liệu ứng dụng đã commit đều có đúng một audit row, được ghi
  trong transaction của nó; thay đổi bị từ chối hoặc thất bại không có audit
  row.
- Actor và acting role đến từ token đã xác minh và vai trò được chấp nhận,
  không bao giờ đến từ request body.
- Audit row không thể được update hoặc delete qua runtime connection, và một
  dòng bị thay đổi hoặc xóa làm vỡ hash chain.
- Thay đổi vai trò, phòng ban và trạng thái tài khoản được ghi kèm người thực
  hiện.

## Giới hạn {#limits}

- Hash chain phát hiện thay đổi so với một chain head đã biết. Neo signed
  checkpoint bên ngoài PostgreSQL là yêu cầu chưa được triển khai.
- Lịch sử record trả tối đa 200 mục mới nhất của top-level record; lịch sử dòng
  con không được phục vụ qua API.
- Lịch sử record là audit view được phục vụ cho người dùng ứng dụng. Bạn đọc
  chain `core` và toàn bộ row snapshot trong cơ sở dữ liệu.
- `cap_ai.model_audit` là bảng riêng mà service cap-ai chỉ có thể append; bảng
  này không thuộc hash chain.
- Deployment record cho biết nội dung đã được cài đặt, thời điểm và kết quả.
  Quy trình thay đổi của bạn, chẳng hạn Git history hoặc CI, ghi người đã chạy
  Operator.

## Liên quan {#related}

- [Mô hình bảo mật](index.md), [Định danh](identity.md) và
  [Ủy quyền](authorization.md)
- [Ghi dữ liệu, phiên bản và kiểm toán](../../reference/data-contracts/writes-and-versions.md)
- [Bảng dùng chung](../../reference/data-contracts/shared-tables.md)
- [Route capability: lịch sử bản ghi](../../reference/api/capability-routes.md#record-history)
- [Vòng đời manifest: cài đặt và registry](../../reference/manifest/lifecycle.md#installation-and-registry)
- [Lệnh và trạng thái](../building-blocks/commands-and-states.md) và
  [File](../building-blocks/files.md)
- [Model và gateway](../intelligence/models-and-gateway.md) và
  [AI model](../../tasks/administer/ai-models.md)
- [Request: đọc lịch sử](../../tasks/use/requests.md#read-the-history)
- [Backup và restore](../../tasks/operate/backup-restore.md)
