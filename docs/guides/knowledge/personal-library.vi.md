---
title: Thư viện tài liệu cá nhân
description: Cho phép tiếp nhận và truy xuất tài liệu chỉ dành cho chủ sở hữu.
diataxis: how-to
audience: [app-author, operator]
status: active
owner: platform
last_reviewed: 2026-11-16
---



# Thư viện cá nhân

Khởi chạy [cài đặt AI bằng Docker Compose](models.vi.md#cài-đặt-bằng-compose).

Cấp cho người dùng đã đăng nhập một vai trò còn hiệu lực trong ứng dụng ở trạng thái `Ready`, trong đó khai báo knowledge cho phép sử dụng Thư viện cá nhân. Thanh bên Workspace mở thư viện độc lập với chế độ xem ứng dụng hiện tại.

## Tải lên và tìm kiếm

1. Chọn một tệp Markdown hoặc PDF có dung lượng tối đa 20 MiB. File Service lưu trữ bản gốc bất biến, chỉ chủ sở hữu được truy cập và đưa tệp vào khu vực cách ly để quét.
2. Khi quá trình quét xác nhận tệp an toàn, Workspace đăng ký tài liệu. Worker trích xuất văn bản và thông tin nguồn gốc thông qua Docling, bao gồm cả OCR tiếng Anh cho các tệp PDF được quét. Workspace hiển thị trạng thái đang chờ, đang lập chỉ mục, sẵn sàng hoặc thất bại.
3. Tìm kiếm trong thư viện, mở trích dẫn để xem bản xem trước được bảo vệ hoặc tải xuống tệp gốc. Chức năng tìm kiếm và trích dẫn khả dụng khi quá trình lập chỉ mục embedding hiện tại hoàn tất. Có thể thử lập chỉ mục lại các tài liệu gặp lỗi ngay trong thư viện. Với một lời gọi chưa xác định rõ kết quả, cần xác nhận rằng một yêu cầu khác có thể sử dụng tài nguyên của nhà cung cấp hoặc phát sinh chi phí.
4. Xóa một mục trong thư viện để loại mục đó khỏi các lần truy xuất và trích dẫn mới. File Service vẫn giữ lại tệp gốc được bảo vệ.

Chỉ chủ sở hữu hiện tại mới có thể đọc dữ liệu tri thức cá nhân. Việc sở hữu vai trò Platform Admin không làm thay đổi quyền này. Khi vai trò truy cập thư viện bị thu hồi hoặc tài khoản bị vô hiệu hóa, quyền truy cập nội dung mới sẽ bị loại bỏ, ngay cả khi tài liệu đã được lập chỉ mục. Quyền xử lý thông qua dịch vụ hosted độc lập với quyền đọc: chức năng này yêu cầu bật công tắc `Tri thức cá nhân` trên toàn bộ bản cài đặt.

[Phân quyền](../../reference/rag/authorization.vi.md).

## Xác minh và giới hạn

Chạy `make test-ai` để kiểm tra vai trò PostgreSQL, quá trình nhập dữ liệu và trích dẫn. Đường xử lý Core File Service vẫn được kiểm tra riêng bằng lệnh `scripts/test-rag.sh source` trên một bản cài đặt đã được cấu hình. Các định dạng được hỗ trợ, giới hạn OCR và rủi ro triển khai được trình bày trong [hướng dẫn AI](models.vi.md).

