---
title: Vòng đời Manifest
description: Quá trình cài đặt, nâng cấp, các bản ghi trong registry và những thành phần sử dụng tại thời điểm thực thi.
diataxis: reference
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-11-30
---


# Vòng đời Manifest

## Cài đặt và registry {#installation-and-registry}

Việc cài đặt một ứng dụng sẽ ghi các dữ liệu sau trong một transaction duy nhất, sau khi DDL và metadata của Hasura được áp dụng thành công: bản ghi `core.apps` (trạng thái `Ready`), các vai trò trong `core.roles` và capability trong `core.app_capabilities`. Mỗi lần thử cài đặt hoặc nâng cấp được ghi vào `core.app_deployments`. Nếu nâng cấp thất bại, phiên bản trước vẫn ở trạng thái `Ready` và lỗi được ghi vào `last_error`; nếu lần cài đặt đầu tiên thất bại, bản ghi ở trạng thái `Failed`. Trước khi thực hiện bất kỳ thay đổi nào, Operator từ chối ứng dụng khai báo vai trò thuộc ứng dụng khác, capability hoặc nền tảng, hoặc khai báo capability chưa được bật. Tối đa một ứng dụng ở trạng thái `Ready` được phép bật thư viện cá nhân.

Khi gỡ cài đặt, Operator đánh dấu bản ghi là `Removed`, xóa quyền Hasura, ngừng sử dụng tri thức được đóng gói cùng ứng dụng và giải phóng capability. Các bảng domain, dữ liệu, vai trò trong `core.roles` và việc gán vai trò trong `core.user_roles` vẫn được giữ lại.

Khi cài đặt hoặc nâng cấp mà manifest không còn khai báo một vai trò, Operator xóa vai trò đó khỏi `core.roles`; khóa ngoại xóa mọi phân công của vai trò khỏi `core.user_roles` trong cùng transaction.

Một bản nâng cấp có thể thêm bảng, cột nullable hoặc trạng thái; đồng thời có thể thêm các cột hệ thống cần thiết cho khai báo mới nếu chúng có giá trị mặc định (ví dụ `status` khi bảng có thêm state machine). Bảng không còn được khai báo sẽ mất quyền Hasura nhưng vẫn giữ các hàng. Nâng cấp bị từ chối nếu thay đổi kiểu dữ liệu hoặc tính nullable, thêm cột bắt buộc mới, bỏ cột khỏi khai báo hoặc xóa trạng thái đang được bản ghi sử dụng; phiên bản trước tiếp tục phục vụ. [Nâng cấp ứng dụng](../../tasks/develop/upgrade-an-application.md) hướng dẫn thực hiện nâng cấp an toàn. Capability service từ chối bản ghi `core.apps` có cấu trúc một bảng duy nhất tồn tại trước ADR 0008 cho đến khi cài đặt lại ứng dụng.

## Các thành phần sử dụng {#consumers}

cap-process đọc các bản ghi ở trạng thái `Ready` trong `core.apps` mà tất cả chức năng của ứng dụng đều đã được bật ([các quy tắc tại thời điểm thực thi](../runtime-rules.md#rules-the-services-enforce)). Một lệnh được thực thi trên bảng khai báo lệnh đó và chỉ được chấp nhận đối với bản ghi mà vai trò đang thực hiện có quyền đọc theo phạm vi `select` và bộ lọc bản ghi của bảng đó; đồng thời, vai trò thực hiện được ghi nhận trong bản ghi kiểm toán và sự kiện ([các hợp đồng](../runtime-rules.md#identity-roles-and-commands)).
