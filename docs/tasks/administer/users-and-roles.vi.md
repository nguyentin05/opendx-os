---
title: Người dùng và vai trò
description: Tạo tài khoản trong Keycloak, cấp vai trò và xếp mọi người vào phòng ban.
diataxis: how-to
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-12-02
---

# Người dùng và vai trò

Mục tiêu: cấp cho một người tài khoản, các vai trò cần thiết và phòng ban.

Tài khoản và quyền đến từ hai nơi. Để tìm hiểu cách nền tảng đồng bộ tài khoản
Keycloak, xem [Danh tính](../../concepts/security/identity.md).

- **Keycloak** (hoặc thư mục mà Keycloak liên kết) quản lý tài khoản: email,
  mật khẩu, tên hiển thị và trạng thái bật/tắt tài khoản.
- **Nền tảng** quản lý vai trò và phòng ban: ai được hoạt động dưới vai trò
  nào, và ai làm việc tại phòng ban nào.

Nền tảng không tạo tài khoản. Điều hành viên cấp vai trò cho tài khoản đã tồn
tại trong Keycloak hoặc được thư mục người dùng báo về.

## Trước khi bắt đầu {#before-you-begin}

- **Vai trò nền tảng.** Bạn cần `role_operator`. Các trang này cũng gọi người
  giữ vai trò đó là *điều hành viên nền tảng*. Trong bản cài đặt mới,
  `BOOTSTRAP_OPERATOR_EMAIL` trong `.env` chỉ định tài khoản nhận vai trò này
  khi đăng nhập lần đầu, nhưng chỉ khi chưa ai có vai trò đó và email tài
  khoản đã được xác minh (xem *Điều hành viên nền tảng đầu tiên* trong
  [Cài đặt](../../get-started/installation.md)). Nếu bạn không phải người dùng
  đó, hãy nhờ điều hành viên nền tảng hiện có cấp vai trò cho bạn.
- **Quản trị viên Keycloak.** Để tạo tài khoản, bạn cần thông tin đăng nhập
  quản trị viên Keycloak: `KEYCLOAK_ADMIN` và `KEYCLOAK_ADMIN_PASSWORD` trong
  `.env` nếu dùng Compose, hoặc trong secret `dxos-secrets` trên Kubernetes
  ([Cấu hình](../../reference/configuration.md)).

Sidebar Workspace có các màn hình quản trị sau:

| Màn hình | Ai thấy | Dùng để |
| --- | --- | --- |
| **Người dùng & quyền** (`/people`) | `role_operator` | Tìm tài khoản, cấp hoặc thu hồi vai trò |
| **Quản trị AI** (`/ai-management`) | `role_operator` | Cấu hình model ([Model AI](ai-models.md)) |
| **Tổ chức** (`/organization`) | `role_hr_admin`, vai trò quản trị cap-hr | Quản lý phòng ban và xếp người vào phòng ban |

Điều hành viên không có `role_hr_admin` sẽ không thấy **Tổ chức**. Để quản lý
cả phòng ban, hãy cấp cho mình `role_hr_admin`.

## Tạo tài khoản {#create-an-account}

1. Mở trang quản trị Keycloak và đăng nhập vào realm `master` bằng tài khoản
   quản trị viên Keycloak. Với Compose, trang này ở
   <http://localhost:8085/admin>. Trên Kubernetes, trang không public; dùng
   `kubectl -n dxos port-forward svc/keycloak 8085:8085`.
2. Tạo người dùng trong realm `dxos` hoặc trong thư mục mà realm liên kết.
   Đặt email và mật khẩu, đồng thời giữ tài khoản ở trạng thái bật.
3. Kiểm tra **Người dùng & quyền**. Kết quả mong đợi: tài khoản xuất hiện sau
   lần đăng nhập đầu tiên. Khi cài đặt có `KEYCLOAK_DIRECTORY_SECRET`, tài
   khoản có thể xuất hiện ngay khi được tạo trong Keycloak: danh sách đọc thư
   mục tối đa mỗi 10 giây và `dxos-authz` đồng bộ mỗi 5 phút
   (`ACCOUNT_SYNC_INTERVAL` của dxos-authz; `compose.yaml` không truyền biến
   này). Vì vậy bạn có thể cấp vai trò trước lần đăng nhập đầu tiên của người
   dùng.

Để vô hiệu hóa tài khoản, hãy vô hiệu hóa hoặc xóa tài khoản trong Keycloak.
Khi có `KEYCLOAK_DIRECTORY_SECRET`, tài khoản sẽ bị từ chối và hiển thị
**Đã khoá** (`status: DISABLED`) sau lần đồng bộ tiếp theo. Nếu không có biến
này, trạng thái không được đồng bộ: tài khoản bị vô hiệu hóa sẽ ngừng hoạt động
khi access token hiện tại hết hạn (5 phút trong realm đi kèm).

Để đặt lại mật khẩu, mở người dùng trong realm `dxos` của trang quản trị
Keycloak và chọn **Reset password** trên tab **Credentials**. Trang đăng nhập
của realm đi kèm không có liên kết quên mật khẩu, vì vậy người dùng cần yêu cầu
quản trị viên Keycloak hỗ trợ.

## Cấp hoặc thu hồi vai trò {#grant-or-revoke-a-role}

1. Mở **Người dùng & quyền**. Nhập một phần tên hoặc email vào
   **Tìm theo tên hoặc email**, rồi chọn **Mở** trên dòng tài khoản.
2. Xem **Vai trò đang giữ**. Vai trò được nhóm theo chủ sở hữu:
   **Ứng dụng** *app*, **Năng lực** *capability* hoặc **Nền tảng**. Mỗi vai
   trò hiển thị identifier và mô tả.
3. Để cấp, chọn vai trò trong **Vai trò để cấp**, rồi chọn **Cấp vai trò**.
   Để thu hồi, chọn **Thu hồi** *role* bên cạnh vai trò đó.

Kết quả mong đợi: trang hiển thị **Đã cấp vai trò** *role* **cho** *person*
hoặc **Đã thu hồi vai trò** *role* **của** *person*, và danh sách vai trò được
cập nhật. Mọi thay đổi đều được audit cùng thông tin điều hành viên thực hiện.

### Khi thay đổi có hiệu lực {#when-a-change-takes-effect}

- `dxos-authz` lập tức xóa grant đã cache của người dùng, vì vậy request
  `/api/auth/me` và GraphQL tiếp theo sẽ áp dụng thay đổi.
- cap-process (command) và cap-hr có cache riêng, cập nhật trong
  `ROLE_CACHE_TTL` (mặc định 5 giây). cap-ai kiểm tra cơ sở dữ liệu trong mỗi
  request.
- GraphQL subscription đang mở, chẳng hạn danh sách cập nhật trực tiếp, nhận
  thay đổi trong vòng 60 giây.

Người dùng không cần đăng nhập lại. **Làm mới quyền** trên thanh trên cùng sẽ
tải lại vai trò ngay lập tức. Thời gian cập nhật đầy đủ được mô tả trong
[Khi thay đổi có hiệu lực](../../concepts/security/authorization.md#when-changes-take-effect).

### Dùng API thay thế {#use-the-api-instead}

Gửi access token của điều hành viên trong `Authorization: Bearer <token>`.
`{user_id}` trong đường dẫn là `id` được trả về bởi `GET /api/auth/users`.

| Lệnh gọi | Tác dụng |
| --- | --- |
| `GET /api/auth/users` | Mọi tài khoản đã biết cùng trạng thái và vai trò |
| `GET /api/auth/roles` | Mọi vai trò hiện có thể cấp, kèm chủ sở hữu |
| `PUT /api/auth/users/{user_id}/roles/{role}` | Cấp vai trò; trả `204`, kể cả khi người dùng đã có vai trò đó |
| `DELETE /api/auth/users/{user_id}/roles/{role}` | Thu hồi vai trò; trả `204`, kể cả khi người dùng không có vai trò đó |

| Phản hồi | Ý nghĩa |
| --- | --- |
| `404` | Không tìm thấy người dùng, vai trò không tồn tại hoặc ứng dụng sở hữu vai trò chưa được cài |
| `409` | Không thể thay đổi phân công được bảo vệ: `role_workflow` thuộc workflow service và điều hành viên không thể tự thu hồi `role_operator` của mình |

## Thiết lập chuỗi phê duyệt mua sắm {#set-up-the-procurement-approval-chain}

Ứng dụng procurement (**Mua sắm vật tư**) cần ba vai trò và một phòng ban cho
mỗi người gửi hoặc xét duyệt đề nghị. Vai trò thứ tư,
`role_procurement_knowledge_manager` (**Quản lý tài liệu tri thức của ứng dụng
mua sắm**), duy trì thư viện tri thức của ứng dụng và không cần phòng ban; xem
[tri thức ứng dụng](application-knowledge.md). **Vai trò để cấp** hiển thị
identifier và mô tả của từng vai trò; bên trong ứng dụng, **Vai trò đang dùng**
chỉ hiển thị mô tả.

| Công việc | Identifier vai trò | Tên hiển thị trong ứng dụng | Cần phòng ban |
| --- | --- | --- | --- |
| Người gửi đề nghị | `role_procurement_requester` | Tạo và gửi yêu cầu mua sắm | Có; nếu không, không lưu được đề nghị mới |
| Quản lý phòng ban | `role_procurement_manager` | Duyệt yêu cầu mua sắm của phòng ban mình | Có; phòng ban của người gửi đề nghị |
| Bộ phận tài chính | `role_procurement_finance` | Xem xét ngân sách của các yêu cầu đã được phòng ban duyệt | Không; bộ phận tài chính thấy toàn tổ chức |
| Quản lý tri thức | `role_procurement_knowledge_manager` | Quản lý tài liệu tri thức của ứng dụng mua sắm | Không |

Nền tảng không có trường “manager”. Một người là quản lý phòng ban của đề nghị
khi thỏa cả hai điều kiện:

- người đó có `role_procurement_manager`; và
- **Tổ chức** xếp người đó vào cùng phòng ban với đề nghị (vai trò quản lý có
  phạm vi `department`).

Đề nghị thuộc phòng ban của người gửi tại thời điểm tạo. Một phòng ban có thể
có nhiều quản lý; bất kỳ quản lý nào cũng có thể phê duyệt. Không ai được phê
duyệt đề nghị của chính mình, vì vậy đề nghị của quản lý cần một quản lý thứ
hai trong cùng phòng ban. Nếu không có người thứ hai, đề nghị sẽ chờ ở trạng
thái **Chờ quản lý duyệt** cho đến khi bạn thêm quản lý hoặc người gửi hủy đề
nghị.

Để thiết lập chuỗi phê duyệt:

1. Cấp từng vai trò như mô tả trong mục
   [Cấp hoặc thu hồi vai trò](#grant-or-revoke-a-role).
2. Xếp mọi người gửi và quản lý vào phòng ban của họ như mô tả trong mục
   [Xếp mọi người vào phòng ban](#place-people-in-departments).

Kết quả mong đợi: người gửi có thể lưu và gửi đề nghị; đề nghị xuất hiện trong
**Chờ tôi xử lý** của quản lý phòng ban. Xem [Đề nghị](../use/requests.md) và
[Việc của tôi](../use/my-work.md).

## Xếp mọi người vào phòng ban {#place-people-in-departments}

Phòng ban do cap-hr quản lý. Mọi người dùng đã đăng nhập đều có thể đọc; thay
đổi cần `role_hr_admin`.

1. Mở **Tổ chức**.
2. Để tạo phòng ban, điền **Tên phòng ban**, **Mã phòng ban** và tùy chọn
   **Phòng ban cha**, rồi chọn **Tạo phòng ban**. Để sửa phòng ban, chọn phòng
   ban đó rồi chọn **Sửa phòng ban**. Mã phòng ban phải duy nhất; không thể
   chuyển một phòng ban vào chính nó.
3. Trong mục **Xếp người vào phòng ban**, chọn người trong **Người** và phòng
   ban trong **Vào phòng ban**, rồi chọn **Xếp phòng ban**. **Chức danh** là
   tùy chọn và chỉ là chức danh; không cấp thêm quyền. Mỗi người chỉ thuộc một
   phòng ban; xếp họ lần nữa sẽ chuyển họ sang phòng ban mới. Để gỡ người,
   chọn phòng ban rồi chọn **Gỡ** *person* **khỏi phòng ban**.
4. Từ tài khoản trong **Người dùng & quyền**, mục **Xếp phòng ban** mở cùng
   màn hình với người đó được chọn sẵn. Liên kết chỉ xuất hiện nếu bạn cũng có
   `role_hr_admin`.

Kết quả mong đợi: trang hiển thị **Đã xếp** *person* **vào** *department*.
Nếu không có `role_operator`, danh sách **Người** chỉ liệt kê những người đã
thuộc phòng ban, vì danh sách tài khoản cần vai trò đó.

Việc chuyển một người sang phòng ban khác làm thay đổi những gì họ thấy trong
phạm vi `department` từ request tiếp theo. Bản ghi vẫn giữ phòng ban tại thời
điểm được tạo. Không có lệnh xóa phòng ban.

## Kiểm tra kết quả {#check-the-result}

- Đăng nhập bằng tài khoản của người dùng hoặc nhờ họ chọn **Làm mới quyền**.
- Xác nhận ứng dụng xuất hiện trong **Không gian của tôi** và các bảng, command
  mong đợi đều khả dụng.
- Xác nhận người dùng không thấy bản ghi ngoài phạm vi: bản ghi của phòng ban
  khác trả về `404`, không phải `403`.
- Khi đổi phòng ban, kiểm tra request tiếp theo của người dùng áp dụng phòng
  ban mới.

Nền tảng lưu vai trò trong `core.user_roles` và phòng ban trong `cap_hr.staff`.
Quy tắc danh tính và phạm vi chi tiết nằm trong
[Danh tính, vai trò và phạm vi](../../reference/data-contracts/identity-and-roles.md)
và [ADR 0007](../../adr/0007-keycloak-authenticates-platform-authorizes.md).
