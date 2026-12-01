---
title: Những sai lầm thiết kế cần nhận ra
description: Những sai lầm thiết kế thường gặp và cách tránh chúng.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Những sai lầm thiết kế cần nhận ra

Dùng bảng này khi bạn rà soát một thay đổi hoặc khi cách tiếp cận triển khai có
thể phá vỡ một bất biến. Mỗi dòng chỉ đến nguồn thông tin có thẩm quyền thay vì
sao chép lại tập quy tắc.

| Triệu chứng | Hậu quả | Nguồn cần áp dụng |
| --- | --- | --- |
| Một bảng `shared.tasks` chứa mọi cột và trạng thái của từng ứng dụng | Vòng đời trạng thái và schema bị ghép cặp trên nhiều ứng dụng | [Các thực thể dùng chung](../../reference/data-contracts/shared-tables.md) |
| Chỉ khóa `UPDATE status` hoặc chỉ đặt `SQL DEFAULT` | Một insert hoặc upsert có thể đưa bản ghi vào trạng thái không hợp lệ | [Ma trận ghi](../../reference/data-contracts/writes-and-versions.md) |
| Chỉ Command API tăng version | Chỉnh sửa nội dung qua CRUD làm yêu cầu phê duyệt cũ vẫn còn hiệu lực | [Phiên bản và command](../../reference/data-contracts/writes-and-versions.md) |
| FK chỉ theo ID, chỉ lọc application hoặc department trên bản ghi gốc | Một bản ghi có thể tham chiếu tài nguyên của ứng dụng hoặc department khác | [Danh tính và FK](../../reference/data-contracts/identity-and-roles.md) |
| Dùng PostgreSQL `GRANT` hoặc nút UI như toàn bộ cơ chế phân quyền của Hasura | Quyền runtime không được thực thi trên đúng access path | [Quyền ghi và đọc](../../reference/data-contracts/writes-and-versions.md) |
| Cập nhật cơ sở dữ liệu rồi gọi Kestra một lần qua HTTP | Effect bị mất hoặc bị nhân bản khi xảy ra crash hoặc retry | [Phiên bản, kiểm tra và retry](../../reference/data-contracts/writes-and-versions.md) |
| Chỉ dùng `entity_id` để khử trùng export | Gộp nhầm ứng dụng hoặc entity type, hoặc làm mất lineage | [Tệp, OT và BI](../../reference/data-contracts/files-ot-bi.md) |
| Quét tệp rồi cho phép object sạch bị ghi đè | Nội dung được sử dụng khác với nội dung đã quét | [Tệp, OT và BI](../../reference/data-contracts/files-ot-bi.md) |
| Để UI chuyển sang bất kỳ role nào cho mục đích demo | Client tự nâng quyền của người dùng | [Bảo mật](../../reference/security/index.md) |
| Một năng lực hard-code một ứng dụng, hoặc bootstrap chứa app DDL | Thêm ứng dụng yêu cầu chỉnh sửa hạ tầng hoặc Core | [Ranh giới kiến trúc](../architecture/index.md#architecture-boundaries) |
| Hash-chain không khóa, với checkpoint chỉ lưu trong cùng cơ sở dữ liệu | Chain phân nhánh, hoặc việc ghi lại lịch sử đã neo không bị phát hiện | [Kiểm tra audit](../../reference/data-contracts/writes-and-versions.md) |
| Chèn cùng header vào mọi định dạng | JSON, front matter hoặc dòng shebang trở nên không hợp lệ | [Vệ sinh mã nguồn](../../contribute/source-hygiene.md) |
| Xem checklist là automation, hoặc xem test chưa chạy là đã vượt qua | Báo cáo không phản ánh bằng chứng | [Kiểm chứng](../../contribute/verification.md) |
