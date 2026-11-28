---
title: Tài liệu tham chiếu RAG
description: Đặc tả hợp đồng tri thức, các tác vụ xử lý metadata, phân quyền truy cập nguồn dữ liệu và câu trả lời.
diataxis: reference
audience: [app-author, platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-20
---


# Tài liệu tham chiếu RAG

| Trang | Trạng thái | Nội dung |
| --- | --- | --- |
| [Đặc tả hợp đồng tri thức](knowledge-contract.vi.md) | Đang áp dụng | Các trường manifest của Knowledge v1, cấu trúc dữ liệu publication và các tệp riêng tư |
| [Metadata gốc và các tác vụ](native-metadata.vi.md) | Đang áp dụng | Quyền sở hữu metadata của cap-ai, các tác vụ nhập dữ liệu, cơ chế ủy quyền và migration |
| [Câu trả lời từ mô hình](answers.vi.md) | Đang áp dụng | Gateway trả lời tùy chọn, trích dẫn nguồn và các giới hạn xử lý trên nền tảng lưu trữ |
| [API](api.vi.md) | Đang áp dụng; triển khai một phần | API HTTP của Knowledge và các route được cap-ai cung cấp |
| [Phân quyền](authorization.vi.md) | Đang áp dụng | Cơ chế phân quyền truy cập nguồn dữ liệu và mô hình định danh |

Việc công bố package được triển khai độc lập với quá trình lập chỉ mục. Cơ chế cấp quyền và cung cấp dữ liệu phải vượt qua các điều kiện nghiệm thu riêng; một bảng đang ở trạng thái không hoạt động không thể được xem là bằng chứng xác nhận một route đã sẵn sàng.
