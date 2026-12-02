---
title: Triển khai workflow và sự kiện
description: Cách triển khai flow, định tuyến sự kiện và callback tác động của workflow.
diataxis: reference
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-11-30
---

# Triển khai workflow và sự kiện

Trang này quy định hợp đồng triển khai flow ứng dụng, cách sự kiện đến flow và
cách flow gọi ngược lại dịch vụ. Để xem mô hình nền tảng, đọc
[workflow và sự kiện](../../concepts/building-blocks/workflows-and-events.md).

## Triển khai workflow {#workflow-deployment}

Flow của ứng dụng là Kestra flow trong package của
ứng dụng (`workflows/*.yaml`). Operator triển khai chúng; bạn không cần tự tải
lên và không cần khởi động lại dịch vụ.

**Flow được phép chứa gì.** Package ứng dụng không chứa code, vì vậy Operator
từ chối flow mà nó không thể phân tích:

- `id` bằng workflow id trong manifest và `namespace` là
  `dxos.apps.<app_id>`, để ứng dụng không thể thay thế flow của ứng dụng khác;
- có chính xác một trigger: webhook dùng
  `{{ secret('DXOS_WEBHOOK_KEY') }}`;
- chỉ cho phép task thuộc loại `io.kestra.plugin.core.flow.If`,
  `io.kestra.plugin.core.http.Request` và `io.kestra.plugin.core.log.Log`;
- request là `POST` đến
  `{{ secret('DXOS_PROCESS_URL') }}/api/cap/process/effects/work-item`, route
  effect duy nhất.

Body webhook là sự kiện `command.committed` được định nghĩa trong
`contracts/events-v1.schema.json`; flow kiểm tra các trường của sự kiện, chẳng
hạn `trigger.body.app_id` và `trigger.body.payload.command`.

Operator cấu hình chính sách retry lũy thừa cho mọi request không tự đặt
`retry` (6 lần thử, ban đầu cách nhau 5 giây và tăng tối đa cách nhau 1 phút,
tổng thời gian tối đa 3 phút), để sự cố ngắn của cap-process không làm lần chạy
bị thất bại.

Operator từ chối script, container, lịch chạy và request đến host khác; package
không được cài đặt cho đến khi flow hợp lệ.

**Triển khai và sửa chữa.** Khi được cung cấp workflow engine
(`KESTRA_URL`, `KESTRA_USER`, `KESTRA_PASSWORD`), mỗi lượt reconcile khiến
engine giữ các flow của ứng dụng đã cài đặt và ghi nhận từng flow trong
`core.app_workflows` (`app_id`, `workflow_id`, `namespace`, `flow_id`,
`definition` đã triển khai và `revision` của engine). Operator triển khai lại
workflow khi file thay đổi mà không cần cài đặt lại ứng dụng; đồng thời khôi
phục flow bị xóa, tắt hoặc chỉnh sửa trong engine từ định nghĩa đã ghi nhận.
Gỡ cài đặt ứng dụng hoặc xóa workflow khỏi manifest sẽ xóa flow và hàng tương
ứng. Khi không có engine, Operator cài ứng dụng nhưng không can thiệp workflow.

**Định tuyến sự kiện.** `core.app_workflows` là bảng định tuyến. cap-process
gửi một sự kiện đã lưu bền vững đến webhook của flow được ghi nhận cho workflow
duy nhất thuộc ứng dụng phát sinh sự kiện và đăng ký loại sự kiện đó:
`<KESTRA_URL>/api/v1/executions/webhook/<namespace>/<flow_id>/<KESTRA_WEBHOOK_KEY>`.
Đích nhận không bao giờ lấy từ sự kiện hoặc người gọi. Khi flow chưa được ghi
nhận, ứng dụng chưa được cài đặt hoặc engine từ chối, sự kiện ở lại outbox và
được thử gửi lại theo backoff; `last_error` lưu nguyên nhân nhưng không lưu đích
nhận. Sự kiện của ứng dụng không khai báo workflow đăng ký loại đó được đóng
với ghi chú "no workflow subscribes to this event". Có nhiều subscriber cho
cùng loại sự kiện là lỗi, không phải lựa chọn.

**Gọi callback.** Flow yêu cầu cap-process thực hiện effect bằng
`{"event_id", "step_name"}`. Workflow engine là dịch vụ, không phải người:
engine không đăng nhập Keycloak mà xác thực bằng credential của workflow
service (`WORKFLOW_SERVICE_TOKEN`, secret `DXOS_WORKFLOW_TOKEN` trong Kestra)
dưới dạng bearer token. Người gọi dùng credential này hoạt động với tư cách
tài khoản workflow service của nền tảng, một hàng `core.users` được tạo sẵn
với `role_workflow`; tài khoản này là actor của work item và hàng audit do nó
tạo. Credential chỉ cho phép những gì ứng dụng đã cài đặt khai báo: effect
được xác định từ sự kiện đã lưu và manifest, và chỉ chạy tối đa một lần cho
mỗi sự kiện và step. Gateway không định tuyến đến các endpoint effect.

**Effect chưa chạy.** Engine chấp nhận sự kiện không có nghĩa effect đã chạy:
execution có thể thất bại hoặc dừng hẳn nếu engine dừng khi đang chạy. Cứ
30 giây, cap-process tìm tối đa 50 sự kiện đã gửi cách đây hơn 5 phút nhưng còn
thiếu một step mà ứng dụng khai báo cho command của sự kiện (không có hàng
`cap_process.processed_workflow_steps`), rồi đưa từng sự kiện trở lại outbox
(`pending`, `last_error` là "workflow effect missing; delivering again").
Publisher gửi lại với cùng event id; step đã chạy sẽ không bị lặp. Sau 10 lần
gửi, sự kiện vẫn ở trạng thái `delivered` với `last_error` là
"workflow effect missing after the last delivery attempt"; cap-process ghi
error cùng event id. Liệt kê các sự kiện đó bằng:

```sql
SELECT id, app_id, attempt_count, delivered_at FROM core.outbox_events
 WHERE last_error = 'workflow effect missing after the last delivery attempt';
```

Sau khi khắc phục nguyên nhân, đặt sự kiện về `pending`, xóa `last_error` và
`delivered_at`, đồng thời giảm `attempt_count` để gửi lại.

| Thiết lập | Thành phần sử dụng | Ý nghĩa |
| --- | --- | --- |
| `KESTRA_URL`, `KESTRA_USER`, `KESTRA_PASSWORD` | operator, cap-process | URL cơ sở và basic credential của engine |
| `KESTRA_WEBHOOK_KEY` | cap-process, Kestra (`DXOS_WEBHOOK_KEY`) | Khóa webhook trigger của flow ứng dụng |
| `WORKFLOW_SERVICE_TOKEN` | cap-process, Kestra (`DXOS_WORKFLOW_TOKEN`) | Credential workflow service, tối thiểu 32 ký tự |
| `DXOS_PROCESS_URL` (Kestra secret) | Kestra | Địa chỉ để flow truy cập cap-process bên trong mạng |
