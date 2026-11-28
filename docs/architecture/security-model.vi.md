---
title: Mô hình bảo mật
description: Định danh từ Keycloak, phân quyền từ nền tảng, phạm vi truy cập và hoạt động kiểm toán.
diataxis: explanation
audience: [security-reviewer, platform-developer]
status: active
owner: platform
last_reviewed: 2026-11-23
---

# Mô hình bảo mật

OpenDX-OS tách biệt cơ chế xác thực danh tính và cơ chế phân quyền. Keycloak xác thực danh tính; nền tảng quyết định danh tính đó được phép thực hiện những thao tác nào trong từng yêu cầu.

## Định danh

Keycloak cấp các token OIDC. Token chỉ chứa thông tin định danh (`sub`, email, name, audience) và không bao giờ tự tạo ra quyền truy cập. Người dùng được tạo bản ghi trong `core.users` khi gửi yêu cầu lần đầu; đây là bản sao một chiều, chỉ được ghi bởi `dxos-authz`, và tài khoản được đánh dấu `DISABLED` tại đây sẽ bị từ chối. Việc đồng bộ các tài khoản bị vô hiệu hóa hoặc bị xóa trong Keycloak cần có chức năng đồng bộ tài khoản (#23), hiện chưa được triển khai.

## Phân quyền

Bên gọi chỉ định vai trò mà họ sử dụng để thực thi thông qua `X-Hasura-Role`. Vai trò chỉ được chấp nhận khi `core.user_roles` cấp quyền cho vai trò đó tại thời điểm nhận yêu cầu. Một vai trò được nêu trong header, token claim hoặc request body chỉ là một yêu cầu, không đồng nghĩa với việc quyền đó đã được cấp ([ADR 0007](../adr/0007-keycloak-authenticates-platform-authorizes.md)).

Các operator của nền tảng cấp và thu hồi vai trò thông qua `dxos-authz`; mỗi thay đổi đều được ghi nhận kiểm toán trong chuỗi `core`. Hasura thực thi quyền theo từng bảng, thao tác, vai trò, hàng và cột. Lệnh PostgreSQL `GRANT` không thể thay thế metadata Hasura.

## Phạm vi truy cập

Mỗi bản cài đặt chỉ phục vụ một tổ chức. Cơ chế cô lập được áp dụng theo từng ứng dụng và, khi cap-hr được bật, theo từng phòng ban. Mỗi vai trò khai báo một phạm vi truy cập cho từng thao tác:

| Phạm vi | Quyền truy cập |
| --- | --- |
| `own` | Các bản ghi do chính bên gọi tạo |
| `department` | Các bản ghi thuộc phòng ban của bên gọi trong `cap_hr.staff`; yêu cầu phải bật cap-hr |
| `organization` | Các bản ghi trên toàn tổ chức |

`recordFilter` là bộ lọc tùy chọn dùng để thu hẹp phạm vi truy cập. Server tự động gán giá trị cho `created_by` và `org_unit_id`; client không thể thiết lập hoặc thay đổi các trường này. Xem [Định danh, vai trò và phạm vi truy cập](../reference/data-contracts/identity-and-roles.vi.md).

## Tính toàn vẹn

Các thao tác chuyển đổi trạng thái, kiểm tra phiên bản, ghi hàng kiểm toán, phát sinh sự kiện và tạo biên nhận idempotency được commit nguyên tử trong cùng một transaction. Nếu `expected_version` đã cũ, hệ thống trả về `409` mà không ghi trạng thái, dữ liệu kiểm toán hoặc sự kiện. Các chuỗi kiểm toán được tuần tự hóa theo từng ứng dụng. Việc neo các chuỗi này bằng những checkpoint đã ký và được lưu trữ bên ngoài PostgreSQL là yêu cầu bắt buộc nhưng hiện chưa được triển khai; do đó, các chuỗi kiểm toán vẫn chưa có khả năng chống lại việc bị viết lại bởi người dùng có quyền superuser của cơ sở dữ liệu.

Các thuộc tính bảo mật bắt buộc và kịch bản nghiệm thu được trình bày trong [Bảo mật và tiêu chí nghiệm thu](../reference/security/index.vi.md).