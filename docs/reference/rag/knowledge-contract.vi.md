---
title: Hợp đồng tri thức
description: Chính sách tri thức ứng dụng có phiên bản, ACL tài liệu và tiếp nhận tệp.
diataxis: reference
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Tri thức v1

`spec.knowledge` là tùy chọn và yêu cầu `version: 1` cùng `cap-ai`.
Khối `application` tùy chọn bật thư viện ứng dụng runtime và yêu cầu
`cap-process`. `allowedRoles` xác định giới hạn cho READ và `manageRoles`
xác định quyền MANAGE. Cả hai danh sách đều phải không rỗng, không trùng lặp
và chỉ dùng các vai trò do ứng dụng sở hữu. Khối `personalLibrary` tùy chọn
khai báo `enabled` và danh sách `allowedRoles` do ứng dụng sở hữu. Mỗi bản cài
đặt chỉ cho phép một Personal Library được bật. Một trong hai chính sách được
bật cho phép khai báo `tables: []` mà không cần lệnh hoặc workflow cho bảng.

Operator công bố chính sách cùng giao dịch registry của ứng dụng.
`core.apps.publication_generation` tăng khi chính sách ứng dụng có thay đổi
hiệu lực, bị gỡ bỏ hoặc được khai báo lại. Chính sách giống hệt hoặc chỉ đổi
thứ tự vai trò vẫn giữ nguyên hàng rào generation. Các cập nhật ứng dụng thất
bại giữ lại chính sách đang hoạt động. Xem
[ADR 0015](../../adr/0015-runtime-application-knowledge-policy.md).

Tài liệu ứng dụng đã đăng ký chỉ định `ROLE` hoặc `RESTRICTED` và một tập hợp
không rỗng các vai trò do ứng dụng sở hữu, nằm trong giới hạn của ứng dụng.
READ yêu cầu vai trò hiện tại phải có trong cả hai tập hợp. `RESTRICTED` cũng
yêu cầu quyền được cấp cho người dùng được nêu tên, tương ứng với access epoch
hiện tại của tài liệu và generation chính sách hiện tại của ứng dụng. Thay đổi
ACL tài liệu có hiệu lực sẽ xoay epoch. MANAGE cho phép tải lên, đăng ký và
quản trị tài liệu. Quy tắc READ giống nhau bất kể người dùng là người tải lên,
người quản lý hay người có vai trò nền tảng. Xem
[Phân quyền](authorization.md).

## Tiếp nhận tệp Core {#core-file-admission}

`core.files.read_policy` là bất biến và nhận `APP_ATTACHMENT` (mặc định),
`OWNER_ONLY` và `APP_KNOWLEDGE`. Core giữ lại ứng dụng gốc, người tải lên,
content hash và định danh object. Tài liệu ứng dụng tiếp tục gắn với ứng dụng
của chúng sau khi người tải lên rời đi.

Các endpoint tải lên dữ liệu cá nhân và ứng dụng nhận các trường multipart
`app_id` và `file`, với tệp PDF hoặc Markdown tối đa 20 MiB. Dịch vụ gán
`OWNER_ONLY` sau khi kiểm tra người gọi đủ điều kiện dùng Personal Library
đang hoạt động, hoặc gán `APP_KNOWLEDGE` sau khi kiểm tra quyền MANAGE hiện tại
của ứng dụng. Cả hai đều dùng vùng cách ly, quét mã độc và chỉ tiếp nhận tệp có
trạng thái CLEAN. Chỉ người tải lên đã được xác minh của ứng dụng và hiện có
MANAGE mới được truy vấn trạng thái quét tệp ứng dụng. Hasura tiếp tục phục vụ
trạng thái quét cá nhân đủ điều kiện. Các nhánh xử lý tệp của Hasura chỉ chấp
nhận hai chính sách hiện có. Command và quan hệ đính kèm loại trừ tệp
APP_KNOWLEDGE. File Service kiểm tra quyền READ hiện tại của tài liệu độc lập
với trạng thái tải lên và quét trước khi phát nội dung gốc APP_KNOWLEDGE.

Các route tệp được bảo vệ dùng xác minh token nghiêm ngặt và grant hiện tại
trong cơ sở dữ liệu. Lớp phủ Compose của AI có thể bật/tắt riêng việc tải lên
tệp cá nhân và ứng dụng.

[API tri thức](api.md) · [Chuyển đổi sang tri thức ứng dụng](../../tasks/administer/application-knowledge.md)
