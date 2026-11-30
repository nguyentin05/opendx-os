---
title: Câu trả lời từ mô hình
description: Gateway trả lời tùy chọn, trích dẫn nguồn và các quy tắc xử lý trên nền tảng lưu trữ.
diataxis: reference
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-23
---


# Câu trả lời từ mô hình và Assistant

Các câu trả lời từ ứng dụng sử dụng phạm vi cố định theo yêu cầu và bằng chứng hiện có. Khi không thể tạo câu trả lời, Workspace vẫn có thể hiển thị các kết quả truy xuất mà người dùng được phép truy cập. Assistant tổng quát có thể trả lời trực tiếp một câu hỏi thông thường hoặc tìm kiếm trong kho tri thức hiện tại để đưa ra các thông tin nội bộ. Assistant sẽ từ chối trả lời khi thiếu bằng chứng nội bộ và chỉ trả về các ID trích dẫn do công cụ truy xuất cấp trong lượt xử lý đó.

Assistant sử dụng một vòng lặp LangGraph có giới hạn, một cửa sổ chứa các tin nhắn gần đây và một bản tóm tắt hội thoại ngắn gọn. Nội dung được tạo ra từ các nguồn khác đều kèm theo thông tin về nguồn gốc và được kiểm tra trước khi sử dụng. Mỗi cuộc hội thoại thuộc về một chủ sở hữu. Một tin nhắn có thể lưu giữ bản chụp trạng thái tại thời điểm được tạo, nhưng mỗi khi mở trích dẫn, hệ thống luôn kiểm tra quyền truy cập hiện tại.

Runtime chỉ gửi dữ liệu đến mô hình thông qua Model Gateway đã được kiểm toán. Các tác vụ tạo câu trả lời, embedding, xử lý hình ảnh (vision) và xếp hạng lại (reranking) đều có slot và quyết định xử lý độc lập. Cả tìm kiếm từ vựng lẫn truy xuất kết hợp đều yêu cầu chỉ mục embedding hiện tại phải đầy đủ. Nếu không thể tạo câu trả lời, chế độ `SEARCH_ONLY` vẫn có thể trả về các bằng chứng đã sẵn sàng mà người dùng được phép truy cập.

[Gateway và API](api.vi.md#model-gateway).