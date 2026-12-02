---
title: Chính sách tri thức ứng dụng runtime
description: Thay thế nguồn tri thức đóng gói bằng nội dung tải lên runtime do ứng dụng sở hữu và hàng rào chính sách ứng dụng đơn điệu.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# ADR 0015: Chính sách tri thức ứng dụng runtime

- **Trạng thái:** Đã chấp thuận
- **Ngày:** 2026-11-30
- **Thay thế:** chỉ các quyết định về nguồn package trong
  [ADR 0009](0009-native-rag-identity-and-source-boundaries.md). Các quyết
  định về danh tính, thẩm quyền nguồn và bảo mật khác của ADR 0009 vẫn được
  giữ nguyên, cũng như
  [ADR 0011](0011-python-intelligence-runtime.md) và
  [ADR 0014](0014-global-model-processing-policy.md).

## Bối cảnh {#context}

Package Knowledge gắn manifest với đường dẫn tài liệu, artifact publication
và dispatcher chuyên biệt. Chủ sở hữu đã chọn Application Knowledge được quản
lý runtime, dùng Core File Service hiện có cùng runtime Advanced RAG V2 và
Assistant hiện có. Personal Library giữ nguyên hợp đồng chỉ chủ sở hữu.

## Quyết định {#decision}

Khai báo `knowledge.version: 1` có thể chứa khối `application`:

```yaml
knowledge:
  version: 1
  application:
    allowedRoles: [role_procurement_requester, role_procurement_finance]
    manageRoles: [role_procurement_manager]
```

Việc có `application` đồng nghĩa bật Application Knowledge; không có switch
bật riêng. Cả hai danh sách phải không rỗng, không trùng lặp và chỉ gồm vai trò
do ứng dụng khai báo sở hữu. `allowedRoles` là giới hạn READ, không phải grant
cho phép đọc mọi tài liệu. `manageRoles` cấp riêng quyền quản trị tài liệu,
bao gồm thay đổi quyền truy cập trong giới hạn đó, nhưng không cấp READ nội
dung. Phải khai báo và bật `cap-process` cùng `cap-ai` để dùng luồng dựa trên
tệp. Chính sách không có hoặc không hợp lệ sẽ từ chối truy cập; ứng dụng hoặc
capability bị tắt cũng bị từ chối ngay lập tức. Quy tắc khai báo Personal
Library không thay đổi.

Tài liệu ứng dụng tham chiếu các hàng `core.files` bất biến với chính sách
đọc mới `APP_KNOWLEDGE`. Ràng buộc CHECK của `read_policy` chấp nhận chính
sách mới. Ràng buộc CHECK MIME độc lập cho phép Markdown với APP_KNOWLEDGE
bên cạnh OWNER_ONLY. Các cột, giá trị mặc định, khóa ngoại, index và trigger
bất biến giữ nguyên định nghĩa. APP_KNOWLEDGE không phải grant phân quyền và
vẫn yêu cầu READ tài liệu trực tiếp trên route tải xuống được bảo vệ. Hasura
và các đường dẫn attachment loại trừ chính sách này. Tải lên yêu cầu quyền
MANAGE hiện tại trong ứng dụng Ready; đăng ký cũng yêu cầu người tải lên hiện
có MANAGE và tệp ở trạng thái CLEAN. Quyền sở hữu tài liệu thuộc ứng dụng, vì
vậy nội dung vẫn còn khi người tải lên rời đi.

`core.apps.publication_generation` tiếp tục là hàng rào đơn điệu cho chính
sách ứng dụng. Giá trị này tăng khi chính sách `application` có thay đổi hiệu
lực, kể cả khi gỡ bỏ rồi khai báo lại; không tăng với chính sách giống hệt
hoặc chỉ thay đổi thứ tự vai trò. Một lần apply thất bại giữ nguyên hàng và
hàng rào trước đó. Hàng rào này không phải generation publication tài liệu và
không còn phát sự kiện package.

`knowledge.sources`, `knowledge.grantPolicies`, staging artifact package,
Go knowledge dispatcher và cơ chế truyền tải reconcile package bị loại bỏ.
Không có đường ingestion tương thích: thay thế bằng cách xóa, sau đó tải lên
và đăng ký tài liệu mới. Một AI migration tiến về phía trước thay các predicate
package đứng sau các contract `source_current`, `source_access` và
`grant_eligible`, đồng thời bổ sung biểu diễn ACL tài liệu runtime; các
migration đã gộp không bị viết lại.

## Hệ quả {#consequences}

- Tài liệu runtime dùng các luồng File Service, quét object storage, đăng ký
  AI, job, Advanced RAG V2 và Assistant hiện có.
- READ và MANAGE vẫn độc lập; grant `RESTRICTED` cho người dùng được nêu tên
  được ràng buộc bởi access epoch của tài liệu và generation chính sách ứng
  dụng.
- Các hàng phát triển dựa trên package cần được dọn dẹp theo phạm vi rõ ràng
  trước khi schema bỏ định danh package; dữ liệu cá nhân và nghiệp vụ không bị
  ảnh hưởng.
- Reconcile ứng dụng chung, transaction registry, workflow outbox và AI job
  dispatch độc lập với nhau và vẫn được giữ lại.
- Xem [Phân quyền RAG](../reference/rag/authorization.md) để biết các
  predicate hiện tại và contract tri thức runtime.
