---
title: Định danh
description: Cách Keycloak xác thực con người và dịch vụ, và cách nền tảng biến token thành một caller đã biết và đang hoạt động.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Định danh

Keycloak là authenticator duy nhất. Nó sở hữu tài khoản, mật khẩu và đăng nhập,
đồng thời cấp access token cho realm `dxos`. Một token chứng minh caller là ai
và không chứng minh thêm điều gì: token không mang application role. Nền tảng
kiểm tra token trong mọi request, phản chiếu người dùng vào `core.users`, và từ
chối tài khoản bị vô hiệu hóa ở đó. Nền tảng quyết định vai trò và phòng ban,
không phải Keycloak ([ADR 0007](../../adr/0007-keycloak-authenticates-platform-authorizes.md)).

## Đăng nhập và request đầu tiên {#sign-in-and-the-first-request}

```mermaid
sequenceDiagram
    participant U as Browser (Workspace UI)
    participant KC as Keycloak (realm dxos)
    participant G as APISIX
    participant Z as dxos-authz
    participant DB as core.users, core.user_roles
    U->>KC: authorization code flow with PKCE (client dxos-portal)
    KC-->>U: access token (sub, email, name, aud dxos-runtime)
    U->>G: GET /api/auth/me, Bearer token
    G->>Z: forward
    Z->>Z: verify signature, issuer, audience, expiry
    Z->>DB: mirror identity (insert, or update email and name)
    DB-->>Z: status ACTIVE
    Z->>DB: read roles in force
    Z-->>U: identity and held roles
```

## Các client trong realm {#clients-in-the-realm}

| Client | Loại | Được dùng bởi |
| --- | --- | --- |
| `dxos-portal` | Public, authorization code với PKCE (`S256`); đã tắt password grant | Workspace UI, dành cho con người |
| `dxos-rag-worker`, `dxos-file-service` | Confidential, client credentials | Knowledge services; mỗi service hoạt động như một service identity cố định và không giữ business role |
| `dxos-directory` | Confidential, read-only (`view-users`) | `dxos-authz`, để liệt kê người trong realm; chỉ được tạo khi `KEYCLOAK_DIRECTORY_SECRET` được đặt |

Mọi token mà nền tảng chấp nhận đều mang audience `dxos-runtime`. Realm không
cho phép tự đăng ký và bảo vệ tài khoản khỏi nhiều lần nhập sai mật khẩu. Realm
được phát hành cùng sản phẩm cấp access token có thời hạn năm phút.

## Một service kiểm tra gì trong token {#what-a-service-checks-in-a-token}

Mỗi service chấp nhận token đều xác minh nó tại chỗ bằng signing key công khai
được realm xuất bản:

- chữ ký là RS256 với key nằm trong danh sách của realm;
- issuer là realm đã cấu hình và audience có chứa `dxos-runtime`;
- token nằm trong thời gian hiệu lực;
- subject là UUID.

Token đã xác minh tạo ra một principal: subject, email, tên hiển thị và liệu
Keycloak có xác minh email hay không. Khi kiểm tra thất bại, response là `401`.

## Bản phản chiếu trong `core.users` {#the-mirror-in-coreusers}

`core.users` là bản phản chiếu một chiều của identity trên Keycloak. `id` của
nó là subject trong token. `dxos-authz` insert dòng này trong request đầu tiên
của một người và cập nhật email cùng tên hiển thị khi token cho thấy thay đổi.
Các record và audit row tham chiếu `id` này, do đó một người giữ cùng một định
danh trên mọi ứng dụng.

Khi client `dxos-directory` được cấu hình, `dxos-authz` cũng đọc danh sách người
của realm sau mỗi `ACCOUNT_SYNC_INTERVAL` (mặc định 5 phút):

- người xuất hiện trước lần đăng nhập đầu tiên, để operator có thể cấp vai trò
  và phòng ban cho họ trước;
- tài khoản bị vô hiệu hóa hoặc xóa trong Keycloak trở thành `DISABLED`, còn tài
  khoản được kích hoạt lại trở thành `ACTIVE`. Mỗi thay đổi trạng thái là một
  audit row trong chain `core`, được ghi với acting role `identity_provider`;
- dòng không bao giờ bị xóa, vì các record và audit row tham chiếu đến nó.

Mọi service đều từ chối tài khoản `DISABLED`, bất kể token nói gì.
Capability service đọc bản phản chiếu nhưng không bao giờ ghi nó, do đó một
người được biết đến sau khi `dxos-authz` đã nhận một request của họ, điều được
cung cấp qua lời gọi `/api/auth/me` của UI khi đăng nhập.

## Định danh mà client không thể tự nhận {#identity-the-client-cannot-claim}

- Gateway loại bỏ `X-Hasura-User-Id` và `X-Hasura-Admin-Secret` khỏi mọi
  client request. Hasura chỉ nhận user id từ `dxos-authz`, nơi lấy nó từ token
  đã xác minh.
- Database trigger gán người tạo của bản ghi và phòng ban của nó từ định danh
  đã xác minh, không bao giờ từ request body.
- Người upload một [file](../building-blocks/files.md) là caller đã xác minh,
  và attachment chỉ có thể trỏ tới file do chính caller đó upload.
- Phòng ban của một người đến từ `cap_hr.staff`, được quản lý trong nền tảng;
  thuộc tính của Keycloak không quyết định nó.

## Định danh của service {#service-identities}

Workflow engine là service, không phải người. Nó không có đăng nhập Keycloak:
nó trình bày workflow service credential cho effect endpoint của cap-process —
gateway không định tuyến các endpoint này — và hoạt động như tài khoản nền tảng
giữ `role_workflow`. Schema nền tảng khởi tạo tài khoản đó và các tài khoản
knowledge service với địa chỉ dưới `dxos.internal`, còn directory sync không bao
giờ thay đổi trạng thái của chúng.

## Operator đầu tiên {#the-first-operator}

Một cài đặt mới không có ai được phép cấp vai trò. Tài khoản được nêu trong
`BOOTSTRAP_OPERATOR_EMAIL` trở thành platform operator trong lần đăng nhập đầu
tiên, một lần duy nhất, khi chưa ai giữ `role_operator`. Token phải mang
`email_verified: true`. Việc cấp vai trò là một audit row
(`BOOTSTRAP_OPERATOR`) trong chain `core`.

## Ví dụ: mua sắm {#example-procurement}

Tài khoản `an.nguyen` được tạo trong Keycloak, như `scripts/seed-demo.py` làm
cho bản demo. Với directory client được đặt, anh xuất hiện trong danh sách
người của operator trong vài phút. Operator `quan.tri` cấp cho anh
`role_procurement_requester` và, với tư cách HR administrator, đặt anh vào
Phòng Kinh doanh, cả hai đều trước khi anh đăng nhập. Trong lần đăng nhập đầu
tiên, UI gọi `/api/auth/me`; anh thấy ứng dụng mua sắm và có thể tạo request,
các request này cơ sở dữ liệu gắn subject và phòng ban của anh. Khi anh nghỉ
việc và tài khoản của anh bị vô hiệu hóa trong Keycloak, lần sync kế tiếp đánh
dấu anh là `DISABLED`. Các request và audit row của anh vẫn giữ định danh của
anh.

## Những bảo đảm bạn nhận được {#what-guarantees-you-get}

- Nền tảng chỉ chấp nhận token được realm ký cho audience `dxos-runtime`.
- Token không bao giờ cấp vai trò, và tài khoản bị vô hiệu hóa bị từ chối ngay
  cả khi có token hợp lệ.
- User id mà Hasura và cơ sở dữ liệu nhìn thấy đến từ token đã xác minh.
- Tài khoản không bao giờ bị xóa khỏi nền tảng, do đó lịch sử vẫn giữ actor.

## Giới hạn {#limits}

- Nền tảng không tạo tài khoản hoặc đặt lại mật khẩu. Bạn quản lý người trong
  Keycloak hoặc trong directory mà Keycloak liên kết.
- Nếu không có client `dxos-directory`, người chỉ được biết sau lần đăng nhập
  đầu tiên, và tài khoản bị vô hiệu hóa trong Keycloak ngừng hoạt động khi
  access token hiện tại hết hạn.
- Với directory client, thay đổi trạng thái đến nền tảng trong lần sync kế tiếp.

## Liên quan {#related}

- [Mô hình bảo mật](index.md), [Ủy quyền](authorization.md) và
  [Kiểm toán](audit.md)
- [Định danh, vai trò và phạm vi](../../reference/data-contracts/identity-and-roles.md)
- [Quy tắc runtime: định danh, vai trò và lệnh](../../reference/runtime-rules.md#identity-roles-and-commands)
- [Bảng dùng chung](../../reference/data-contracts/shared-tables.md)
- [Người dùng và vai trò](../../tasks/administer/users-and-roles.md)
- [Tích hợp UI: đăng nhập](../../tasks/develop/integrate-the-ui.md#1-sign-in)
- [ADR 0007](../../adr/0007-keycloak-authenticates-platform-authorizes.md)
