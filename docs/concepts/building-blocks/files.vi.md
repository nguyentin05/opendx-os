---
title: File
description: Cách file được tải lên, quét, đính kèm vào bản ghi và phục vụ theo quyền của bản ghi.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# File

File được đưa vào nền tảng ở trạng thái không tin cậy. `cap-process` lưu file
trong private object storage ở trạng thái `QUARANTINED`, quét file bằng ClamAV
ở chế độ nền và chỉ phục vụ file khi trạng thái là `CLEAN` và người gọi được
phép đọc. Một ứng dụng không bao giờ lưu byte của file trong bảng riêng của
ứng dụng: một cột miền chỉ giữ file id, còn nền tảng quyết định ai có thể đính
kèm, sử dụng và tải xuống file.

## Vòng đời {#lifecycle}

```mermaid
stateDiagram-v2
    [*] --> QUARANTINED: upload (stored, hashed)
    QUARANTINED --> QUARANTINED: scanner error, retry with backoff
    QUARANTINED --> CLEAN: ClamAV reports OK
    QUARANTINED --> INFECTED: ClamAV reports a signature
    CLEAN --> [*]
    INFECTED --> [*]
```

1. **Tải lên.** `POST /api/cap/process/files/upload` nhận một multipart form
   với `app_id` và `file`. Người gọi phải giữ một vai trò trong ứng dụng đó.
   Content type được phát hiện từ byte, không từ tên file: attachment có thể
   là PDF, PNG hoặc JPEG, tối đa 20 MiB. cap-process ghi object vào
   `<app_id>/<file_id>` trong bucket và ghi SHA-256 hash, kích thước, loại và
   người tải lên trong dòng `core.files` với `scan_status = QUARANTINED`. Nếu
   ghi dòng thất bại, cap-process xóa object.
2. **Quét.** Mỗi giây, cap-process claim tối đa 50 file quarantined đến hạn.
   Dịch vụ đọc lại từng object, kiểm tra hash và stream file đến ClamAV. Chỉ
   câu trả lời sạch hoặc nhiễm rõ ràng mới thay đổi trạng thái, và chỉ khi dòng
   vẫn khớp với nội dung đã được claim. Lỗi scanner để file ở trạng thái
   quarantined và thử lại sau, với khoảng chờ lên đến khoảng bốn phút giữa các
   lần thử.
3. **Đính kèm.** Client lưu file id trong cột attachment đã khai báo, chẳng hạn
   `quote_file_id`. Một trigger cơ sở dữ liệu chỉ chấp nhận file thuộc cùng
   ứng dụng mà người đang thực hiện đã tải lên, nên không ai có thể đính kèm
   file của người khác rồi đọc file đó qua bản ghi của chính mình.
4. **Sử dụng.** cap-process từ chối lệnh được liệt kê trong
   `requireCleanOnCommands` của cột với `422` trừ khi file đính kèm ở trạng thái
   `CLEAN`.
5. **Tải xuống.** `GET /api/cap/process/files/{file_id}` phục vụ byte cho
   người tải lên, hoặc cho người gọi có vai trò có thể đọc bản ghi giữ file
   trong cột attachment hiển thị với vai trò đó. File phải ở trạng thái `CLEAN`.
   cap-process kiểm tra hash lần nữa và kiểm tra quyền truy cập lần thứ hai
   sau khi đọc object, nên việc thu hồi quyền trong lúc tải xuống vẫn được
   thực thi.

Danh tính và metadata nội dung của `core.files` (id, application, object key,
name, hash, type, size, uploader) là bất biến. Thay một file bằng cách tải lên
file mới, thao tác này tạo id mới và lượt quét riêng.

## Ví dụ: báo giá của nhà cung cấp {#example-the-vendor-quote}

Requester tải lên PDF báo giá của nhà cung cấp và đặt id của file trong
`quote_file_id` trên bản nháp yêu cầu. Mọi vai trò procurement có thể đọc
`file_name` và `scan_status` của báo giá qua `sharedAccess` trên `core.files`.
Nếu requester nhấn **Submit** trước khi quét kết thúc, cap-process từ chối
`submit` với `422`; một lát sau lệnh sẽ thành công. Manager của phòng ban
mở yêu cầu và tải xuống báo giá: họ không tải lên file, nhưng vai trò của họ
có thể đọc yêu cầu và cột `quote_file_id`. Manager ở phòng ban khác nhận
`404`, như thể file không tồn tại. `approve` và `approve_budget` kiểm tra lại
rằng báo giá vẫn ở trạng thái `CLEAN`.

## File Thư viện cá nhân {#personal-library-files}

Thư viện cá nhân sử dụng cùng kho lưu trữ nhưng có chính sách đọc khác.
`RAG_PRIVATE_UPLOAD_ENABLED` bật
`POST /api/cap/process/files/private/upload`, endpoint nhận PDF hoặc Markdown
UTF-8 cho một ứng dụng bật thư viện cá nhân. File này ở trạng thái
`OWNER_ONLY`: chỉ người tải lên mới có thể tải xuống. Worker cap-ai đọc file
qua một internal listener riêng, không qua gateway, và chỉ với một delegation
ngắn hạn dành cho chính file sạch và hash đó.
[Nguồn tri thức](../intelligence/knowledge-sources.md) giải thích phần còn lại.

## Những bảo đảm bạn nhận được {#what-guarantees-you-get}

- Không file nào được phục vụ, hoặc được lệnh yêu cầu sạch chấp nhận, trước
  khi ClamAV báo file sạch.
- Byte được phục vụ chính là byte đã được quét: hash ghi khi tải lên được kiểm
  tra trước khi quét và trong mỗi lần tải xuống.
- File chỉ có thể đọc được bởi người tải lên hoặc qua một bản ghi mà người gọi
  có thể đọc ngay lúc đó; một lần từ chối có dạng giống như file không tồn tại.
- Chỉ người tải lên mới có thể đính kèm file vào bản ghi.

## Giới hạn {#limits}

- Attachment giới hạn ở PDF, PNG và JPEG tối đa 20 MiB; không có preview,
  conversion hoặc OCR trên đường đính kèm.
- File ở trạng thái quarantined trong suốt thời gian ClamAV không thể truy cập;
  không có timeout đánh dấu file thất bại.
- Nền tảng không xóa file: các object bị nhiễm và object không đính kèm vẫn
  nằm trong storage, không thể đọc qua API. Chưa có chính sách lưu giữ.
- Một cột attachment chỉ giữ một file id.

## Liên quan {#related}

- [File, OT và BI](../../reference/data-contracts/files-ot-bi.md#files)
- [Route capability](../../reference/api/capability-routes.md)
- [Attachment trong schema manifest](../../reference/manifest/schema.md#tables)
- [Yêu cầu](../../tasks/use/requests.md#attach-the-quote)
- [Lệnh và trạng thái](commands-and-states.md)
- [Mô hình bảo mật](../security/index.md),
  [Phân quyền](../security/authorization.md) và [Audit](../security/audit.md)
