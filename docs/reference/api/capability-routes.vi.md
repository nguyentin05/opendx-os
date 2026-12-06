---
title: Các route của capability
description: Bề mặt HTTP dự kiến của cap-hr, cap-process, cap-data và cap-ai.
diataxis: reference
status: active
last_reviewed: 2026-12-06
source_reviewed: 2026-12-06
---

# Các route của capability

Mọi route được truy cập qua gateway bằng Keycloak bearer token; với lời gọi có
phạm vi vai trò, gửi vai trò đang sử dụng trong `X-Hasura-Role`.
`contracts/runtime-v1.openapi.yaml` mô tả các route cap-process, ngoại trừ
`POST /api/cap/process/files/private/upload`.

| Capability | Các route | Trạng thái |
| --- | --- | --- |
| `dxos-authz` | `GET /api/auth/me`, `GET /api/auth/apps`; với `role_operator`: `GET /api/auth/users`, `GET /api/auth/roles`, `PUT` và `DELETE /api/auth/users/{user_id}/roles/{role}` ([Tích hợp UI](../../tasks/develop/integrate-the-ui.md#2-who-am-i-and-what-can-i-open)) | Đã triển khai |
| `cap-hr` | `GET /api/cap/hr/me`, `GET /api/cap/hr/org-units`, `GET /api/cap/hr/staff`; với `role_hr_admin`: `POST /api/cap/hr/org-units`, `PATCH /api/cap/hr/org-units/{id}`, `PUT` và `DELETE /api/cap/hr/staff/{user_id}` ([Tích hợp UI](../../tasks/develop/integrate-the-ui.md#8-administration)) | Đã triển khai |
| `cap-process` | `POST /api/cap/process/commands/{app_id}/{command}`, `POST /api/cap/process/files/upload`, `GET /api/cap/process/files/{file_id}`, `GET /api/cap/process/records/{app_id}/{table}/{entity_id}/history` (xem bên dưới); `POST /api/cap/process/files/private/upload` cho nguồn thư viện cá nhân và `POST /api/cap/process/files/knowledge/upload` cùng `GET /api/cap/process/files/knowledge/{file_id}/status` cho tri thức ứng dụng ([hợp đồng tri thức](../rag/knowledge-contract.md)) | Đã triển khai |
| Tác động `cap-process` | `POST /api/cap/process/effects/work-item`, chỉ dành cho workflow service; gateway không định tuyến đến route này ([sự kiện](events.md#workflow-deployment)) | Đã triển khai |
| `cap-data` | `POST /api/cap/data/ot/events`, `POST /api/cap/data/lakehouse/export` | Chưa được đưa vào hoạt động: handler nhắm đến các bảng core đã ngừng sử dụng, Compose không triển khai chúng và gateway không định tuyến đến chúng; dự kiến v1.1.0 (#111) |
| `cap-ai` | [API tri thức và nguồn](../rag/api.md), [câu trả lời model tùy chọn](../rag/answers.md) và các cuộc hội thoại của chủ sở hữu bên dưới, dưới `/api/cap/ai/` | Được triển khai trong overlay `compose.rag.yaml`; các route `/rag` cũ và route trích xuất không khả dụng |

## Lỗi và giới hạn {#errors-and-limits}

Mỗi dịch vụ trả phản hồi từ chối theo cấu trúc riêng:

| Dịch vụ | Nội dung lỗi |
| --- | --- |
| cap-process | `{"error":{"code":"<HTTP status text>","message":"<HTTP status text>"}}`. Payload command bị từ chối thay vào đó trả `{"error":{"code","message","field"}}` với code `FIELD_REQUIRED`, `INVALID_PAYLOAD` hoặc `INVALID_CHARACTER` ([ghi dữ liệu và phiên bản](../data-contracts/writes-and-versions.md)) |
| cap-ai | `{"error":{"code","message","field"}}` cho lỗi từ chối mà người gọi có thể sửa ([Knowledge API](../rag/api.md)); các lỗi từ chối khác dùng body FastAPI `{"detail":"<text>"}` |
| `dxos-authz`, cap-hr | `{"error":"<text>"}` |

Quy tắc request command nằm trong
[tích hợp UI](../../tasks/develop/integrate-the-ui.md#5-change-a-records-state-commands).

| Giới hạn | Giá trị |
| --- | --- |
| GraphQL requests (`/v1/graphql`) | 1.200 mỗi phút cho mỗi địa chỉ client |
| `/api/cap/process/*`, `/api/cap/hr/*`, `/api/cap/ai/*` | 600 mỗi phút cho mỗi địa chỉ client, áp dụng riêng từng nhóm |
| `/api/auth/*` | 300 mỗi phút cho mỗi địa chỉ client |
| GraphQL request body | 256 KiB |
| Command request body | 64 KiB |
| Tải tệp lên | 20 MiB |
| `ROLE_CACHE_TTL` | Tối đa `1m`; xem [cấu hình](../configuration.md#identity-keycloak-and-oidc) |

Khi vượt giới hạn tốc độ, gateway trả về `429`.
[Giới hạn và timeout của gateway](../../tasks/operate/install-compose.md#gateway-limits-and-timeouts)
mô tả cách gateway đếm địa chỉ client và các giới hạn khác.

## Lịch sử bản ghi {#record-history}

`GET /api/cap/process/records/{app_id}/{table}/{entity_id}/history` trả về
lịch sử kiểm toán của một bản ghi. `{table}` là tên bảng trong registry theo
định dạng portal nhận được: `schema.table`. Như với command, gửi bearer token
và role đang sử dụng trong `X-Hasura-Role`.

Trước khi đọc các hàng audit, route kiểm tra bản ghi theo cùng viewer và quy
tắc select như command. Bảng không xác định, bảng con, bản ghi không tồn tại
và bản ghi ngoài phạm vi của người gọi đều trả về 404 để route không tiết lộ
sự tồn tại. Application, table hoặc record ID sai định dạng trả về 400. Phản
hồi có dạng
`{"entries":[{"at","action","actor":{"id","display_name"},"acting_role","acting_role_description","version","status"}]}`:
tối đa 200 mục mới nhất, sắp theo thứ tự cũ nhất trước. `acting_role_description`
là mô tả role trong registry và bị lược bỏ nếu rỗng. `status` chỉ có khi bảng
có state machine và quy tắc select của role cho phép hiển thị `status`. Khi
quy tắc select không cho phép hiển thị `created_by`, phản hồi lược bỏ `actor`,
`acting_role` và `acting_role_description`; `at` và `action` vẫn có, còn
`version` vẫn có nếu hàng audit ghi nhận giá trị này. Route không bao giờ trả
payload audit, các cột chain/sequence hoặc cột hash.

## Các cuộc hội thoại của chủ sở hữu {#owner-conversations}

Đường dẫn cơ sở là `/api/cap/ai/conversations`. Gửi access token dạng bearer;
server xác định người dùng Core đang hoạt động và các role hiện tại của họ
trong ứng dụng nguồn.

| Phương thức và đường dẫn tương đối | Request và response |
| --- | --- |
| `POST` (đường dẫn cơ sở) | Gửi `{"title":"…"}` để tạo cuộc hội thoại thuộc sở hữu của người gọi. Trả 201 cùng `id`, `title` và `created_at`. |
| `GET` (đường dẫn cơ sở) | Liệt kê tối đa 50 cuộc hội thoại thuộc sở hữu. Có thể truyền UUID `cursor`. Trả `conversations` cùng timestamp tạo và `next_cursor` có thể là null. |
| `GET /{id}` | Đọc tối đa 50 tin nhắn của chủ sở hữu theo thứ tự. Có thể truyền `after_seq`. Trả `title` hiện tại, `messages` và `next_after_seq` có thể là null. |
| `DELETE /{id}` | Chấm dứt quyền truy cập vào cuộc hội thoại. Trả 204. |
| `POST /{id}/messages` | Gửi `{"query":"…"}` và một UUID `Idempotency-Key` cho mỗi ý định. Trả một lượt xử lý không streaming. Khi thử lại do lỗi truyền tải, dùng lại key và câu hỏi đó. |
| `GET /{id}/citations/{chunk}` | Lấy URL trích dẫn đã trả về với chính xác `document_id`, `version_id` và `message_seq` của tin nhắn assistant. Quyền READ hiện tại được kiểm tra ở mỗi lần truy xuất. |

Sau lượt đầu đủ điều kiện, dịch vụ có thể tạo tiêu đề ngắn cho cuộc hội thoại
vẫn đang dùng tiêu đề mặc định. Việc tạo bắt đầu sau khi gửi phản hồi lượt:
dịch vụ gửi một chỉ dẫn tạo tiêu đề và câu hỏi đầu tiên đến LLM đã ghim cho
lượt đó, tùy theo giới hạn context hiện tại và chính sách xử lý. Lượt không khả
dụng, lượt phát lại và các lượt sau giữ nguyên tiêu đề. Chủ sở hữu đọc tiêu đề
đã lưu từ danh sách hoặc lịch sử hội thoại.

Phản hồi lượt mới có `status`, `answer` và `reason` có thể null, cùng
`citations`. `answer` là Markdown; phong bì JSON cũ vẫn được chấp nhận nhưng
không bắt buộc. Câu trả lời có thể trích dẫn trong dòng bằng liên kết
`[nhãn](#cite-<citation_id>)` với ID nằm trong chính danh sách `citations`;
liên kết không khớp được hiển thị dưới dạng văn bản thường, và danh sách nguồn
dự phòng được loại trùng theo tiêu đề tài liệu. `ANSWERED` mang câu trả lời
không rỗng và danh sách trích dẫn có thể rỗng. Một lời giải thích giới hạn hoặc
một câu hỏi làm rõ cũng có thể là câu trả lời. `UNAVAILABLE` mang lý do lỗi và
`answer` null. Phản hồi kết thúc đã lưu mang `message_seq` bền vững của
assistant; tin nhắn người dùng liền kề có sequence nhỏ hơn một.

Thử lại cùng key và câu hỏi sẽ dùng lại phản hồi đã lưu mà không gửi thêm đến
model khi provenance nguồn của nó vẫn đủ điều kiện. Nếu quyền truy cập đã thay
đổi hoặc không xác minh được provenance, lượt thử lại trả `UNAVAILABLE` cùng
`AUTHORIZATION_CHANGED`, `answer` null, danh sách trích dẫn rỗng và không có
sequence. Phản hồi cũ còn được phép đọc vẫn có thể chứa `mode` hoặc trạng thái
cũ `NO_EVIDENCE`.

Lượt thử lại đang chờ, ý định cạnh tranh hoặc nội dung khác dùng cùng key trả
HTTP 409. Lời gọi chưa xác
thực trả 401. Cuộc hội thoại của người khác và trích dẫn không truy cập được
trả 404. Thu hồi nguồn vẫn giữ transcript đã gửi cho chủ sở hữu nhưng hạn chế
quyền truy cập trích dẫn trong tương lai và context gửi đến model. Xem
[hành vi Assistant](../rag/answers.md).
