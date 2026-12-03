---
title: Môi trường thực thi của Python Intelligence
description: Kiến trúc topology của dịch vụ AI, rủi ro trong quá trình phân tích cú pháp tài liệu, chính sách mô hình và thẩm quyền chuyển đổi.
diataxis: explanation
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-11-30
---

# ADR 0011: Môi trường thực thi của Python Intelligence

Đã chấp thuận ngày 2026-11-26.

`cap-ai` chạy FastAPI, cơ chế truy xuất Haystack và một Assistant sử dụng LangGraph.

`cap-ai-worker` chạy Celery và Docling trong cùng tiến trình. Cả hai sử dụng chung một Python image đã được khóa phiên bản. PostgreSQL cung cấp chức năng tìm kiếm toàn văn, pgvector và PGMQ. Alembic chạy một lần cho mỗi lần triển khai và chỉ quản lý schema `cap_ai`. Core và Go Operator tiếp tục nắm quyền quản lý định danh, vai trò, tệp và hoạt động công bố.

Docling phân tích cú pháp Markdown và PDF trong worker. Mọi tác vụ nhập dữ liệu đều phải tuân thủ các yêu cầu về kiểm tra và tiếp nhận bằng ClamAV, xác minh tệp, tài sản mô hình ngoại tuyến, giới hạn số trang và giới hạn thời gian của Celery. OCR tiếng Anh sử dụng Tesseract. Việc cô lập parser được hoãn lại trong đợt triển khai này. Nếu parser bị xâm phạm, kẻ tấn công có thể tiếp cận các quyền DB, thông tin đăng nhập broker và master key của mô hình mà worker đang nắm giữ. Chỉ triển khai đợt này tại những môi trường có mức độ tin cậy đối với tài liệu và rủi ro triển khai ở mức có thể chấp nhận được. Cơ chế cô lập parser riêng biệt trước đây và các yêu cầu xác nhận sandbox tương ứng không còn được áp dụng.

Bản sửa đổi (2026-11-30): cùng pipeline Docling ngoại tuyến đã khóa phiên bản
cũng phân tích văn bản quét tiếng Việt (Tesseract với `eng` và `vie`), cấu trúc
bảng trong PDF (TableFormer) và tối đa bốn hình minh họa trong giới hạn; slot
VLM có thể tạo chú thích cho hình. Đây là các khả năng có giới hạn trong phạm
vi rủi ro parser đã chấp nhận, không tạo ra ranh giới tin cậy mới: việc hoãn
cách ly sandbox và mọi tuyên bố rủi ro nêu trên vẫn được giữ nguyên.

Workspace AI Management thay thế CLI quản lý danh mục mô hình của deployment và adapter bên ngoài. Mỗi nhóm LLM, EMBEDDING, VLM và RERANKER chỉ được phép có một phiên bản mô hình bất biến đang hoạt động. Thông tin xác thực của provider được mã hóa bằng khóa Fernet do deployment nắm giữ. Model Gateway là nơi duy nhất thực hiện lời gọi SDK. Danh sách cho phép endpoint ở cấp cài đặt và các phê duyệt phiên bản chính xác giới hạn việc xử lý dữ liệu thông qua dịch vụ hosted. Quyết định từ chối tường minh luôn được ưu tiên hơn quyết định phê duyệt. Quyền READ đối với tài liệu và quyền cho phép gửi dữ liệu đến mô hình là hai quyết định riêng biệt.

[ADR 0014](0014-global-model-processing-policy.md) thay thế cơ chế phê duyệt xử lý theo từng mục đích và từng phiên bản chính xác bằng hai tùy chọn bật/tắt xử lý tri thức hosted trên toàn bộ bản cài đặt (đồng thời loại bỏ danh sách cho phép endpoint, như [ADR 0012](0012-dynamic-provider-management.md) đã ghi nhận). Các quyết định bên dưới về topology runtime, rủi ro của parser, mã hóa thông tin xác thực và sổ ghi nhận thao tác vẫn được giữ nguyên.

Ranh giới thao tác trong ADR 0010 vẫn được áp dụng. Một operation key được lưu trữ bền vững để ghi nhận rằng yêu cầu có thể đã được gửi đi trước khi dữ liệu được truyền ra mạng. Một key đã được sử dụng lặp lại hoặc có trạng thái không chắc chắn sẽ không bao giờ được điều phối gửi lại. Các kết quả đã được xác nhận có thể ghi nhận số token quan sát được. Registry Python và các giao diện SQL thay thế danh mục Go, các stored procedure và cấu trúc profile được đề cập trong ADR 0010.

Alembic từ chối schema AI cũ hoặc các bản ghi ledger cũ. Cần triển khai mới hoàn toàn hoặc thực hiện quy trình xây dựng lại riêng phần AI đã được phê duyệt. Các tệp riêng tư gốc và lịch sử migration của Core nằm ngoài phạm vi xây dựng lại. Các gói ứng dụng và tệp riêng tư gốc có thể được đăng ký lại theo thẩm quyền hiện hành.

Quyết định này thay thế các nội dung về cô lập parser, topology runtime Go, cấp phát mô hình, phê duyệt xử lý và cơ chế migration trong [ADR 0009](0009-native-rag-identity-and-source-boundaries.md) và [ADR 0010](0010-model-operations-without-monetary-admission.md). Các yêu cầu về định danh nguồn dữ liệu, quyền READ hiện hành, lịch sử chỉ chủ sở hữu được truy cập và việc lưu trữ bền vững trạng thái không chắc chắn trong các ADR đó vẫn tiếp tục được áp dụng.
