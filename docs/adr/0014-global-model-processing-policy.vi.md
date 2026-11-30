---
title: Chính sách xử lý mô hình trên toàn hệ thống
description: Hai tùy chọn bật/tắt xử lý tri thức hosted áp dụng trên toàn bộ bản cài đặt, thay thế các phê duyệt xử lý có phạm vi cụ thể.
diataxis: explanation
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-29
---

# ADR 0014: Chính sách xử lý mô hình trên toàn hệ thống

**Trạng thái:** Đã chấp thuận

**Ngày:** 2026-11-29

Sau khi Platform Admin chủ động đăng ký và liên kết một mô hình hosted, người dùng được cấp quyền có thể gửi prompt đã được phân quyền mà không cần phê duyệt QUERY riêng. Hai giá trị boolean được lưu trữ bền vững thay thế ma trận xử lý dữ liệu theo từng truy vấn, từng ứng dụng, từng mục đích và từng phiên bản:

```yaml
allow_hosted_personal: false
allow_hosted_application: false
```

| Lớp dữ liệu | LOCAL | HOSTED (đang hoạt động, do admin lựa chọn) |
| --- | --- | --- |
| QUERY | Cho phép | Cho phép |
| PERSONAL | Cho phép | `allow_hosted_personal` |
| APPLICATION | Cho phép | `allow_hosted_application` |

Bảng này chỉ mô tả việc cho phép xử lý dữ liệu bằng mô hình. Quyền của actor hoặc job hiện tại, quyền READ còn hiệu lực đối với nguồn dữ liệu, trạng thái sẵn sàng và thông tin nguồn gốc, liên kết mô hình hợp lệ, bảo mật đích đến và cơ chế bảo vệ chống gửi lại thao tác vẫn phải được áp dụng. Payload chứa nhiều lớp dữ liệu phải đáp ứng điều kiện của tất cả các lớp được biểu diễn; lớp QUERY không bao giờ được phép ghi đè quyết định từ chối đối với một nguồn dữ liệu. Văn bản truy vấn có thể chứa thông tin nhạy cảm do người dùng nhập hoặc dán vào, vì vậy không được mặc định xem là dữ liệu công khai. Nội dung có nguồn gốc từ dữ liệu khác vẫn phải giữ nguyên thông tin nguồn gốc, bao gồm cả các truy vấn được tạo từ kết quả tìm kiếm và bộ nhớ hội thoại.

Cả hai cờ đều mặc định là `false` trên bản cài đặt mới và sau khi nâng cấp. Không có quy trình chuyển đổi giá trị `ALLOW` cũ thành quyền cho phép trên toàn hệ thống. Quyết định này chủ động loại bỏ các quy tắc từ chối QUERY và LOCAL cũ: deployment cần ngăn chặn prompt được gửi đến mô hình hosted phải vô hiệu hóa hoặc hủy liên kết các mô hình hosted trước khi thực hiện chuyển đổi đồng bộ. Cả bốn mục đích (LLM, EMBEDDING, VLM, RERANKER) đều sử dụng chung các thiết lập này cho mọi ứng dụng và tất cả phiên bản mô hình hosted hiện tại cũng như trong tương lai. Việc admin kích hoạt và liên kết một mô hình hosted chính là sự phê duyệt cho phép gửi prompt ra bên ngoài; giao diện người dùng phải thông báo rõ rằng các cờ cho phép xử lý dữ liệu tri thức đang bật sẽ áp dụng cho đích đến đó. Không có bản ghi phê duyệt bổ sung, công tắc bật/tắt, quy tắc riêng theo từng mục đích hoặc ngoại lệ theo từng ứng dụng.

Các thiết lập được lưu trong một bản ghi singleton có ràng buộc tại `cap_ai.processing_settings`, cho phép API và worker đọc nhưng chỉ API được phép ghi. Nếu thiếu bản ghi, hệ thống xem đây là lỗi cấu hình và phải từ chối theo cơ chế fail-closed: không cho phép xử lý tri thức hosted thay vì tự tạo giá trị thay thế. Endpoint `PATCH /api/cap/ai/admin/processing-settings` chấp nhận một hoặc cả hai giá trị boolean nghiêm ngặt, ghi lại giá trị cũ và mới với mã `SET_PROCESSING_SETTINGS`, sau đó trả về đối tượng đã được xác nhận. Cơ chế khóa mô hình độc quyền hiện có, khóa dùng chung trước khi gửi và hàng rào xác thực quyền cuối cùng ngăn một quyết định đã lỗi thời cấp quyền cho lần gửi dữ liệu tiếp theo.

Việc tạo embedding hosted cho một lớp dữ liệu không được phép sẽ phải chờ với mã `MODEL_PROCESSING_DENIED` theo hợp đồng lập chỉ mục có thể tiếp tục hiện có; khi bật cờ tương ứng, các tác vụ đủ điều kiện sẽ được tiếp tục thông qua dispatcher. Việc vô hiệu hóa xử lý tri thức hosted không xóa tài liệu, vector hoặc lịch sử; các tài liệu đã được lập chỉ mục vẫn phải tuân thủ những bước kiểm tra READ nội bộ và trạng thái sẵn sàng hiện hành. Những dữ liệu đã được gửi ra bên ngoài và hoàn tất trước đó không thể bị thu hồi.

Quyết định này thay thế các điều khoản về chính sách xử lý dữ liệu trong [ADR 0009](0009-native-rag-identity-and-source-boundaries.vi.md), [ADR 0011](0011-python-intelligence-runtime.vi.md) và [ADR 0012](0012-dynamic-provider-management.vi.md). Các quyết định trong những ADR đó về phân quyền nguồn dữ liệu, topology runtime, các biện pháp bảo vệ tầng truyền tải, mã hóa thông tin xác thực và sổ ghi nhận thao tác không thay đổi và vẫn tiếp tục được áp dụng. Xem [Phân quyền RAG](../reference/rag/authorization.vi.md) để biết các điều kiện kiểm tra hiện hành và [Quản trị mô hình](../guides/knowledge/models.vi.md) để biết quy trình dành cho người vận hành.