---
title: Bắt buộc tạo embedding và lập chỉ mục có thể tiếp tục
description: Trạng thái sẵn sàng tìm kiếm, các batch vector được lưu trữ bền vững và việc đăng ký nguồn dữ liệu độc lập.
diataxis: explanation
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-28
---

# ADR 0013: Bắt buộc tạo embedding và lập chỉ mục có thể tiếp tục

**Trạng thái:** Đã chấp thuận

**Ngày:** 2026-11-28

Mỗi phiên bản tri thức có thể tìm kiếm đều phải có chỉ mục hoàn chỉnh tương ứng với phiên bản embedding hiện đang được bật. Việc cài đặt ứng dụng và đăng ký tệp cá nhân vẫn tiếp tục diễn ra độc lập. Nếu thiếu mô hình hoặc chính sách xử lý không cho phép, quá trình lập chỉ mục sẽ ở trạng thái chờ. Việc tải xuống tệp gốc và truy xuất bản ghi hội thoại lịch sử vẫn tuân theo các quy tắc phân quyền hiện hành.

Quyết định này thay thế toàn bộ các quyết định về trạng thái sẵn sàng chỉ dựa trên tìm kiếm toàn văn trong [ADR 0009](0009-native-rag-identity-and-source-boundaries.vi.md) và [ADR 0011](0011-python-intelligence-runtime.vi.md). Cơ chế xếp hạng bằng tìm kiếm toàn văn vẫn khả dụng đối với các nguồn dữ liệu đã sẵn sàng. LLM, VLM và reranking vẫn là các thành phần tùy chọn. Thẩm quyền đối với nguồn dữ liệu, phiên bản mô hình bất biến và các quy tắc không gửi lại yêu cầu trong [ADR 0010](0010-model-operations-without-monetary-admission.vi.md) và ADR 0011 vẫn tiếp tục được áp dụng.

Worker lưu trữ tạm thời toàn bộ văn bản và thông tin nguồn gốc trước khi gọi mô hình embedding. Job nhập dữ liệu hiện có và các bản ghi chunk được sử dụng để lưu tiến trình. Khi chuyển đổi phiên bản, các phiên bản không tương thích sẽ lập tức bị loại khỏi quá trình truy xuất trực tiếp; dispatcher hiện có sẽ lên lịch tạo lại embedding từ văn bản đã lưu. Quá trình nâng cấp Alembic bảo toàn định danh gốc và dữ liệu cũ. Xem [Metadata tri thức và các tác vụ](../reference/rag/native-metadata.vi.md) để biết chi tiết về việc công bố, triển khai và khôi phục.

Một lần thử lại được cấp quyền sẽ tạo attempt mới và giữ lại các vector đã được ghi nhận thành công. Platform Admin có thể quản lý việc lập chỉ mục thất bại của ứng dụng mà không cần quyền READ đối với tài liệu. Các job riêng tư vẫn chỉ cho phép chủ sở hữu truy cập. Xem [API Knowledge và Assistant](../reference/rag/api.vi.md#api-knowledge-công-khai) để biết đặc tả hợp đồng về việc thử lại và theo dõi tiến trình.