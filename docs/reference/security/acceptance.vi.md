---
title: Các kịch bản nghiệm thu
description: Tám nhóm nghiệm thu bảo mật bắt buộc và các trường hợp xem xét bổ sung.
diataxis: reference
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-11-30
---

# Các kịch bản nghiệm thu

## Tám nhóm nghiệm thu bắt buộc {#eight-mandatory-acceptance-groups}

| ID | Kịch bản | Bằng chứng cần có khi triển khai |
| --- | --- | --- |
| S01 | Cô lập theo ứng dụng, phòng ban, chủ sở hữu và vai trò hiện tại | Các đường đi trực tiếp CRUD/relationships/nested/upsert/service phải tuân thủ phạm vi `own`/`department`/`organization` và ACL tài nguyên. Thử liên kết xuyên ứng dụng, phòng ban khác và chủ sở hữu khác; thu hồi membership DB khi JWT còn hiệu lực; thử vai trò mới được cấp trong DB nhưng token chưa làm mới role, actor bị vô hiệu hóa trong DB và authority không khả dụng. Vai trò thông thường không được tự gán scope đặc quyền, trạng thái hoặc phiên bản. Đường đi tệp gốc và Hasura phải được xác nhận độc lập |
| S02 | Khử trùng lặp OT | Gửi cùng `(app_id, device_id, event_dedup_key)` nhiều lần chỉ tạo một sự kiện và một tác động công việc cho mỗi workflow đã đăng ký |
| S03 | Tính idempotency của workflow/command | Thử lại cùng key/payload sau commit trả về kết quả trước đó; key trùng với payload khác bị từ chối; crash/thử lại một step không lặp tác động nghiệp vụ |
| S04 | Phiên bản cũ và đồng thời | Sửa nội dung qua CRUD tăng version chính xác một lần; phê duyệt bằng version cũ trả `409`; hai command đồng thời dùng cùng version thì chỉ một command thành công; lần thất bại không tạo audit/event mới |
| S05 | Trạng thái độc lập giữa các ứng dụng | Chuyển trạng thái một bản ghi không ghi đè trạng thái bản ghi của ứng dụng khác, kể cả khi cùng work item/nhân viên |
| S06 | Cách ly tệp | Tệp `QUARANTINED`/`INFECTED` bị chặn tải xuống, OCR và gửi; không thể tự ghi `CLEAN`; thay đổi nội dung cần tệp mới và quét lại |
| S07 | Đối soát dữ liệu xuất | Chạy lại batch không tăng tổng; batch lỗi chưa công bố không tham gia BI; cùng UUID nhưng khác loại thực thể/ứng dụng được phân biệt |
| S08 | Truy nguyên | Mỗi metric truy về đúng đầy đủ nguồn `(app_id, entity_type, entity_id, entity_version)`; kiểm tra cả tổng hợp nhiều bản ghi và phiên bản |

Chọn các bước kiểm tra theo phạm vi và ghi kết quả theo
[verification](../../contribute/verification.md). Mỗi bản phát hành ghi bằng
chứng cho từng nhóm trên revision và artifact được phát hành. S02, S07 và S08
cần dịch vụ cap-data, dự kiến ở v1.1.0 (#111); cho đến khi đó, bản phát hành
phải ghi rõ chúng chưa được triển khai thay vì đánh dấu PASS. S06 hiện chưa có
đường OCR để kiểm tra.

## Các trường hợp xem xét bổ sung {#additional-review-cases}

Kiểm tra lựa chọn role chỉ nằm trong các quyền đã xác thực, yêu cầu/cache UI cũ
bị loại khi ngữ cảnh thay đổi, và capability bị tắt vẫn không khả dụng với
client cũ. Tệp đính kèm không có OCR; OCR của thư viện cá nhân trong cap-ai chỉ
đọc tệp sạch do chủ sở hữu đăng ký. RAG kiểm tra quyền nguồn và trích dẫn. Với
audit, kiểm thử ghi nối tiếp đồng thời và phát hiện chỉnh sửa lịch sử đã
checkpoint. Mỗi phát hiện cần nêu vị trí, kịch bản tái hiện, ảnh hưởng và hướng
khắc phục.

Nguồn tham khảo về Hasura: [row permissions](https://hasura.io/docs/2.0/auth/authorization/permissions/row-level-permissions/),
[lỗi HTTP GraphQL](https://hasura.io/docs/2.0/deployment/graphql-engine-flags/reference/#preserve-401-errors).
Khi phiên bản triển khai thay đổi, hãy xem tài liệu của đúng phiên bản đó.

### Xác nhận nguồn riêng tư gốc {#native-private-source-qualification}

Kiểm tra unit/SQL ở tầng nền tảng nguồn không chứng minh thư viện riêng tư sẵn
sàng phát hành. Chạy `scripts/test-rag.sh source` với PostgreSQL 17, Hasura,
File Service, S3 riêng tư và scanner dùng một lần. Các biến môi trường bắt buộc:
`TEST_DATABASE_URL`, `RAG_TEST_HASURA_URL`,
`RAG_TEST_HASURA_ADMIN_SECRET`, `RAG_TEST_FILE_API_URL`,
`RAG_TEST_AI_API_URL`, `RAG_TEST_S3_ENDPOINT`, `RAG_TEST_S3_BUCKET`,
`RAG_TEST_OIDC_TOKEN_A`, `RAG_TEST_OIDC_TOKEN_B` và
`RAG_TEST_OIDC_TOKEN_ADMIN`. Trên Compose stack, để các biến này chưa được đặt
và chuẩn bị stack theo [các script kiểm thử stack](../../contribute/verification.md#stack-test-scripts).

Bản cài đặt phải có thư viện cá nhân knowledge-v1 ở trạng thái Ready; chỉ bật
cờ tải lên riêng tư trong lúc xác nhận điều kiện. Dùng các danh tính dùng một
lần; runner tạo membership và thu hồi/khôi phục acting role. App probe cần
thư viện procurement Ready và bật runtime uploads trên stack dùng một lần.
Token và DSN phải nằm trong môi trường, không được in ra. Probe subscription
session cũ cần Python websocket-client. Thiếu điều kiện tiên quyết thì kết quả
là `NOT_RUN` với mã thoát khác 0, không bao giờ là `PASS`. Cổng này không bật
hosted model.

R01/R02/R04/R13 cần tải lên cùng byte bởi A/B với file ID khác nhau; từ chối
quyền đọc tệp gốc và metadata của chủ sở hữu/admin khác; chính sách riêng tư
bất biến; kiểm tra CLEAN/hash; từ chối nguồn nhiễm; từ chối truy cập ẩn danh
đến object trong bucket; và thu hồi quyền bằng cùng JWT khi subscription
metadata đã mở. Thu hồi trước bước kiểm tra tệp cuối sẽ chặn byte, nhưng không
thể thu hồi byte đã gửi. App probe kiểm tra grants bị giới hạn, tệp gốc chính
xác, người tải rời ứng dụng, ứng dụng bị rút quyền và soft delete. Probe kiểm
tra Hasura metadata cùng mutation tệp đính kèm thông thường dưới requester role
của người tải lên. Xác minh service identity hiện tại và các kiểm soát tệp
Core. Xem [Thư viện cá nhân](../../tasks/use/library-and-assistant.md).

### Bằng chứng runtime AI {#ai-runtime-evidence}

Chạy `make test-ai` với PostgreSQL dùng một lần và PGMQ runner. Kiểm tra quyền
hiện tại của owner và role, nguồn bị thu hồi/rút quyền, worker recovery, OCR và
việc từ chối hosted trước mọi lời gọi provider. Ghi riêng smoke test thực với
File Service và upload của ứng dụng, không gộp với test dùng fixture. Xem
[Verification](../../contribute/verification.md).
