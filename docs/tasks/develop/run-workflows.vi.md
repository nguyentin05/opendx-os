---
title: Chạy quy trình làm việc
description: Khai báo, triển khai và gỡ lỗi các luồng ứng dụng do Kestra thực thi.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Chạy quy trình làm việc

Mục tiêu: khai báo một quy trình trong gói ứng dụng, triển khai quy trình đó và
theo dõi một sự kiện đi qua quy trình.

Gói ứng dụng không mang code. Các quy trình của nó là luồng Kestra trong
`workflows/*.yaml`. Operator triển khai chúng, còn cap-process cung cấp cho
chúng các sự kiện bền bỉ.

[Workflows and events](../../concepts/building-blocks/workflows-and-events.md)
giải thích cách các lệnh, sự kiện và effect kết hợp với nhau.
[Hướng dẫn quy trình phê duyệt](../../tutorials/approval-workflow.md) xây dựng
một luồng hoàn chỉnh từng bước.

## Khai báo quy trình làm việc {#declare-a-workflow}

Thêm một tệp luồng vào gói ứng dụng và tham chiếu nó từ `spec.workflows`. Luồng
phải:

- sử dụng workflow id trong manifest và namespace `dxos.apps.<app_id>`;
- khai báo đúng một webhook trigger được khóa bằng `DXOS_WEBHOOK_KEY`;
- chỉ sử dụng các task `If`, `http.Request` và `Log`;
- gọi effect bằng `POST` đến
  `{{ secret('DXOS_PROCESS_URL') }}/api/cap/process/effects/work-item`, đây là
  route effect duy nhất.

Nội dung webhook là sự kiện `command.committed` được định nghĩa trong
`contracts/events-v1.schema.json`; luồng phân nhánh dựa trên các trường của nó,
chẳng hạn như `trigger.body.payload.command`.

Operator từ chối scripts, containers, schedules và requests đến các host khác,
đồng thời loại gói ra khỏi phiên bản cho đến khi luồng của nó được chấp nhận.

## Triển khai và sửa chữa {#deploy-and-repair}

Operator triển khai luồng trong quá trình reconcile và ghi lại từng luồng trong
`core.app_workflows`. Một tệp quy trình thay đổi được triển khai lại mà không cần
cài đặt lại ứng dụng. Luồng bị xóa, tắt hoặc chỉnh sửa trong Kestra sẽ được khôi
phục từ định nghĩa đã ghi trong lần reconcile tiếp theo. Khi xóa quy trình khỏi
manifest hoặc gỡ cài đặt ứng dụng, luồng và dòng dữ liệu tương ứng sẽ bị xóa.

Nếu chưa cấu hình workflow engine, Operator cài đặt ứng dụng nhưng không thay
đổi các quy trình.

## Theo dõi một sự kiện {#follow-an-event}

`core.app_workflows` là tuyến đường. cap-process gửi một sự kiện đã lưu vào đúng
một luồng của ứng dụng sở hữu sự kiện đó và đăng ký theo loại sự kiện. Đích đến
không bao giờ lấy từ sự kiện hoặc caller. Nếu không có luồng nào được ghi, sự
kiện ở lại outbox và được thử lại theo cơ chế backoff.

Luồng gọi lại bằng `{"event_id", "step_name"}` với credential của workflow
service, không phải user token. Effect được giải từ sự kiện đã lưu và manifest,
và chạy tối đa một lần cho mỗi cặp event và step.

Một request step không tự đặt `retry` được triển khai với exponential retry
policy, vì vậy một sự cố ngắn với cap-process không làm hỏng execution. Sự kiện
có step đã khai báo chưa chạy sau 5 phút kể từ khi gửi sẽ được đưa lại vào
outbox và gửi lại với cùng event ID, tối đa 10 lần gửi. Step đã chạy sẽ không
được chạy lại. Chính sách chính xác và truy vấn các sự kiện đã hết số lần thử
nằm trong [workflow events](../../reference/api/events.md).

Các effect trên cùng một record tuân theo thứ tự sự kiện, không theo thứ tự
workers gọi lại; xem [runtime rules](../../reference/runtime-rules.md#identity-roles-and-commands).

## Gỡ lỗi {#debug}

1. Theo dõi log của Operator và cap-process:

    ```bash
    docker compose logs -f operator
    docker compose logs -f cap-process
    ```

2. Kiểm tra gói đã được chấp nhận và `core.app_workflows` có dòng dữ liệu.
3. Kiểm tra luồng tồn tại trong Kestra với namespace và ID mong đợi.
4. Kiểm tra dòng outbox không có `last_error`, hoặc lỗi nêu rõ destination bị
   từ chối.
5. Kiểm tra event ID và step name khớp với callback payload của luồng.

Hợp đồng đầy đủ nằm trong
[workflow deployment and events](../../reference/api/events.md).
