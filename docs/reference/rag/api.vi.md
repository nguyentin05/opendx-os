---
title: API tri thức
description: Hợp đồng HTTP cho ingestion và truy xuất tri thức theo phạm vi.
diataxis: reference
status: active
last_reviewed: 2026-12-07
source_reviewed: 2026-12-07
---

# API tri thức và Assistant

## API tri thức công khai {#public-knowledge-api}

Tất cả endpoint công khai dùng `/api/cap/ai`. Các lệnh tri thức và quản trị
yêu cầu bearer token đã xác minh và `X-Hasura-Role` được chọn hiện tại. Các
lệnh Assistant dùng subject đã xác minh và phân giải từng vai trò ứng dụng ở
phía máy chủ. `GET /api/cap/ai/health` kiểm tra trạng thái sẵn sàng của database
đã triển khai mà không truy cập nội dung.

| Phương thức và đường dẫn | Chức năng |
| --- | --- |
| `POST /documents` | Đăng ký `file_id` có trạng thái CLEAN với `standard-text-v1`. Yêu cầu ứng dụng bao gồm `access: {mode, allowedRoles}`. Yêu cầu lặp lại giống hệt trả về đăng ký hiện có |
| `GET /documents` | Metadata tài liệu của chủ sở hữu theo phân trang và trạng thái ingestion |
| `DELETE /documents/{id}` | Chủ sở hữu cá nhân hoặc MANAGE ứng dụng xóa mềm tài liệu bằng `If-Match` |
| `PATCH /documents/{id}/access` | MANAGE ứng dụng thay đổi `access` bằng `If-Match` |
| `POST /documents/{id}/retry` | Đặt lại job ingestion hiện tại đã thất bại bằng `If-Match` |
| `GET /app-indexing-failures` | Trang dành cho platform operator liệt kê các job ứng dụng hiện đang thất bại |
| `GET /documents/{id}/original` | Kiểm tra READ hiện tại và chuyển hướng đến File Service được bảo vệ |
| `POST /search` | Tìm kiếm từ vựng hoặc kết hợp với phạm vi PERSONAL, APP hoặc ALL |
| `GET /documents/{id}/citations/{chunk}` | Xem trước trực tiếp và nguồn gốc; yêu cầu `version_id` hiện tại |
| `GET /app-knowledge` | Danh sách tài liệu ứng dụng theo phân trang và các quyền quản lý MANAGE riêng, bao gồm `can_upload` cùng giới hạn vai trò dành cho người quản lý |
| `GET /documents/{id}/grant-management` | Danh sách grant, giới hạn hiện tại và revision |
| `POST /documents/{id}/grants` | Thêm grant cho người dùng được nêu tên bằng `If-Match` |
| `DELETE /documents/{id}/grants/{user}` | Thu hồi grant của người dùng được nêu tên bằng `If-Match` |
| `POST /answers` | Câu trả lời ứng dụng dựa trên bằng chứng; trả về kết quả từ vựng nếu không thể tạo câu trả lời |
| `GET, POST /conversations` | Liệt kê hoặc tạo cuộc hội thoại chỉ chủ sở hữu được truy cập |
| `GET, DELETE /conversations/{id}` | Lịch sử theo phân trang hoặc xóa cuộc hội thoại bởi chủ sở hữu |
| `POST /conversations/{id}/messages` | Lượt hội thoại không streaming với UUID `Idempotency-Key` |
| `GET /conversations/{id}/citations/{chunk}` | Xác thực chủ sở hữu và nguồn trực tiếp đối với trích dẫn trong tin nhắn đã lưu |
| `GET /admin/registry` | Provider, model, slot, probe, fallback có thứ tự, protocol, thiết lập xử lý và `assistant_settings` |
| `GET /admin/protocols` | Đặc tả protocol được hỗ trợ và ma trận mục đích |
| `POST /admin/providers`, `PATCH /admin/providers/{id}` | Đăng ký provider (201) hoặc thay đổi provider (204) |
| `POST /admin/models` | Đăng ký revision model bất biến (201) |
| `PUT /admin/slots/{purpose}` | Gán revision model cho slot hoặc xóa liên kết (204); binding yêu cầu probe thành công còn mới |
| `PUT /admin/fallbacks/{purpose}` | Thay danh sách revision fallback có thứ tự cho `LLM`, `VLM` hoặc `RERANKER`; danh sách rỗng sẽ xóa fallback |
| `PATCH /admin/processing-settings` | Thay đổi hai switch tri thức hosted, `allow_hosted_personal` và `allow_hosted_application` |
| `PATCH /admin/assistant-settings` | Thay đổi `working_context_limit` ([bên dưới](#model-gateway)) |
| `POST /admin/models/{purpose}/{revision}/probe` | Chạy phép thử tổng hợp cho revision model đã đăng ký |
| `DELETE /admin/providers/{id}`, `DELETE /admin/models/{revision}` | Xóa mục (204); trả 409 nếu vẫn còn được tham chiếu, 404 nếu không tồn tại |

Các route `/admin` yêu cầu vai trò đang dùng là platform operator
(`role_operator`); vai trò khác nhận 403.

Các yêu cầu bị từ chối mà người gọi có thể sửa dùng phần thân
`{"error":{"code","message","field"}}`. Phần thân yêu cầu không hợp lệ trả 422
với `INVALID_REQUEST` và `field` đầu tiên bị từ chối dưới dạng đường dẫn phân
cách bằng dấu chấm; văn bản có ký tự NUL trả `INVALID_CHARACTER`.
`POST /documents` trả 422 `FILE_INFECTED` nếu file bị bộ quét từ chối, 422
`FILE_NOT_SCANNED` khi file vẫn đang được quét và 415 `UNSUPPORTED_FORMAT`
kèm `accepted` (`application/pdf`, `text/markdown`) nếu media type không được
hỗ trợ.

Thao tác chưa xác thực, bị cấm, bị che giấu, xung đột hoặc không khả dụng lần
lượt dùng HTTP 401, 403, 404, 409 và 503 tùy trường hợp. Xem
[Hội thoại của chủ sở hữu](../api/capability-routes.md#owner-conversations) để
biết các trạng thái lượt của Assistant. Không API nào trả về bản ghi hội thoại
thô của công cụ. Tải ứng dụng dùng
`POST /api/cap/process/files/knowledge/upload`. Người tải lên truy vấn
`GET /api/cap/process/files/knowledge/{file_id}/status` để lấy `file_id` và
`scan_status`, theo quyền MANAGE hiện tại. Trạng thái quét tệp cá nhân tiếp
tục được cung cấp qua Hasura.

Thông tin tóm tắt tài liệu và nguồn ứng dụng hiển thị `error_code`,
`embedded_chunks`, `total_chunks` và `can_retry` tùy theo quyền truy cập của
người gọi. `embedded_chunks` đếm vector tương thích với slot đang bật.
`total_chunks` là null trước khi staging. Một version READY đã cũ báo PENDING;
`active_version_available` phản ánh trạng thái sẵn sàng truy xuất trực tiếp.
`error_code` cũng có thể là `FIGURE_PARTIAL` hoặc `MODEL_CALL_UNCERTAIN` nếu
việc tạo chú thích hình tùy chọn chưa hoàn tất; chỉ mục văn bản và bảng vẫn
READY và có thể tìm kiếm trong trường hợp đó.

Thử lại yêu cầu revision hiện tại của tài liệu được trích dẫn trong `If-Match`.
Chủ sở hữu riêng tư, người gọi có READ và MANAGE ứng dụng hiện tại, hoặc
Platform Admin đối với job ứng dụng đủ điều kiện đều có thể thử lại. Gửi
`{"accept_uncertain": true}` để xác nhận thử lại sau `MODEL_CALL_UNCERTAIN`.
Yêu cầu được chấp nhận trả 204, tăng revision và attempt của tài liệu, đồng
thời giữ lại các vector tương thích và model ledger. Revision cũ, job chưa
thất bại hoặc thiếu xác nhận trạng thái không chắc chắn trả 409. Đối tượng đích
bị che giấu trả 404.

Danh sách job ứng dụng thất bại nhận cursor UUID tài liệu và trả tối đa 50
hàng gồm ID tài liệu, revision, ID ứng dụng và mã lỗi an toàn. Danh sách này
loại trừ job cá nhân và các nguồn đã bị rút.

## Endpoint phân quyền tệp nội bộ {#internal-file-authorization-endpoints}

Chỉ subject File Service đã xác minh mới được POST đến
`/internal/v1/source-delegations/validate` và
`/internal/v1/knowledge-file-access/validate`. Bằng chứng worker ràng buộc với
chính sách tệp, ứng dụng, người tải lên, hash, tài liệu, version, worker, job
và lease chính xác. Kiểm tra READ đối với tệp gốc ràng buộc người dùng và vai
trò được chọn với tài liệu hiện tại và version của chính tệp đó. File Service
xác thực từng bằng chứng với Core trước khi đọc và lấy bằng chứng mới trước
khi phát nội dung ra ngoài. APISIX chỉ định tuyến các đường dẫn công khai.

## Model Gateway {#model-gateway}

Bốn slot dùng chung một gateway dựa trên LiteLLM. Các lệnh của platform
operator trong `/admin` quản lý provider, revision model bất biến, liên kết
slot và hai switch tri thức hosted. Kết quả đọc registry trả về việc thông tin
xác thực có hiện diện hay không cùng trạng thái audit và operation an toàn.
Model row có `params` và `capabilities` với giới hạn kích thước; thông tin
protocol có tại `/admin/protocols`. Synthetic probe dùng đầu vào cố định và có
thể chạy trước khi liên kết.

Reranker sắp xếp lại ứng viên nhưng mặc định không loại bỏ ứng viên. Mỗi hàng
được trả về phải có index duy nhất nằm trong phạm vi; nếu có score thì score
phải là số hữu hạn. Nếu thiếu score, chỉ có một phần score hoặc score không
hữu hạn, hệ thống giữ thứ tự chỉ dựa trên thứ hạng. Chủ sở hữu có thể bật
ngưỡng liên quan cho từng revision thông qua `AI_RERANK_CALIBRATION`; không có
ngưỡng dùng chung được tích hợp sẵn giữa các model. Đầu vào ứng viên dùng
`index_text` đã lưu, còn bằng chứng trả về vẫn dùng `body` của nguồn.

`GET /admin/registry` cũng trả về
`assistant_settings: {"working_context_limit": 16384}` khi cài đặt mới.
Platform operator hiện tại có thể gửi
`PATCH /admin/assistant-settings` với
`{"working_context_limit": 32768}`. Route này yêu cầu đúng một trường, là số
nguyên từ 4,096 đến 1,048,576, và trả về object đã xác nhận. Route ghi lại giá
trị cũ và mới dưới tên `SET_ASSISTANT_SETTINGS`, đồng thời giữ nguyên cả hai
switch hosted. Yêu cầu không hợp lệ trả 422; nếu thiếu bản ghi thiết lập đơn
thì các endpoint registry và thiết lập trả 503. Xem
[Quản trị AI](../../tasks/administer/ai-models.md#assistant-working-context).

Gateway đánh giá vai trò, nguồn và thiết lập xử lý hiện tại trước khi dispatch,
sau đó claim một operation bền vững và ghi nhận rằng yêu cầu có thể đã được
gửi. Binding và từng fallback yêu cầu probe thành công còn mới; khoảng thời gian
là `AI_MODEL_PROBE_MAX_AGE_SECONDS` (mặc định 30 ngày). Fallback có thứ tự và
chỉ dùng cùng lớp thực thi. Từ chối của provider chứng minh request chưa gửi hoặc
mismatch capability cục bộ có thể chuyển sang candidate kế tiếp; lần gửi không
chắc chắn, từ chối chính sách hoặc ngân sách thì không. Retry và candidate dùng
chung một deadline. HTTP request hook xác thực URL chính xác và địa chỉ được
ghim; socket hook theo thread cũng bảo vệ egress ngoài client đó. Chế độ là
`AI_EGRESS_GUARD_MODE` (mặc định `enforce`, hoặc `audit` khi rollout). Kiểm tra
transport cuối cùng xác thực lại thẩm quyền và đích nhận. Kiểm tra này cũng xác
minh revision model đã ghim và ngân sách đầu vào hiện tại cho việc tạo câu trả lời
và rút gọn hội thoại của Assistant. Operation không chắc chắn sẽ không bao giờ
được gửi lại. Tri thức hosted mặc định bị từ chối với mỗi lớp dữ liệu được bật;
xem [Chính sách xử lý](authorization.md#model-processing-policy).
