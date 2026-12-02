---
title: Tích hợp giao diện
description: Kết nối màn hình với API runtime và tuân thủ quy tắc vai trò cũng như phiên bản.
diataxis: how-to
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-12-02
---

# Tích hợp giao diện

Mục tiêu: kết nối một màn hình với API runtime đồng thời tuân thủ quy tắc vai
trò và phiên bản.

Trang này liệt kê các API mà `workspace-ui` gọi, theo thứ tự một phiên cần.
Mọi lệnh gọi đi qua gateway (`http://localhost:9080` trong Compose) với access
token Keycloak của người dùng. Backend thực thi mọi quyền; UI chỉ quyết định
những gì được hiển thị. Các hợp đồng gồm
[runtime rules](../../reference/runtime-rules.md),
[data contract](../../reference/data-contracts/index.md),
[ADR 0007](../../adr/0007-keycloak-authenticates-platform-authorizes.md) và
[ADR 0008](../../adr/0008-an-application-declares-several-tables.md).

Bản sao Workspace UI là tiếng Việt; các identifiers, tên trường API và URL giữ
nguyên như khi công bố. Trong portal, **Không gian của tôi** (My Workspace) hiển
thị các ứng dụng được cấp quyền, bản xem trước công việc và các trang vừa mở
gần đây trong phiên hiện tại. Dùng **Làm mới quyền** (Refresh permissions) để nhận
các grant hoặc thu hồi quyền ứng dụng mới. Điều khiển **Vai trò đang dùng**
(acting role) xuất hiện khi bạn có thể chọn giữa các vai trò trong một ứng dụng.
Liên kết record được bảo vệ mang vai trò đang dùng, và server kiểm tra record nào
có thể đọc.

## 1. Đăng nhập {#1-sign-in}

| Tùy chọn | Giá trị trong Compose |
| --- | --- |
| Issuer | `http://localhost:8085/realms/dxos` |
| Client | `dxos-portal` (public client) |
| Luồng | Authorization code với PKCE (`S256`); đăng nhập bằng mật khẩu bị tắt |
| Redirect URIs | `${DXOS_APP_URL}/*`, `http://localhost:5173/*`, `http://127.0.0.1:5173/*`, `http://localhost:15173/*`, `http://127.0.0.1:15173/*`, `http://localhost:9080/*` |

Access token chỉ mang thông tin định danh. Gửi nó dưới dạng
`Authorization: Bearer <token>` trong mọi lệnh gọi bên dưới.

Portal chỉ giữ access, refresh và ID token trong bộ nhớ. Trước khi hết thời hạn
ngắn hơn trong hai lifetime, portal đổi refresh token lấy access token mới trong
khi giữ cùng định danh đăng nhập, do đó các màn hình đang mở và biểu mẫu đã nhập
không bị mount lại. Tải lại trang bắt đầu đăng nhập im lặng bằng `prompt=none`
khi trình duyệt vẫn có marker phi bí mật `dxos.signedIn` và phiên Keycloak còn
hoạt động, sau đó quay lại cùng trang. Nếu Keycloak yêu cầu tương tác, màn hình
chào mừng xuất hiện không kèm lỗi. Phiên kết thúc khi SSO idle hoặc maximum
lifetime của Keycloak kết thúc, khi refresh bị từ chối hoặc khi đăng xuất.
Đăng xuất xóa token và chuyển hướng đến `end_session_endpoint` của Keycloak với
`id_token_hint`, `client_id` và `post_logout_redirect_uri` (origin của portal),
nên lần đăng nhập tiếp theo trong cùng trình duyệt lại hỏi mật khẩu.

## 2. Xác định người dùng và ứng dụng của họ {#2-who-am-i-and-what-can-i-open}

| Lệnh gọi | Trả về |
| --- | --- |
| `GET /api/auth/me` | `id`, `email`, `display_name` và `roles`: mọi role người dùng đang giữ, mỗi role có `name`, `description` và owner (`app_id` hoặc `cap_id`; không có owner với platform role) |
| `GET /api/auth/apps` | `apps`: các ứng dụng đã cài đặt mà người dùng có role |

Mỗi phần tử trong `apps`:

| Trường | Ý nghĩa |
| --- | --- |
| `app_id`, `display_name`, `version` | Định danh ứng dụng |
| `capabilities` | Các capability ứng dụng sử dụng |
| `roles` | Các role người dùng giữ trong ứng dụng (`name`, `description`, `app_id`) |
| `work_item_roles` | Tên các role của người dùng trong ứng dụng mà `sharedAccess` đã lưu liệt kê cho `cap_work.work_items`. Mảng rỗng nghĩa là không có role đủ điều kiện. Nếu server cũ bỏ qua trường này, coi là mảng rỗng |
| `shared_access` | Các mục trong `sharedAccess` của ứng dụng đặt tên cho role người dùng giữ: `table`, `roles` (chỉ các role của người dùng) và `columns`. Mảng rỗng nghĩa là không có mục nào. Nếu server cũ bỏ qua trường này, coi là mảng rỗng |
| `tables` | Các bảng của ứng dụng được lưu trong `core.apps`: khai báo manifest với mọi `columns: "*"` được mở rộng thành danh sách cụ thể. Mỗi bảng có `name`, `columns`, `foreignKeys`, `access`, `ui` và, nếu có, `stateMachine`, `attachments`, `belongsTo` ([manifest contract](../../reference/manifest/schema.md)) |

Gọi `/api/auth/me` đầu tiên sau đăng nhập vì lệnh này cũng đăng ký người dùng
mới trên nền tảng. Thay đổi role đến `/api/auth/me` và GraphQL trong request
tiếp theo, đến cap-process và cap-hr trong `ROLE_CACHE_TTL` (mặc định 5 giây;
Compose không truyền setting này cho cap-process, nơi luôn dùng 5 giây); một
subscription đang mở cập nhật trong vòng 60 giây. Làm mới cả hai lệnh gọi khi
người dùng mở lại role switcher thay vì cache suốt phiên.

Người dùng có thể giữ nhiều role. UI cho họ chọn role đang hành động và gửi role
đó dưới dạng `X-Hasura-Role` trong lệnh gọi GraphQL và cap-process. Người dùng chỉ
có một role có thể bỏ header. Role người dùng không giữ bị từ chối; header không
bao giờ cấp quyền.

## 3. Xây dựng màn hình từ `tables` {#3-build-the-screens-from-tables}

| Loại bảng | Nhận biết | Màn hình |
| --- | --- | --- |
| Bảng quy trình | có `stateMachine` | Danh sách, biểu mẫu, một nút cho mỗi command trong `ui.actions` và phần `Lịch sử` trong chi tiết |
| Bảng thường | không có `stateMachine`, không có `belongsTo` | Danh sách, biểu mẫu và phần `Lịch sử` trong chi tiết |
| Bảng con | có `belongsTo` | Một grid trong chi tiết record cha; không là mục menu |

Chi tiết record liệt kê lịch sử audit gồm thời gian, actor, action, state kết quả
và acting role, từ
`GET /api/cap/process/records/{app_id}/{table}/{entity_id}/history` với acting
role ([record history](../../reference/api/capability-routes.md#record-history)).
Nó tải lại khi record version thay đổi. Role không thể đọc record nhận `404` và
không thấy lịch sử.

Đặt tên bảng bằng `ui.title` khi manifest khai báo, nếu không thì dùng tên bảng.
Đặt tên state và action bằng `ui.stateLabels` và `ui.actionLabels`; nếu không có
label, dùng từ chung cho các workflow name phổ biến (như `DRAFT` hoặc `approve`)
hoặc tên đã humanize. Shell không giữ label dành riêng cho ứng dụng.

- `ui.listColumns` là các cột của danh sách; `ui.formFields` là các ô nhập
  (`name`, `label`, `type` là `text`, `number`, `date`, `uuid` hoặc `file`,
  `required`).
- Hiển thị bảng khi một rule `access.select` đặt tên cho acting role. Hiển thị
  "new" khi rule `access.insert` làm vậy, "edit" khi `access.update` làm vậy và
  "remove" trên dòng con khi `access.delete` làm vậy. `columns` trong rule là
  các trường role được đọc hoặc ghi.
- Record quy trình chỉ có thể sửa khi `status` thuộc
  `stateMachine.editableStates`. Dòng con chỉ có thể sửa khi cha của nó có thể
  sửa.
- Hiển thị command khi acting role thuộc `allowedRoles` và `status` của record
  thuộc `from`. `recordFilter` của command vẫn có thể từ chối (ví dụ, không ai
  được phê duyệt yêu cầu của chính mình): xử lý 403.
- Foreign key sang bảng khác của ứng dụng (`foreignKeys`) là reference picker
  trên danh sách của bảng đó. Picker và chi tiết record đặt tên record được tham
  chiếu bằng cột `text` đầu tiên có thể đọc trong `ui.listColumns` của đích, và
  hiển thị id khi role không thể đọc cột nào.
- `created_by` và foreign keys đến `core.users`, `core.files` hoặc
  `cap_data.devices` dùng `display_name`, `file_name` hoặc `name` khi
  `shared_access` liệt kê acting role cho bảng đó kèm cả `id` và cột label;
  nếu không, id được giữ nguyên.
- Định dạng giá trị theo loại cột: `timestamp` (kể cả `created_at` và
  `updated_at`) theo ngày giờ `vi-VN` trong múi giờ người xem, `date` theo ngày
  `vi-VN`, còn `integer` và `numeric(...)` dùng phân nhóm chữ số `vi-VN`.
  Manifest không đánh dấu cột tiền tệ, nên không thêm đơn vị tiền.

Portal mở bảng cấp cao đầu tiên có thể đọc được mà ứng dụng khai báo. View danh
sách hỗ trợ phân trang, sắp xếp và lọc văn bản chính xác khi có cột text có thể
đọc. Dùng **Open** để xem record. Các control mới, sửa và quy trình tuân theo
quyền và state công bố cho bảng. Ứng dụng chỉ có knowledge (không có bảng, chỉ
có application library hoặc Personal Library) không được liệt kê cùng các ứng
dụng khác; knowledge của chúng mở trong **Trung tâm tri thức** (Knowledge
Center) tại `/knowledge`.

## 4. Đọc và ghi record (GraphQL) {#4-read-and-write-records-graphql}

`POST /v1/graphql`. Bảng `domain.<name>` được xuất dưới dạng `domain_<name>`.

| Thao tác | Trường |
| --- | --- |
| Liệt kê, lọc, sắp xếp | `domain_<name>(where:, order_by:, limit:, offset:)` |
| Một record | `domain_<name>_by_pk(id:)` |
| Tạo | `insert_domain_<name>_one(object:)` |
| Sửa | `update_domain_<name>_by_pk(pk_columns: {id:}, _set:)` |
| Xóa dòng con | `delete_domain_<name>_by_pk(id:)` |

Relationships tuân theo foreign keys:

- từ record đến đối tượng nó tham chiếu, tên cột bỏ `_id`
  (`vendor_id` cho `vendor`, `request_id` của dòng con cho `request`);
- từ record được tham chiếu quay lại, `<table>_by_<column>`
  (`procurement_items_by_request_id` trên một request).

Các quy tắc để xây dựng:

- Không bao giờ gửi `id`, `created_by`, `org_unit_id`, `status`, `version`,
  `created_at` hoặc `updated_at`; server tự đặt chúng. Dòng con được tạo với
  cột cha (`request_id`) và cột đó không bao giờ thay đổi.
- Role không có quyền không nhận được trường đó, nên GraphQL trả validation
  error như "field not found" hoặc "no mutations exist". Record ngoài phạm vi
  role không xuất hiện trong kết quả, còn update hoặc delete không khớp record
  nào được phép trả `null`.
- HTTP status vẫn là 200 ngay cả khi bị từ chối; kiểm tra `errors` và dữ liệu
  trả về.
- Mọi thay đổi record, và mọi thay đổi dòng con của nó, tăng `version` của
  record. Đọc lại record trước khi chạy command.

### Cập nhật trực tiếp {#live-updates}

Các truy vấn này chạy như GraphQL subscriptions qua WebSocket tại `/v1/graphql`
(protocol `graphql-transport-ws`). Gửi header trong payload `connection_init`:
`{"headers": {"Authorization": "Bearer <token>", "X-Hasura-Role": "<role>"}}`.
Một connection mang một role, và Hasura đẩy kết quả mới khi dữ liệu thay đổi
(tối đa khoảng một lần mỗi giây). Workspace UI dùng điều này để tải lại danh
sách hoặc record đang mở khi người khác thay đổi.

Quyền của connection hết hạn sau 60 giây. Hasura đóng WebSocket, và client
kết nối lại bằng token hiện tại, nên role bị thu hồi hoặc tài khoản bị tắt
ngừng nhận cập nhật trong vòng một phút.

## 5. Thay đổi state của record (commands) {#5-change-a-records-state-commands}

```
POST /api/cap/process/commands/{app_id}/{command}
X-Hasura-Role: <acting role>
Idempotency-Key: <UUID mới cho mỗi hành động của người dùng>

{"entity_id": "<record id>", "expected_version": <version shown>, "payload": {}}
```

`payload` chứa dữ liệu command khai báo trong
`stateMachine.commands[].payload`: với mỗi mục, là giá trị cột đó (chuỗi cho
`text`, `uuid` và `date`, số cho cột numeric). Hỏi người dùng những trường này
trước khi chạy command, và đánh dấu trường có `required: true`. `reject` của
Procurement nhận `{"rejection_reason": "..."}`. Command không khai báo payload
nhận `{}`.

Tên command duy nhất trong ứng dụng, nên bảng không thuộc phần path. Response
mang `status` và `version` mới của record.

Body có đúng ba khóa: `payload` là object (`{}` khi command không khai báo
payload, không bao giờ là `null`), và `expected_version` ít nhất là 1. Khóa
không biết hoặc trùng, body trên 64 KiB, hoặc `Idempotency-Key` thiếu hoặc
trống (tối đa 1.024 ký tự) trả 400. Command không biết hoặc role không thuộc
`allowedRoles` trả 403 trước khi record được đọc. Ứng dụng không ở trạng thái
`Ready` trả 404.

| Trạng thái | Ý nghĩa với UI |
| --- | --- |
| 200 | Hoàn tất. Thử lại với cùng key và body trả cùng đáp án |
| 400 | Payload không khớp khai báo của command: thiếu hoặc để trống trường bắt buộc, sai kiểu giá trị hoặc trường không được khai báo |
| 401 | Thiếu token hoặc token hết hạn: đăng nhập lại |
| 403 | Role không được chạy command này trên record này |
| 404 | Role không nhìn thấy record này (hoặc record không tồn tại) |
| 409 | Record đã thay đổi từ lúc hiển thị, hoặc không còn ở state mà command bắt đầu: tải lại |
| 422 | Thiếu attachment bắt buộc hoặc attachment chưa `CLEAN`; attachment bắt buộc thuộc ứng dụng khác trả 404 |

Xác nhận hiển thị status và version của record đang được xem xét. Nếu command
trả 409, portal tải lại record và yêu cầu xác nhận mới. Khi kết quả không rõ,
thử lại chính xác dùng body và idempotency key ban đầu.

## 6. Tệp {#6-files}

1. `POST /api/cap/process/files/upload` dạng `multipart/form-data` với `app_id`
   và `file` (PDF, PNG hoặc JPEG, tối đa 20 MiB). Đáp án là `file_id` với
   `scan_status: QUARANTINED`.
2. Lưu `file_id` vào cột attachment của record qua GraphQL. Chỉ file do chính
   người dùng tải lên cho cùng ứng dụng mới được đính kèm. Khi bị từ chối,
   nhận được `permission-error` với thông báo bắt đầu bằng
   `Check constraint violation. attachment `; hiển thị lời giải thích cố định,
   không hiển thị thông báo server.
3. Poll `core_files(where: {id: {_eq: $id}}) { scan_status }` cho đến khi nó là
   `CLEAN` hoặc `INFECTED`; thêm `file_name` khi `shared_access` mở cột này cho
   acting role. Command yêu cầu attachment nhận 422 cho đến khi `CLEAN`.
4. `GET /api/cap/process/files/{file_id}` tải file `CLEAN` mà role được đọc:
   người đã tải lên hoặc role có thể đọc record mà file được đính kèm. Response
   mang `Content-Disposition` với tên file đã lưu (tên cơ sở, ký tự điều khiển
   đã xóa); portal lưu tải xuống với tên đó.

## 7. Công việc {#7-work-items}

Khi workflow của ứng dụng mở một work item (procurement mở "Review procurement
request" khi một request được gửi), dùng `work_item_roles` từ
`GET /api/auth/apps` để tìm các role đủ điều kiện cho inbox. Gửi role đủ điều
kiện dưới dạng `X-Hasura-Role` trong request GraphQL. Hasura thực thi quyền
truy cập work items.

```graphql
query { cap_work_work_items(order_by: {created_at: desc}) {
  id title description priority board_column assignee_id source_type source_id created_at } }
```

`source_type` là bảng và `source_id` là record mà item nói tới, nên mục inbox
liên kết đến chi tiết record. Role chỉ đọc work item có source record mà role
có thể đọc. Item không có source hiển thị cho toàn ứng dụng. Item xuất hiện vài
giây sau command, sau khi workflow đã chạy.

**Needs your attention** xem trước tối đa năm work item gần đây trên các role ứng
dụng đủ điều kiện. **Việc của tôi** (My Work) tải thêm item, ẩn item có
`board_column` là `DONE`, hiển thị role description từ manifest ứng dụng và lọc
kết quả theo ứng dụng và priority. Truy vấn role thất bại hiển thị kết quả một
phần hoặc không khả dụng. Khi mở work item hoặc liên kết gần đây, portal làm mới
quyền trước khi đọc source record.

### Chờ tôi xử lý (hộp thư record) {#chờ-tôi-xử-lý-the-record-inbox}

Inbox được suy ra từ state của record, không phải work items. Với mỗi command
acting role có thể chạy (command nằm trong `ui.inboxActions`, hoặc trong
`ui.actions` khi bảng không khai báo `ui.inboxActions`, và role thuộc
`allowedRoles`), truy vấn bảng theo role đó với
`where: {_and: [{status: {_in: <the command's from states>}}, <recordFilter>]}`,
sắp xếp `updated_at` giảm dần và giới hạn 20 dòng. Quyền row của Hasura áp dụng
phạm vi role và select filter, nên record rời inbox ngay khi state thay đổi.
Các command dùng cùng record filter dùng chung truy vấn; filter khác không được
mở rộng. `X-Hasura-User-Id` trong filter được thay bằng id người dùng đã đăng
nhập; mọi placeholder `X-Hasura-*` khác bỏ qua nhóm command đó và làm kết quả
một phần. Hợp nhất các nhóm, khử trùng theo ứng dụng, bảng và record id, và giữ
các command label có `from` chứa record status. Mỗi dòng liên kết qua URL chi
tiết record với acting role. 401 xóa phiên, 403 bỏ nhóm đó, còn lỗi khác hiển
thị kết quả một phần kèm nút thử lại.

## 8. Quản trị {#8-administration}

Các lệnh gọi này dành cho người giữ platform role `role_operator` (role xuất
hiện trong `/api/auth/me` không có owner). Người khác nhận 403. Trong portal,
những người này thấy **Người dùng & quyền** (`/people`): tài khoản kèm tìm kiếm
và, với một tài khoản, các role được nhóm theo owner. Platform operator cấp và
thu hồi role tại đây. Các lý do 404 và 409 được hiển thị đúng như API trả về.

| Lệnh gọi | Công dụng |
| --- | --- |
| `GET /api/auth/users` | `users`: mọi tài khoản có `id`, `email`, `display_name`, `status` và các `roles` đang giữ |
| `GET /api/auth/roles` | `roles`: mọi role hiện có thể cấp, kèm `name`, `description` và owner (`app_id` hoặc `cap_id`) |
| `PUT /api/auth/users/{user_id}/roles/{role}` | Cấp role. 204, kể cả khi role đã được giữ |
| `DELETE /api/auth/users/{user_id}/roles/{role}` | Thu hồi role. 204, kể cả khi role chưa được giữ |

| Trạng thái | Ý nghĩa |
| --- | --- |
| 404 | Người dùng không biết, hoặc role không tồn tại hoặc không còn hiệu lực (ứng dụng chưa cài đặt) |
| 409 | Assignment không được thay đổi ở đây: `role_workflow` thuộc workflow service, và operator không thể thu hồi chính `role_operator` của họ |

Thay đổi xuất hiện trong `/api/auth/me` của người dùng và GraphQL ở request
tiếp theo (dxos-authz xóa cached grants), trong cap-process và cap-hr trong
`ROLE_CACHE_TTL` (mặc định 5 s; Compose không truyền cho cap-process, nơi luôn
dùng 5 s), và trong cap-ai ở request tiếp theo, không cần đăng nhập lại. Mọi
thay đổi được ghi kèm operator đã thực hiện. Tài khoản được liệt kê sau khi đăng
nhập, hoặc, nếu cài đặt có `KEYCLOAK_DIRECTORY_SECRET`, ngay khi tài khoản tồn
tại trong Keycloak: listing đọc identity provider (tối đa 10 giây một lần, còn
dxos-authz đọc mỗi 5 phút theo `ACCOUNT_SYNC_INTERVAL`, Compose không truyền),
cho phép operator cấp role trước lần đăng nhập đầu tiên. Với directory client,
tài khoản bị tắt hoặc xóa trong Keycloak hiển thị `status: DISABLED` và bị từ
chối; không có client này, tài khoản bị tắt ngừng hoạt động khi access token
hết hạn. Tài khoản được tạo trong Keycloak hoặc directory mà nó liên kết, không
được tạo tại đây.

### Phòng ban và nhân sự (cap-hr) {#departments-and-staff-cap-hr}

Mọi người đã đăng nhập đều có thể đọc; thay đổi cần capability role
`role_hr_admin` (403 nếu không có). Trong portal, người giữ role cap-hr thấy
**Tổ chức** (`/organization`): cây phòng ban kèm số nhân sự, tạo và sửa phòng
ban, nhân sự của phòng ban đang chọn, và đặt, chuyển hoặc xóa người. Chọn một
người chỉ liệt kê mọi tài khoản nếu người xem còn giữ `role_operator`; nếu
không, chỉ đưa ra những người đã thuộc một phòng ban. Từ tài khoản trong
**Người dùng & quyền**, **Xếp phòng ban** mở màn hình này với người đó được
chọn (`/organization?user=<id>`).

| Lệnh gọi | Công dụng |
| --- | --- |
| `GET /api/cap/hr/me` | `org_unit` của caller (`id`, `code`, `name`, `parent_id`) và `position`, cả hai `null` nếu chưa thuộc phòng ban, và `administrator` (có giữ `role_hr_admin` không) |
| `GET /api/cap/hr/org-units` | `org_units`: mọi phòng ban kèm `id`, `parent_id`, `code`, `name`, `staff_count`; xây cây từ `parent_id` |
| `GET /api/cap/hr/staff` | `staff` trong phòng ban của caller: `user_id`, `display_name`, `email`, `org_unit_id`, `position`, `joined_at`. Administrator nhận mọi phòng ban, hoặc phòng ban đặt trong `?org_unit_id=`; người khác đặt phòng ban khác nhận 403 |
| `POST /api/cap/hr/org-units` | Tạo phòng ban từ `{"code", "name", "parent_id"}` (`parent_id` tùy chọn). 201 kèm `id` |
| `PATCH /api/cap/hr/org-units/{id}` | Thay các trường được gửi: `code`, `name`, `parent_id` (`null` thành phòng ban cấp cao). 204 |
| `PUT /api/cap/hr/staff/{user_id}` | Đặt người vào `{"org_unit_id", "position"}` (`position` tùy chọn). Mỗi người chỉ thuộc một phòng ban nên đây là thao tác chuyển. 204 |
| `DELETE /api/cap/hr/staff/{user_id}` | Bỏ người khỏi phòng ban hiện tại. 204 |

| Trạng thái | Ý nghĩa |
| --- | --- |
| 400 | Thiếu trường, trường trống, sai kiểu hoặc không được nhận biết |
| 404 | Không biết phòng ban hoặc người dùng (kể cả: xóa người chưa thuộc phòng ban) |
| 409 | Có thông báo để hiển thị: code đã được dùng, parent không tồn tại, hoặc phòng ban cuối cùng nằm dưới chính nó hoặc phòng ban con |

Chuyển người làm thay đổi những gì họ thấy trong phạm vi `department` ở request
tiếp theo. Record giữ phòng ban lúc record được tạo. Không có lệnh gọi để xóa
phòng ban.

## 9. Thử nghiệm {#9-try-it}

`scripts/seed-demo.py seed` tạo sáu tài khoản (mật khẩu `Demo@2026`) trong ba
phòng ban. `scripts/seed-demo.py scopes`, `flow`, `lines`, `admin` và `org` thực
hiện các lệnh gọi trên từ command line và in ra những gì mỗi người có thể xem và
làm. Script là tài liệu tham khảo hoạt động cho hình dạng request.

## 10. Trợ lý {#10-assistant}

Nút **Assistant** mở cuộc trò chuyện, bản ghi và trích dẫn qua dịch vụ dùng
chung `/api/cap/ai/conversations`. Trên desktop, thay đổi kích thước hoặc mở rộng
drawer cạnh công việc, hoặc chuyển sang fullscreen. Escape thoát fullscreen và
khôi phục độ rộng drawer trước đó. Trên màn hình hẹp, Assistant mở thành modal
phủ viewport. Escape hoặc **Close assistant** đóng drawer và trả focus về trigger.
Cuộc trò chuyện và bản nháp vẫn có khi mở lại trong phiên hiện tại.

Dùng history toggle để chuyển cuộc trò chuyện. Enter gửi câu hỏi hiện tại sau
khi kết thúc text composition, còn Shift+Enter thêm dòng mới. Response của
Assistant hỗ trợ Markdown, gồm bảng và fenced code. Bạn có thể sao chép toàn bộ
response hoặc từng code block. Renderer bỏ embedded HTML và images. Citation
cards dùng authenticated preview endpoint, endpoint kiểm tra quyền hiện tại ở
mỗi request.

Câu trả lời đầu tiên có thể được theo sau bởi tiêu đề được tạo từ câu hỏi đầu
tiên. UI chỉ làm mới tiêu đề khi bạn đang đọc câu trả lời, và giữ mặc định nếu
model không tạo được tiêu đề. Xem
[conversation API](../../reference/api/capability-routes.md#owner-conversations).
Các view record và công việc vẫn khả dụng nếu dịch vụ Assistant bị gián đoạn.

## Chưa khả dụng {#not-available-yet}

- Thay đổi work items (gán, di chuyển giữa các cột): `cap_work.work_items` chưa
  có service route. Xem [Work items](#7-work-items) để đọc.
- Tài khoản được tạo trong Keycloak hoặc directory liên kết, không trong portal;
  tài khoản được liệt kê để cấp role trước lần đăng nhập đầu tiên.
- Dashboard tùy chỉnh, view board và calendar, và model picker của Assistant.
