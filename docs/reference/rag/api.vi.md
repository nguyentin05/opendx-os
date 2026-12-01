---
title: API tri thức
description: Đặc tả HTTP cho việc nhập dữ liệu tri thức và truy xuất dữ liệu theo phạm vi truy cập.
diataxis: reference
status: active
last_reviewed: 2026-11-23
source_reviewed: 2026-11-23
---


# API Tri thức và Assistant

## API Tri thức công khai {#public-knowledge-api}

Tất cả các endpoint công khai đều sử dụng `/api/cap/ai`. Các lệnh liên quan đến tri thức và quản trị yêu cầu bearer token đã được xác minh và `X-Hasura-Role` được chọn hiện tại. Các lệnh của Assistant sử dụng subject đã được xác minh và phân giải từng vai trò ứng dụng ở phía máy chủ. `GET /health` kiểm tra trạng thái sẵn sàng của database đã triển khai mà không truy cập nội dung.

| Phương thức và đường dẫn | Chức năng |
| --- | --- |
| POST /documents | Đăng ký một `file_id` riêng tư, sạch với `standard-text-v1`; các yêu cầu lặp lại trả về thông tin đăng ký hiện có |
| GET /documents | Trả về metadata tài liệu của chủ sở hữu theo phân trang và trạng thái nhập dữ liệu |
| DELETE /documents/{id} | Chủ sở hữu xóa tài liệu với revision được chỉ định trong `If-Match` |
| POST /documents/{id}/retry | Đặt lại công việc nhập dữ liệu hiện tại đã thất bại với revision được chỉ định trong `If-Match` |
| GET /app-indexing-failures | Trang dành cho Platform Admin hiển thị các công việc xử lý chỉ mục của ứng dụng hiện đang thất bại |
| GET /documents/{id}/original | Xác thực lại quyền truy cập và trả về tệp gốc trong giới hạn cho phép hoặc chuyển hướng đến File Service được bảo vệ |
| POST /search | Tìm kiếm từ vựng hoặc tìm kiếm kết hợp với phạm vi PERSONAL, APP hoặc ALL |
| GET /documents/{id}/citations/{chunk} | Xem trước trực tiếp và thông tin nguồn gốc; yêu cầu `version_id` hiện tại |
| GET /app-knowledge | Đọc các source và cung cấp riêng các chức năng quản lý quyền truy cập được cấp |
| GET /documents/{id}/grant-management | Trả về danh sách quyền được cấp, giới hạn quyền hiện tại và revision |
| POST /documents/{id}/grants | Cấp quyền cho người dùng được chỉ định với `If-Match` |
| DELETE /documents/{id}/grants/{user} | Thu hồi quyền đã cấp cho người dùng được chỉ định với `If-Match` |
| POST /answers | Tạo câu trả lời cho ứng dụng dựa trên bằng chứng; trả về kết quả tìm kiếm từ vựng nếu không thể tạo câu trả lời |
| GET, POST /conversations | Liệt kê hoặc tạo các cuộc hội thoại chỉ chủ sở hữu được truy cập |
| GET, DELETE /conversations/{id} | Trả về lịch sử theo phân trang hoặc cho phép chủ sở hữu xóa cuộc hội thoại |
| POST /conversations/{id}/messages | Xử lý một lượt hội thoại không streaming với `Idempotency-Key` dạng UUID |
| GET /conversations/{id}/citations/{chunk} | Xác thực quyền của chủ sở hữu và quyền truy cập source hiện tại đối với một trích dẫn trong tin nhắn đã lưu |

Các thao tác không được xác thực, bị từ chối quyền, bị che giấu, xung đột hoặc không khả dụng sử dụng các mã HTTP 401, 403, 404, 409 và 503 tùy trường hợp. Phản hồi của Assistant cũng thông báo rõ các trường hợp không khả dụng và không đủ bằng chứng. Không API nào trả về bản ghi hội thoại thô của các công cụ. Việc tải tệp lên và trạng thái quét tệp tiếp tục được xử lý thông qua Core File Service và Hasura hiện có.

Thông tin tóm tắt về tài liệu và source của ứng dụng hiển thị `error_code`, `embedded_chunks`, `total_chunks` và `can_retry` tùy theo quyền truy cập của bên gọi. `embedded_chunks` đếm số vector tương thích với slot đang được kích hoạt. `total_chunks` có giá trị null trước khi staging. Một version READY đã lỗi thời sẽ báo trạng thái PENDING và `active_version_available` phản ánh trạng thái sẵn sàng truy xuất hiện tại.

Thao tác thử lại yêu cầu revision hiện tại của tài liệu được truyền trong `If-Match`. Chủ sở hữu tài liệu riêng tư, bên gọi có quyền READ và MANAGE hiện tại đối với ứng dụng, hoặc Platform Admin đối với một công việc của ứng dụng đáp ứng điều kiện đều có thể thực hiện thao tác này. Gửi `{"accept_uncertain": true}` để xác nhận thử lại sau trạng thái `MODEL_CALL_UNCERTAIN`. Yêu cầu được chấp nhận sẽ trả về 204, tăng revision và attempt của tài liệu, đồng thời giữ nguyên các vector tương thích và model ledger. Revision lỗi thời, công việc chưa thất bại hoặc thiếu xác nhận về trạng thái không chắc chắn sẽ trả về 409. Đối tượng đích bị che giấu sẽ trả về 404.

Danh sách các công việc của ứng dụng đã thất bại chấp nhận cursor là UUID của tài liệu và trả về tối đa 50 hàng, bao gồm ID tài liệu, revision, ID ứng dụng, ID source và mã lỗi an toàn. Danh sách này không bao gồm các công việc riêng tư và các source đã bị thu hồi.

## Các endpoint nội bộ về source và publication {#internal-source-and-publication-endpoints}

Chỉ subject của dispatcher đã được xác minh mới được phép gửi POST đến `/internal/v1/package-sources/reconcile`. Máy chủ xác thực ứng dụng Core hiện tại, generation và spec digest trước khi đăng ký. Môi trường triển khai chỉ định tuyến các đường dẫn công khai `/api/cap/ai/*` thông qua APISIX.

Subject của File Service được phép gửi POST đến `/internal/v1/source-delegations/validate`. Quyền được cấp này được ràng buộc với ingestion lease hiện tại, subject chính xác của worker, chủ sở hữu, tệp gốc sạch và content hash. File Service kiểm tra quyền này trước khi đọc và trước khi trả về dữ liệu dạng byte.

## Model Gateway {#model-gateway}

Bốn slot sử dụng chung một gateway dựa trên LiteLLM. Các lệnh của Platform Admin trong `/admin` quản lý provider, các revision model bất biến, liên kết slot và hai tùy chọn bật chức năng knowledge hosted. Các lệnh đọc registry trả về thông tin về sự hiện diện của thông tin xác thực cùng trạng thái kiểm toán và trạng thái operation ở mức an toàn. Các phép kiểm tra thử nghiệm (synthetic probe) sử dụng các đầu vào cố định.

Gateway đánh giá vai trò, source và các thiết lập xử lý hiện tại trước khi dispatch, sau đó xác nhận một operation được lưu trữ bền vững và ghi nhận rằng yêu cầu có thể đã được gửi đi. Bước kiểm tra cuối cùng ở tầng transport lặp lại việc xác minh quyền hạn và đích nhận. Một operation có trạng thái không chắc chắn sẽ không bao giờ được gửi lại. Mặc định, chức năng knowledge hosted bị từ chối đối với từng classification nếu chưa được bật.

[Chính sách xử lý](authorization.md#model-processing-policy).