---
title: Câu trả lời từ model
description: Gateway trả lời tùy chọn, trích dẫn và quy tắc xử lý hosted.
diataxis: reference
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-11-30
---

# Câu trả lời từ model và Assistant

Câu trả lời ứng dụng dùng phạm vi được yêu cầu và bằng chứng hiện tại. Khi
không thể tạo câu trả lời, Workspace vẫn có thể hiển thị kết quả truy xuất mà
người dùng được phép xem. Assistant có thể trả lời câu hỏi tổng quát, yêu cầu
làm rõ hoặc sử dụng công cụ duy nhất `search_knowledge`. Mọi khẳng định nội bộ
phải có bằng chứng được cung cấp cho lượt tạo hiện tại; câu trả lời chỉ được
đưa vào trích dẫn từ chính bằng chứng đó.

Assistant chạy một vòng lặp LangGraph có giới hạn cho mỗi lượt. LLM cục bộ có
thể sử dụng tri thức. LLM hosted có thể sử dụng tri thức khi bật một trong hai
switch hosted knowledge, theo [chính sách xử lý](authorization.md#model-processing-policy)
cho từng payload. Khi cả hai switch đều tắt hoặc thiếu hàng chính sách,
Assistant chỉ gửi chỉ dẫn đáng tin cậy và câu hỏi gốc.

Một lần từ chối xử lý đã được xác định hoặc một lượt tìm kiếm hợp lệ nhưng
không có kết quả, kết hợp với phản hồi cuối hợp lệ từ model, có thể dẫn đến
một lượt tạo độc lập dưới operation key riêng. Lượt này chỉ nhận chỉ dẫn đáng
tin cậy và câu hỏi gốc; không có tool, lịch sử hội thoại, truy vấn đã viết lại
hoặc bằng chứng truy xuất. Lời gọi tool sai định dạng và trích dẫn không hợp lệ
dẫn đến việc từ chối trả lời. Nếu không rõ một lời gọi model đã được gửi hay
chưa, lượt đó kết thúc mà không gửi thêm lời gọi model.

Trong [giới hạn context làm việc](../../tasks/administer/ai-models.md#assistant-working-context),
Assistant dùng lại bản tóm tắt cuốn chiếu đã được cấp quyền và các lượt gần đây
đã hoàn tất. Mỗi lượt có thể nén một lần phần tiền tố cũ nhất trong các lượt đã
hoàn tất đủ điều kiện. Quá trình nén bắt đầu khi đạt 80% một trong hai giới hạn
đầu vào và nhắm đến 50% nếu khả thi. Lịch sử và bằng chứng được đóng gói theo
các đơn vị đầy đủ. Câu hỏi hiện tại và chỉ dẫn đáng tin cậy được giữ nguyên.
Nếu payload bắt buộc không thể vừa giới hạn, lượt trả `UNAVAILABLE` với
`MODEL_INPUT_TOO_LARGE`. Bản tóm tắt mất mát thông tin hỗ trợ các lượt tiếp
theo và giữ nguồn gốc của dữ liệu đầu vào. Assistant không có tool để truy hồi
các lượt nằm ngoài context làm việc. Xem
[bộ nhớ hội thoại](native-metadata.md#assistant-conversation-memory).

Runtime chỉ gửi dữ liệu model qua Model Gateway đã được kiểm toán. Tạo câu
trả lời, embedding, vision và reranking có slot và quyết định xử lý độc lập.
Cả truy xuất từ vựng và hybrid đều yêu cầu chỉ mục embedding hiện tại hoàn
chỉnh. Câu trả lời ứng dụng có phạm vi cố định có thể trả `SEARCH_ONLY` cùng
bằng chứng sẵn sàng mà người dùng được phép truy cập. Xem
[phản hồi lượt Assistant](../api/capability-routes.md#owner-conversations) và
[Model Gateway](api.md#model-gateway).
