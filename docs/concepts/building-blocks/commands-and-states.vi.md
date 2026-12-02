---
title: Lệnh và trạng thái
description: Cách một lệnh đã khai báo chuyển bản ghi từ trạng thái này sang trạng thái tiếp theo bằng một lần ghi có version và được audit.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Lệnh và trạng thái

Bảng process khai báo một state machine: các trạng thái, các lệnh chuyển bản
ghi giữa chúng và vai trò được phép chạy từng lệnh. Người dùng không bao giờ
ghi trực tiếp `status`. Họ gửi lệnh đến `cap-process`, dịch vụ này kiểm tra
rồi commit trạng thái mới, một dòng audit, một outbox event và một receipt trong
cùng một transaction. Cùng một code phục vụ mọi ứng dụng; chỉ manifest là khác nhau.

## Máy trạng thái {#the-state-machine}

`stateMachine` của một bảng đặt tên trạng thái `initial`, các `editableStates`
trong đó nội dung bản ghi vẫn có thể chỉnh sửa, các `terminalStates` và danh
sách lệnh. Mỗi lệnh có các trạng thái `from`, một trạng thái `to`, `allowedRoles`,
một `recordFilter` tùy chọn và một `payload` tùy chọn.
[Schema state machine](../../reference/manifest/schema.md#state-machine) liệt kê
các trường.

Yêu cầu procurement khai báo:

```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> SUBMITTED: submit (requester)
    SUBMITTED --> BUDGET_REVIEW: approve (manager, not own)
    BUDGET_REVIEW --> APPROVED: approve_budget (finance, not own)
    SUBMITTED --> REJECTED: reject (reason required)
    BUDGET_REVIEW --> REJECTED: reject (reason required)
    DRAFT --> CANCELLED: cancel (requester)
    SUBMITTED --> CANCELLED: cancel (requester)
    APPROVED --> [*]
    REJECTED --> [*]
    CANCELLED --> [*]
```

`DRAFT` là trạng thái duy nhất có thể chỉnh sửa, nên sau khi yêu cầu được gửi,
nhà cung cấp, số tiền và các dòng hàng được cố định. `approve` và
`approve_budget` mang record filter
`created_by: {_neq: X-Hasura-User-Id}`, nên không ai được phê duyệt chính
yêu cầu của mình. `reject`, được phép cho manager và finance, khai báo payload
bắt buộc `rejection_reason`, nên một lần từ chối luôn nêu rõ lý do.

## Hai cách ghi bản ghi {#two-ways-to-write-a-record}

| Thao tác ghi | Đường đi | Ai kiểm tra |
| --- | --- | --- |
| Tạo bản ghi, chỉnh sửa nội dung hoặc thêm/xóa dòng con | GraphQL qua Hasura | Quyền Hasura được sinh từ `access`; chỉnh sửa nội dung chỉ được phép khi bản ghi ở trạng thái editable |
| Thay đổi trạng thái | `POST /api/cap/process/commands/{app_id}/{command}` | cap-process, đối chiếu manifest đã công bố |

Việc tách biệt này giúp chỉnh sửa thông thường được thực hiện nhanh và giữ mọi
thay đổi trạng thái sau một đường code duy nhất đã được xem xét. Các cột
`status`, `version`, `created_by`, `org_unit_id` và timestamps không bao giờ nằm
trong cột insert hoặc update của client; trigger và máy chủ thiết lập chúng.
Mọi lần cập nhật thành công đều tăng `version`, bất kể đường đi nào thực hiện.

## Cách một lệnh được kiểm tra {#how-a-command-is-checked}

Yêu cầu mang record id, `expected_version` mà người gọi đọc lần cuối và một
`payload` (`{}` khi lệnh không khai báo payload), kèm header `Idempotency-Key`
và vai trò đang thực hiện trong `X-Hasura-Role`.

```mermaid
flowchart TD
    A["Token valid, role granted now?"] -->|no| E401["401 / 403"]
    A --> B["App Ready, command exists, role allowed?"]
    B -->|no| E403["404 / 403"]
    B --> C["Lock record: readable under this role's scope and filter?"]
    C -->|no| E404["404"]
    C --> D["Command record filter matches?"]
    D -->|no| F403["403"]
    D --> P["Payload holds only declared columns with valid values?"]
    P -->|no| E400["400 / 422 naming the field"]
    P --> R{"Receipt for this key?"}
    R -->|same request| OLD["return the stored response"]
    R -->|different request| K409["409"]
    R -->|none| V["Version and from-state match?"]
    V -->|no| V409["409"]
    V --> F["Required attachments CLEAN?"]
    F -->|no| F422["422"]
    F --> W["UPDATE status and payload columns,<br/>audit row, outbox event, receipt,<br/>COMMIT"]
```

Thứ tự rất quan trọng:

- **Hiển thị trước.** Một bản ghi nằm ngoài phạm vi của vai trò sẽ trả lời
  `404`, bất kể payload chứa gì, nên người gọi không thể dò tìm các bản ghi
  mà họ không được xem.
- **Receipt sau quyền truy cập, trước version.** Thử lại một lệnh đã thành công
  sẽ trả về response đã lưu dù version đã thay đổi, nhưng chỉ sau khi quyền
  truy cập hiện tại được kiểm tra lại. Một kết quả đã lưu không bao giờ vượt
  qua quyền đã bị mất.
- **Version dưới lock.** cap-process khóa dòng bản ghi trong transaction, nên
  trong hai lệnh được gửi cùng version, tối đa một lệnh thay đổi trạng thái;
  lệnh còn lại nhận `409`.

[Quy tắc runtime](../../reference/runtime-rules.md#identity-roles-and-commands)
và [ghi, version và audit](../../reference/data-contracts/writes-and-versions.md#version-command-audit-and-retry)
là hợp đồng chính xác, bao gồm mã lỗi.

## Một lệnh ghi những gì {#what-one-command-writes}

Một lệnh thành công chạy một `UPDATE` đặt `status` và các cột trong payload
đồng thời. Trigger tăng `version` và ghi một dòng vào `core.audit_logs` kèm
actor, vai trò đang thực hiện và tên lệnh. Trong cùng transaction, cap-process
chèn một event `command.committed` vào `core.outbox_events` và receipt vào
`cap_process.command_receipts`. Response là
`{entity_id, status, version, executed_at}`.

Các dòng audit là lịch sử của bản ghi.
`GET /api/cap/process/records/{app_id}/{table}/{entity_id}/history` trả chúng
cho người gọi có thể đọc bản ghi, không kèm các snapshot của dòng đã lưu
([lịch sử bản ghi](../../reference/api/capability-routes.md#record-history)).

## Ví dụ: một yêu cầu qua luồng phê duyệt {#example-a-request-through-approval}

1. Requester tạo bản nháp qua GraphQL. Bản ghi bắt đầu ở `DRAFT`, version `1`,
   và máy chủ gán requester cùng phòng ban của họ. Họ thêm hai dòng hàng; mỗi
   thay đổi làm tăng version của yêu cầu, version cuối là `3`.
2. Họ gửi `submit` với `expected_version: 3`. cap-process kiểm tra báo giá đính
   kèm có trạng thái `CLEAN`; yêu cầu chuyển thành `SUBMITTED`, version `4`.
3. Manager của phòng ban requester xem yêu cầu (phạm vi `department` và
   `status` không phải `DRAFT`) và gửi `approve` với version `4`. Record filter
   xác nhận manager không phải người tạo yêu cầu. Yêu cầu chuyển sang
   `BUDGET_REVIEW`.
4. Người xem xét thuộc finance gửi `approve_budget`. Nếu mạng ngắt response
   và App Shell thử lại với cùng `Idempotency-Key`, response đã lưu được trả về
   và không có gì được ghi hai lần.
5. Nếu người xem xét gửi `reject` với `rejection_reason` rỗng, cap-process sẽ
   từ chối lệnh với `400` và trường `payload.rejection_reason`.

## Những bảo đảm bạn nhận được {#what-guarantees-you-get}

- Trạng thái, các cột trong payload, version, dòng audit, event và receipt
  commit cùng nhau hoặc không commit gì cả.
- cap-process từ chối lệnh dựa trên dữ liệu đọc đã lỗi thời (`409`), kể cả khi
  một dòng hàng thay đổi sau lần đọc.
- Thử lại với cùng key và cùng yêu cầu không bao giờ chạy lệnh hai lần; tái sử
  dụng key cho yêu cầu khác bị từ chối.
- Chỉ các transition đã khai báo, bởi các vai trò đã khai báo, trên các bản ghi
  vai trò có thể đọc, mới có thể xảy ra.

## Giới hạn {#limits}

- Record filter so sánh các cột của một bản ghi. Chúng không thể yêu cầu hai
  bước do hai người khác nhau thực hiện: một người giữ cả vai trò manager và
  finance có thể phê duyệt cả hai bước của yêu cầu do người khác tạo.
  Việc tách nhiệm vụ giữa các bước là trách nhiệm quản trị vai trò (#114).
- Một lệnh chỉ thay đổi một bản ghi. Không có transition đa bản ghi và không
  có guard ngoài vai trò, phạm vi, record filter, quy tắc payload và attachment.
- Cột payload phải là `text`, `uuid`, `date` hoặc `numeric`; lệnh không thể đặt
  các kiểu cột khác.
- Bản ghi process và plain không bao giờ bị xóa; hãy khai báo lệnh như `cancel`
  thay thế.

## Liên quan {#related}

- [Schema state machine](../../reference/manifest/schema.md#state-machine)
- [Ghi, version và audit](../../reference/data-contracts/writes-and-versions.md)
- [Quy tắc runtime](../../reference/runtime-rules.md#identity-roles-and-commands)
- [Yêu cầu](../../tasks/use/requests.md) và [Việc của tôi](../../tasks/use/my-work.md)
- [Xây workflow phê duyệt](../../tutorials/approval-workflow.md)
- [Workflow và sự kiện](workflows-and-events.md) và [File](files.md)
- [Phân quyền](../security/authorization.md#commands) và [Audit](../security/audit.md)
