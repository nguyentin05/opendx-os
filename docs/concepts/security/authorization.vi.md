---
title: Ủy quyền
description: "Cách nền tảng quyết định caller được đọc và thay đổi gì: vai trò đang giữ, scope, cột, kiểm tra lệnh và giới hạn gateway."
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Ủy quyền

Nền tảng tự ủy quyền cho mọi request. Caller đặt tên một vai trò để hoạt động;
nền tảng chỉ chấp nhận vai trò đó nếu `core.user_roles` cấp vai trò này cho họ
tại thời điểm hiện tại. Quyền của vai trò, được tạo từ manifest của ứng dụng,
quyết định caller thấy các dòng và cột nào cùng những thay đổi và lệnh nào họ
được thực hiện. Hasura thực thi điều này cho read và edit; cap-process kiểm tra
lại với mọi lệnh; database trigger gán những gì không vai trò nào được phép đặt.

## Vai trò và người nắm giữ chúng {#roles-and-who-holds-them}

Mọi vai trò có đúng một chủ thể trong `core.roles`: ứng dụng, capability hoặc
nền tảng. Tên vai trò bắt đầu bằng `role_`.

| Chủ thể | Ví dụ | Được cấp để |
| --- | --- | --- |
| Nền tảng | `role_operator`, `role_auditor`, `role_workflow` | Điều hành cài đặt; `role_workflow` chỉ thuộc tài khoản workflow service |
| Capability | `role_hr_admin` (cap-hr) | Duy trì phòng ban và nhân sự |
| Ứng dụng | `role_procurement_requester`, `role_procurement_manager`, `role_procurement_finance` | Làm việc trong đúng ứng dụng đó |

`core.user_roles` là bản ghi duy nhất cho biết ai nắm vai trò nào. Vai trò chỉ
có hiệu lực khi chủ thể của nó có hiệu lực: vai trò của ứng dụng không ở trạng
thái `Ready`, hoặc của capability bị vô hiệu hóa, không cấp quyền gì. Vai trò
của ứng dụng không cấp quyền ngoài ứng dụng đó, bất kể tên gợi ý điều gì.

Platform operator cấp và thu hồi vai trò qua `dxos-authz`, nơi gọi các database
function `core.grant_role` và `core.revoke_role`. Mỗi thay đổi ghi audit row
trong cùng transaction. Một operator không thể thu hồi chính
`role_operator` của họ, và `role_workflow` không bao giờ được cấp cho người.

## Chọn vai trò đang hoạt động {#choosing-the-acting-role}

Một người có thể nắm nhiều vai trò. Mỗi request hoạt động dưới một vai trò,
được nêu trong header `X-Hasura-Role`. Caller nắm đúng một vai trò có thể bỏ qua
header này. Nền tảng từ chối vai trò caller không nắm; role switcher của UI thay
đổi vai trò mà UI gửi. Audit row của thay đổi ghi vai trò caller đã hoạt động.

## Quyết định cho một GraphQL request {#the-decision-for-one-graphql-request}

```mermaid
sequenceDiagram
    participant C as Client
    participant G as APISIX
    participant H as Hasura
    participant Z as dxos-authz
    participant DB as PostgreSQL
    C->>G: POST /v1/graphql, Bearer token, X-Hasura-Role role_procurement_manager
    G->>G: rate limit, size limits, remove X-Hasura-User-Id
    G->>H: forward
    H->>Z: auth webhook with the client's headers
    Z->>Z: verify token
    Z->>DB: account ACTIVE? role held and in force?
    Z-->>H: X-Hasura-User-Id, X-Hasura-Role (or 401)
    H->>H: permission of that role on each table: columns and row filter
    H->>DB: query as dxos_hasura with the session user and role
    DB-->>H: only rows the filter admits
    H-->>C: data
```

Nếu `dxos-authz` không thể đưa ra quyết định, ví dụ vì cơ sở dữ liệu không thể
truy cập, request bị từ chối nên GraphQL thất bại đóng. Một subscription đang mở
giữ ủy quyền tối đa 60 giây; sau đó Hasura đóng subscription và client phải ủy
quyền lại.

## Phạm vi {#scopes}

Một ứng dụng khai báo, cho mỗi vai trò và bảng, vai trò được đọc và chỉnh sửa
các bản ghi nào:

| Scope | Chấp nhận | Bộ lọc dòng mà Hasura áp dụng |
| --- | --- | --- |
| `own` | Bản ghi do caller tạo | `created_by` bằng caller |
| `department` | Bản ghi thuộc phòng ban của caller; yêu cầu cap-hr | Phòng ban của bản ghi có caller trong nhân sự tại `cap_hr.staff` |
| `organization` | Mọi bản ghi của bảng | Không có |

Một `recordFilter` tùy chọn thu hẹp scope bằng các điều kiện trên cột của bản
ghi, chẳng hạn `status` không phải `DRAFT`, hoặc `created_by` không phải caller.
Quyền update của bảng quy trình cũng chỉ chấp nhận bản ghi ở trạng thái có thể
chỉnh sửa. Các dòng con, chẳng hạn các dòng của một request, đi theo cha: vai trò
đọc dòng khi nó có thể đọc cha và thay đổi dòng khi nó có thể chỉnh sửa cha.

Scope được đánh giá dựa trên dữ liệu do server sở hữu. Trigger gắn `created_by`
và `org_unit_id`, và các giá trị không bao giờ thay đổi; server đọc phòng ban
của caller từ `cap_hr.staff` cho từng request. Mỗi người chỉ có một phòng ban.

Bảng dùng chung cũng được thu hẹp. Qua `sharedAccess`, vai trò của ứng dụng chỉ
đọc các dòng ứng dụng đó trong các bảng được gắn nhãn ứng dụng. Một vai trò thấy
work item khi nó có thể thấy bản ghi mà item đó được mở cho, và thấy một
[file](../building-blocks/files.md) khi chính người đó upload file hoặc file được
đính kèm vào bản ghi mà vai trò có thể đọc.

## Cột {#columns}

Mỗi rule liệt kê các cột nó hiển thị hoặc chấp nhận. Vai trò chỉ đọc các cột của
select rule, chỉ insert các cột của insert rule, và chỉ chỉnh sửa các cột của
update rule. Không vai trò nào có thể ghi các cột hệ thống (`id`, `created_by`,
`org_unit_id`, `status`, `version`, `created_at`, `updated_at`); validator của
manifest từ chối rule đó. Aggregate query không được cấp. Relationship tới bảng
khác chỉ được tạo khi bảng đó có thể đọc.

## Lệnh {#commands}

cap-process phân giải acting role bằng cùng code như `dxos-authz`, tự đọc
`core.user_roles`; nó không hỏi client client nắm vai trò nào. Với một lệnh, nó
sau đó kiểm tra theo thứ tự:

1. lệnh cho phép acting role (`403` nếu ngược lại);
2. vai trò có thể đọc record theo scope và record filter (`404` nếu ngược lại,
   để không tiết lộ sự tồn tại của record);
3. record thỏa record filter riêng của lệnh (`403`);
4. payload chỉ chứa các cột đã khai báo và có giá trị hợp lệ (`400`);
5. phiên bản và trạng thái khớp (`409`);
6. mọi attachment mà lệnh yêu cầu có trạng thái `CLEAN` (`422`).

cap-process kiểm tra lại truy cập hiện tại cho lệnh được retry trước khi trả
response đã lưu. Lịch sử record dùng cùng kiểm tra read và ẩn actor cùng status
khi select rule của vai trò không hiển thị các cột đó.

## Các service khác {#other-services}

- cap-hr: read phòng ban và nhân sự mở cho người dùng đã đăng nhập; thay đổi
  yêu cầu `role_hr_admin` và đi qua các database function có kiểm toán.
- cap-ai: mọi request nêu acting role, mà cap-ai kiểm tra trong cơ sở dữ liệu
  trong chính request đó. Quản trị model yêu cầu hoạt động với
  `role_operator`.
- `dxos-authz`: liệt kê tài khoản và cấp hoặc thu hồi vai trò yêu cầu
  `role_operator`.

## Khi thay đổi có hiệu lực {#when-changes-take-effect}

| Thay đổi | Có hiệu lực |
| --- | --- |
| Vai trò được cấp hoặc thu hồi qua `dxos-authz` | GraphQL và `/api/auth/*`: request kế tiếp; cap-process và cap-hr: trong `ROLE_CACHE_TTL` (mặc định 5 giây, tối đa 1 phút); cap-ai: request kế tiếp |
| GraphQL subscription đang mở sau khi thu hồi | Trong 60 giây |
| Ứng dụng rời `Ready` hoặc capability bị vô hiệu | Vai trò ngừng áp dụng trong cùng thời gian cache |
| Người chuyển sang phòng ban khác | Request kế tiếp; record cũ vẫn thuộc phòng ban cũ |
| Tài khoản bị vô hiệu hóa trong Keycloak | Xem [Định danh](identity.md#the-mirror-in-coreusers) |

Token mới không bao giờ cần thiết: token không mang vai trò.

## Các grant của cơ sở dữ liệu {#database-grants}

Hasura và cap-process kết nối bằng vai trò cơ sở dữ liệu riêng, không bao giờ bằng
tài khoản superuser. Chỉ hai vai trò này được ghi trên bảng ứng dụng, và Operator
cấp đúng đặc quyền được kế hoạch khai báo. Drift repair thu hồi mọi đặc quyền
khác trên các bảng đó và xóa mọi quyền Hasura không được kế hoạch khai báo.
Database grant là ranh giới thứ hai; metadata của Hasura và cap-process thực thi
các quyền ở trên.

## Gateway {#the-gateway}

APISIX là entry point mà client dùng cho API. Nó:

- chỉ định tuyến `/v1/graphql`, `/api/auth/*`, `/api/cap/{process,hr,ai}/*` và
  realm `dxos`, và trả `404` cho workflow effect route mà không chuyển tiếp;
- loại bỏ `X-Hasura-Admin-Secret` và `X-Hasura-User-Id` khỏi client request;
- giới hạn kích thước và selection set của request GraphQL, và từ chối batched
  body;
- rate-limit từng route theo địa chỉ client và trả `429` khi vượt ngưỡng.

Địa chỉ client là địa chỉ kết nối. Chỉ khi địa chỉ này nằm trong trusted proxy
range `APISIX_TRUSTED_PROXY`, gateway mới lấy địa chỉ proxy ghép vào
`X-Forwarded-For`. Các giới hạn bảo vệ service khỏi client chạy ngoài kiểm soát;
chúng không phải quota theo người dùng. Các con số nằm trong
[giới hạn và timeout của gateway](../../tasks/operate/install-compose.md#gateway-limits-and-timeouts).

## Ví dụ: mua sắm {#example-procurement}

| Vai trò | Đọc request | Chỉnh sửa | Lệnh |
| --- | --- | --- | --- |
| Requester | `own` | Draft của chính mình | `submit`, `cancel` |
| Manager | `department`, không có `DRAFT` | Không có | `approve` (không áp dụng với request do họ tạo), `reject` |
| Finance | `organization`, không có `DRAFT` | Không có | `approve_budget` (không áp dụng với request họ tạo), `reject` |

Dữ liệu demo (`scripts/seed-demo.py`) minh họa từng rule. `cuong.le`, quản lý
Phòng Kinh doanh, liệt kê request với `role_procurement_manager`. Hasura trả về
request đã gửi thuộc phòng ban có anh trong nhân sự; draft và request của phòng
ban khác hoàn toàn không được trả. `dung.pham`, quản lý Phòng Kỹ thuật, thử
phê duyệt một request của Phòng Kinh doanh bằng id: cap-process trả `404` vì
record nằm ngoài scope của anh. `cuong.le` cũng nắm requester role và đã gửi một
request do chính anh tạo; khi anh thử phê duyệt nó, record filter của lệnh
`approve` (`created_by` không được là caller) trả `403`. Chỉ một quản lý khác của
Phòng Kinh doanh mới có thể phê duyệt nó. Khi `cuong.le` thay vào đó phê duyệt
request của `an.nguyen`, audit row ghi anh và
`role_procurement_manager`, rồi `giang.vo` của Phòng Tài chính phê duyệt ngân
sách với `role_procurement_finance`.

## Những bảo đảm bạn nhận được {#what-guarantees-you-get}

- Acting role là vai trò caller nắm tại thời điểm request; token, header và
  body không thể tự thêm vai trò.
- GraphQL và lệnh áp dụng cùng scope và record filter.
- Record ngoài scope của vai trò không được trả về và trả `404` cho lệnh và
  lịch sử.
- Không vai trò nào có thể ghi cột định danh, ownership, phòng ban, trạng thái
  hoặc phiên bản.
- Vai trò bị thu hồi ngừng hoạt động trong vài giây, không cần đăng nhập lại.

## Giới hạn {#limits}

- Có ba scope. Department scope bao gồm đúng một phòng ban, không bao gồm các
  phòng ban thấp hơn trong cây.
- Record filter so sánh các cột của một record. Chúng không thể yêu cầu những
  người khác nhau thực hiện hai bước của quy trình. Trong mua sắm, một người
  giữ cả vai trò manager và finance có thể phê duyệt cả hai bước của request do
  người khác tạo; hãy giữ hai vai trò này cho hai người khác nhau.
- Quyền cộng dồn theo vai trò; không có deny rule.
- Cột được hiển thị hoặc ẩn theo toàn bộ; không có masking giá trị.

## Liên quan {#related}

- [Mô hình bảo mật](index.md), [Định danh](identity.md) và [Kiểm toán](audit.md)
- [Định danh, vai trò và phạm vi](../../reference/data-contracts/identity-and-roles.md)
- [Quy tắc runtime](../../reference/runtime-rules.md)
- [Schema manifest: quy tắc truy cập](../../reference/manifest/schema.md#access-rules)
  và [shared access](../../reference/manifest/schema.md#shared-access)
- [Các bất biến bảo mật](../../reference/security/invariants.md)
- [Người dùng và vai trò](../../tasks/administer/users-and-roles.md)
- [Lệnh và trạng thái](../building-blocks/commands-and-states.md) và
  [File](../building-blocks/files.md)
- [ADR 0007](../../adr/0007-keycloak-authenticates-platform-authorizes.md)
