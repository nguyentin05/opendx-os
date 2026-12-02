---
title: Workflow và sự kiện
description: Cách event từ lệnh đã commit kích hoạt workflow khai báo và các effect của chúng.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Workflow và sự kiện

Mọi lệnh đã commit để lại một event `command.committed` trong outbox, trong
cùng transaction với thay đổi trạng thái. cap-process phân phối event đến flow
Kestra mà ứng dụng khai báo, và flow yêu cầu cap-process chạy các effect mà
manifest khai báo, chẳng hạn mở work item. Việc phân phối có thể lặp lại; effect
thì không.

## Vì sao có outbox, flow và effect {#why-an-outbox-a-flow-and-an-effect}

- **Outbox** làm event có độ bền như thay đổi trạng thái. Gọi Kestra ngay trong
  lệnh sẽ làm mất event khi Kestra ngừng hoạt động hoặc lệnh gọi thất bại sau
  commit.
- **Flow** giữ routing mà ứng dụng có thể muốn thay đổi: lệnh nào dẫn tới effect
  nào. Đây là file YAML Kestra đã được xem xét, không phải code.
- **Effect** là chính thay đổi nghiệp vụ. Effect chạy trong cap-process, dịch vụ
  phân giải effect từ event đã lưu và manifest, rồi ghi lại rằng effect đã chạy.
  Flow có thể yêu cầu một effect; flow không thể nói effect làm gì hoặc tác động
  đến bản ghi nào.

## Chu kỳ phân phối {#the-delivery-cycle}

```mermaid
sequenceDiagram
    autonumber
    participant P as cap-process command
    participant O as core.outbox_events
    participant PUB as publisher (every 1 s)
    participant K as Kestra flow
    participant E as cap-process effect
    participant S as processed_workflow_steps

    P->>O: INSERT event (pending), in the command's transaction
    PUB->>O: claim due event (in_flight, 60 s lease)
    PUB->>K: POST webhook of the flow in core.app_workflows
    alt engine accepts
        PUB->>O: delivered
    else engine refuses or unreachable
        PUB->>O: pending, next attempt after 2^n s (capped near 17 min)
    end
    K->>E: POST /effects/work-item {event_id, step_name} + service token
    E->>S: already ran? return the recorded result
    E->>E: resolve effect from event + manifest, run it
    E->>S: record (event_id, step_name) in the same transaction
```

1. **Lưu.** Event mang `event_id`, `event_type`, `app_id`, `entity_type`,
   `entity_id`, `entity_version` và một `payload` với lệnh, actor, vai trò đang
   thực hiện, cùng `from_status` và `to_status`.
2. **Định tuyến.** Publisher tra một workflow duy nhất của ứng dụng phát sinh
   event và đăng ký với loại event đó, rồi gửi event đến webhook được ghi cho
   workflow đó trong `core.app_workflows`. Đích đến không bao giờ lấy từ event.
   Publisher đóng một event không có workflow nào đăng ký với một ghi chú; event
   có flow chưa được triển khai thì chờ và được thử lại.
3. **Rẽ nhánh.** Flow sử dụng tác vụ `If` trên thân event (ví dụ
   `trigger.body.payload.command == 'submit'`) và gửi HTTP request cho mỗi step.
   Operator cấp cho mỗi request như vậy nếu nó không có `retry` của riêng mình
   một chính sách exponential retry: 6 lần thử, khoảng cách từ 5 giây đến 1
   phút, tối đa 3 phút.
4. **Effect.** cap-process kiểm tra credential dịch vụ workflow, tải event đã
   lưu, tìm step mà manifest khai báo cho event type, lệnh và tên step, rồi
   chạy step đó tối đa một lần cho mỗi event và step.

## Các effect chưa chạy {#effects-that-did-not-run}

Một engine đã chấp nhận event chưa chắc đã chạy effect của nó: execution có thể
thất bại, hoặc dừng vĩnh viễn nếu engine dừng. Mỗi 30 giây, cap-process tìm các
event đã delivered, cũ hơn 5 phút, mà thiếu step mà ứng dụng khai báo cho lệnh
của event, rồi đưa tối đa 50 event như vậy trở lại outbox. Publisher gửi lại
chúng với cùng event id, nên step đã chạy sẽ không được lặp lại. Sau 10 lần
thử phân phối, event vẫn ở trạng thái `delivered` kèm ghi chú lỗi, và
cap-process ghi lỗi;
[sự kiện workflow](../../reference/api/events.md) cho thấy truy vấn để tìm các
event đó và cách gửi lại một event.

```mermaid
stateDiagram-v2
    [*] --> pending: command commits
    pending --> in_flight: publisher claims
    in_flight --> delivered: engine accepts, or no subscriber
    in_flight --> pending: send failed (backoff)
    in_flight --> pending: lease expired
    delivered --> pending: declared step missing after 5 min
    delivered --> [*]
```

## Các loại effect {#effect-kinds}

Có hai loại effect, cả hai đều trên `cap_work.work_items`:

| Loại | Hành động |
| --- | --- |
| `create_work_item` | Mở một work item trỏ đến bản ghi và version của event, với `title`, `description`, `priority` và `assigneeId` tùy chọn do manifest khai báo |
| `complete_work_item` | Chuyển các work item đang mở của bản ghi do event trước đó tạo sang `DONE` và trả về số lượng đã đóng |

Các effect trên cùng một bản ghi được tuần tự hóa bằng lock, và mỗi work item
ghi nhớ version bản ghi đã mở nó. Một lần completion chỉ đóng các work item
được mở bởi các event trước đó, còn cap-process bỏ qua creation khi một
completion ở vị trí sau đã được ghi lại. Vì vậy, các work item đang mở theo
thứ tự event của bản ghi, không theo thứ tự mà Kestra gọi lại.

Flow hoạt động như tài khoản dịch vụ workflow của nền tảng, một dòng
`core.users` với `role_workflow`. Flow không giữ đăng nhập Keycloak; flow trình
`WORKFLOW_SERVICE_TOKEN` dùng chung. Gateway trả `404` trên route effect, nên
chỉ caller bên trong mạng mới có thể truy cập.

## Ví dụ: luồng xem xét procurement {#example-the-procurement-review}

`apps/procurement` khai báo một workflow, `procurement_approval_flow`, đăng ký
với `command.committed`, gồm hai step:

- `create_review` (`create_work_item`) khi lệnh là `submit`, với tiêu đề
  "Duyệt yêu cầu mua sắm";
- `close_review` (`complete_work_item`) khi lệnh là `approve`, `reject` hoặc
  `cancel`.

Requester gửi một yêu cầu. Publisher phân phối event, nhánh `submit_only` của
flow gọi `create_review`, và một work item xem xét xuất hiện cho các procurement
manager, những người đọc `cap_work.work_items` qua `sharedAccess`. Manager
phê duyệt; event tương ứng gọi `close_review` để đóng work item. Event
`approve_budget` sau đó cũng được phân phối, nhưng không có step nào khai báo
cho nó, nên flow không làm gì và không có gì được phân phối lại.

Nếu Kestra gọi `create_review` hai lần cho cùng event, lần gọi thứ hai trả về
id của work item đầu tiên. Nếu lệnh gọi `close_review` cho `approve` đến trước
`create_review` cho `submit`, cap-process sẽ bỏ qua creation vì đã bị supersede,
thay vì để lại một work item đang mở lỗi thời.

## Những bảo đảm bạn nhận được {#what-guarantees-you-get}

- Một event `command.committed` tồn tại khi và chỉ khi lệnh của nó đã commit,
  và một version bản ghi tối đa chỉ có một event như vậy.
- Mỗi event được phân phối ít nhất một lần khi một flow đăng ký đã được triển khai.
- Mỗi step đã khai báo chạy tối đa một lần cho mỗi event, và các step trên một
  bản ghi theo thứ tự event.
- Flow không thể truy cập host nào ngoài các endpoint effect của cap-process
  và không thể chọn bản ghi hoặc effect mà nó thay đổi.

## Giới hạn {#limits}

- Event type duy nhất là `command.committed`; các effect duy nhất là
  `create_work_item` và `complete_work_item`.
- Một ứng dụng có tối đa một workflow cho mỗi event type. Nhiều subscriber cho
  một event type là lỗi, không phải fan-out.
- Flow chỉ được dùng tác vụ `If`, `http.Request` và `Log`, với một trigger
  webhook: không có script, container hoặc schedule.
- Effect nhất quán cuối cùng với lệnh. Sau 10 lần thử phân phối, một event với
  step bị thiếu cần operator gửi lại.
- Trong procurement, `close_review` đóng work item xem xét khi manager phê duyệt;
  không có work item nào được mở cho bước finance.

## Liên quan {#related}

- [Triển khai workflow và event](../../reference/api/events.md)
- [Workflow trong schema manifest](../../reference/manifest/schema.md#workflows)
- [Quy tắc runtime](../../reference/runtime-rules.md#identity-roles-and-commands)
- [Chạy workflow](../../tasks/develop/run-workflows.md) và
  [Xây workflow phê duyệt](../../tutorials/approval-workflow.md)
- [Lệnh và trạng thái](commands-and-states.md)
