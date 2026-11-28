---
title: Những sai lầm thiết kế cần nhận biết
description: Các sai lầm thiết kế thường gặp và cách phòng tránh.
diataxis: explanation
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-23
---


# Những sai lầm thiết kế cần nhận biết

Đọc nội dung này khi rà soát thiết kế hoặc khi một phương án triển khai có nguy cơ phá vỡ một bất biến. Đây là tài liệu giải thích và dẫn đến nguồn quy định chuẩn, không phải bản sao của toàn bộ tập hợp quy tắc.

| Triệu chứng | Hệ quả | Nguồn quy định cần áp dụng |
| --- | --- | --- |
| Một bảng `shared.tasks` chứa các cột và trạng thái của mọi ứng dụng | Vòng đời trạng thái và schema bị ràng buộc chặt chẽ giữa các ứng dụng | [Các thực thể dùng chung](../reference/data-contracts/shared-tables.vi.md) |
| Chỉ khóa `UPDATE status` hoặc chỉ thiết lập SQL DEFAULT | Thao tác insert/upsert có thể đưa bản ghi vào trạng thái không hợp lệ | [Ma trận ghi dữ liệu](../reference/data-contracts/writes-and-versions.vi.md) |
| Chỉ có Command API mới tăng version | Việc chỉnh sửa nội dung thông qua CRUD khiến một yêu cầu phê duyệt cũ vẫn còn hiệu lực | [Version và command](../reference/data-contracts/writes-and-versions.vi.md) |
| Chỉ sử dụng ID làm FK, đồng thời chỉ lọc theo ứng dụng hoặc phòng ban trên bản ghi gốc | Một bản ghi có thể tham chiếu đến tài nguyên thuộc ứng dụng hoặc phòng ban khác | [Định danh và FK](../reference/data-contracts/identity-and-roles.vi.md) |
| Sử dụng PostgreSQL GRANT hoặc một nút trên giao diện làm cơ chế phân quyền Hasura duy nhất | Quyền truy cập tại thời điểm thực thi không được áp dụng trên đúng đường truy cập | [Quyền ghi và đọc](../reference/data-contracts/writes-and-versions.vi.md) |
| Cập nhật DB rồi gọi Kestra một lần qua HTTP | Các tác động có thể bị mất hoặc thực hiện trùng lặp khi xảy ra sự cố hoặc thử lại | [Version, kiểm toán và thử lại](../reference/data-contracts/writes-and-versions.vi.md) |
| Chỉ sử dụng `entity_id` để khử trùng lặp dữ liệu xuất | Các ứng dụng hoặc loại thực thể khác nhau có thể bị gộp nhầm, hoặc thông tin truy vết nguồn gốc bị mất | [Tệp, OT và BI](../reference/data-contracts/files-ot-bi.vi.md) |
| Quét tệp rồi cho phép ghi đè đối tượng đã được xác nhận là sạch | Nội dung được sử dụng khác với nội dung đã được quét | [Tệp, OT và BI](../reference/data-contracts/files-ot-bi.vi.md) |
| Cho phép giao diện người dùng chuyển sang bất kỳ vai trò nào để trình diễn | Client tự nâng quyền truy cập của người dùng | [Bảo mật](../reference/security/index.vi.md) |
| Một capability hard-code một ứng dụng cụ thể, hoặc quá trình bootstrap chứa DDL của ứng dụng | Việc thêm ứng dụng đòi hỏi phải chỉnh sửa hạ tầng hoặc Core | [Ranh giới kiến trúc](index.vi.md#ranh-giới-kiến-trúc) |
| Chuỗi liên kết bằng mã băm không được khóa, trong khi checkpoint chỉ được lưu trong cùng DB | Chuỗi có thể bị phân nhánh hoặc việc viết lại lịch sử đã được neo không bị phát hiện | [Kiểm toán](../reference/data-contracts/writes-and-versions.vi.md) |
| Chèn cùng một phần header vào mọi định dạng | JSON, frontmatter hoặc shebang trở nên không hợp lệ | [Quy tắc chuẩn hóa mã nguồn](../contribute/source-hygiene.vi.md) |
| Xem checklist như một cơ chế tự động hóa, hoặc xem một bài kiểm thử chưa chạy là đã đạt | Báo cáo không phản ánh đúng bằng chứng xác minh | [Xác minh](../contribute/verification.vi.md) |
