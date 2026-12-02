---
title: Mô hình bảo mật
description: Cách danh tính, phân quyền, tính toàn vẹn dữ liệu và kiểm toán phối hợp với nhau, và tầng nào thực thi từng phần.
diataxis: explanation
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-12-02
---

# Mô hình bảo mật

OpenDX-OS tách xác thực khỏi phân quyền. Keycloak xác định người gọi là ai.
Nền tảng quyết định, ở mọi yêu cầu, vai trò mà người gọi đang thực thi và vai trò
đó được phép đọc hoặc thay đổi gì. `cap-process` so sánh phiên bản mà lệnh mong
đợi với phiên bản đã lưu. Sau đó, các trigger cơ sở dữ liệu ghi nhận người thực
hiện thay đổi, tăng phiên bản và ghi hàng kiểm toán trong cùng giao dịch.

## Các tầng của một yêu cầu {#the-layers-of-one-request}

```mermaid
flowchart LR
    C["Client<br/>(Workspace UI)"] -- "bearer token +<br/>X-Hasura-Role" --> G["APISIX gateway<br/>rate limits, strips<br/>identity headers"]
    G --> H["Hasura<br/>row and column permissions"]
    G --> P["cap-process, cap-hr, cap-ai<br/>verify token, resolve role,<br/>check the request"]
    H -- "auth webhook" --> Z["dxos-authz<br/>verify token, resolve role"]
    Z -- "core.user_roles" --> DB
    H --> DB[("PostgreSQL<br/>triggers: owner, department,<br/>version, audit")]
    P -- "core.user_roles,<br/>checked writes" --> DB
    Z & P -- "signing keys" --> KC["Keycloak<br/>realm dxos"]
```

| Tầng | Quyết định | Trang |
| --- | --- | --- |
| Keycloak | Người gọi là ai: tài khoản, mật khẩu, đăng nhập, token | [Danh tính](identity.md) |
| Gateway | Route nào tồn tại, kích thước yêu cầu, giới hạn tần suất theo địa chỉ khách; loại bỏ header danh tính mà khách không được đặt | [Phân quyền](authorization.md#the-gateway) |
| `dxos-authz` và dịch vụ khả năng | Token có hợp lệ không và người gọi đang thực thi vai trò nào, dựa trên `core.user_roles` hiện tại | [Phân quyền](authorization.md) |
| Hasura và dịch vụ khả năng | Vai trò đó được đọc và thay đổi những gì: bảng, cột, hàng, lệnh | [Phân quyền](authorization.md) |
| PostgreSQL | Ai tạo bản ghi, bộ phận, phiên bản và hàng kiểm toán | [Quyền sở hữu và phiên bản](../data/ownership-and-versions.md), [Kiểm toán](audit.md) |

Cổng không xác thực token. `dxos-authz` xác thực token cho Hasura, còn
`cap-process`, `cap-hr` và `cap-ai` lần lượt xác thực token cho các route của
mình. `cap-process` và `cap-hr` phân giải vai trò bằng cùng mã với
`dxos-authz`, mã này tái sử dụng quyền được cấp của người dùng trong tối đa
`ROLE_CACHE_TTL` (mặc định 5 giây); `cap-ai` kiểm tra trong cơ sở dữ liệu ở mỗi
yêu cầu.

## Danh tính {#identity}

Keycloak là authenticator duy nhất. Token của nó chỉ mang danh tính: subject,
email, name và audience `dxos-runtime`. Nền tảng ánh xạ từng người vào
`core.users` và từ chối tài khoản `DISABLED`. Chi tiết có trong
[Danh tính](identity.md).

## Phân quyền {#authorization}

Người gọi nêu tên vai trò mà họ thực thi trong `X-Hasura-Role`. Vai trò chỉ được
chấp nhận khi `core.user_roles` cấp vai trò đó, và dữ liệu quyền được đọc sớm
nhất `ROLE_CACHE_TTL` (mặc định 5 giây). Một vai trò được nêu trong header,
token claim hoặc phần thân yêu cầu chỉ là một yêu cầu, không phải là quyền được
cấp ([ADR 0007](../../adr/0007-keycloak-authenticates-platform-authorizes.md)).
Một platform operator, tức người nắm giữ vai trò nền tảng `role_operator`, cấp
và thu hồi vai trò qua `dxos-authz`, và mỗi thay đổi đều được kiểm toán. Hasura
thực thi quyền theo từng bảng, thao tác, vai trò, hàng và cột; `cap-process`
lặp lại các kiểm tra cho mọi lệnh. Chi tiết có trong
[Phân quyền](authorization.md).

## Phạm vi {#scope}

Một cài đặt phục vụ một tổ chức. Cô lập dựa trên ứng dụng và, với các ứng dụng
kích hoạt `cap-hr`, dựa trên bộ phận; Operator từ chối phạm vi `department`
trong ứng dụng không có `cap-hr`. Mỗi vai trò ứng dụng khai báo một phạm vi cho
từng thao tác: `own` (các bản ghi do người gọi tạo), `department` (các bản ghi
của bộ phận người gọi) hoặc `organization`. Một `recordFilter` trong quy tắc
truy cập thu hẹp phạm vi đó, ví dụ bỏ qua các bản ghi không ở trạng thái
`DRAFT`. Máy chủ ghi `created_by` và `org_unit_id`; khách hàng không thể đặt
hoặc thay đổi chúng. Xem
[Phân quyền](authorization.md#scopes) và
[danh tính, vai trò và phạm vi](../../reference/data-contracts/identity-and-roles.md).

## Hai loại bộ lọc bản ghi {#two-kinds-of-record-filter}

Cùng cú pháp `recordFilter` xuất hiện ở hai nơi, với hai tác dụng:

| Khai báo tại | Tác dụng | Từ chối |
| --- | --- | --- |
| Quy tắc truy cập của vai trò | Thu hẹp phạm vi của vai trò: bản ghi ngoài phạm vi trở nên vô hình | GraphQL không trả hàng; lệnh hoặc lời gọi lịch sử trả về `404`, nên không tiết lộ bản ghi có tồn tại hay không |
| Một lệnh | Hạn chế chính lệnh đó trên các bản ghi mà vai trò đã thấy | `403`: người gọi có thể thấy bản ghi nhưng không được chạy lệnh này trên bản ghi |

`cap-process` kiểm tra theo thứ tự đó: trước tiên xem vai trò có được nhìn thấy
bản ghi hay không (`404`), sau đó kiểm tra bộ lọc riêng của lệnh (`403`). Mỗi
ứng dụng khai báo bộ lọc bản ghi trong manifest của mình. Nền tảng thực thi những
gì manifest khai báo; nền tảng không có quy tắc tự phê duyệt nội sẵn.

## Tính toàn vẹn {#integrity}

Một thay đổi trạng thái, kiểm tra phiên bản, hàng kiểm toán, sự kiện outbox và
receipt lệnh được commit cùng nhau. Một `expected_version` cũ trả về `409` và
không ghi gì. Chi tiết có trong
[Quyền sở hữu và phiên bản](../data/ownership-and-versions.md).

## Kiểm toán {#audit}

Mọi thay đổi dữ liệu ứng dụng đều ghi một hàng kiểm toán trong cùng giao dịch
của chính ứng dụng, trong chuỗi của ứng dụng đó. Cấp và thu hồi vai trò, thay đổi
bộ phận và thay đổi trạng thái tài khoản tham gia một chuỗi `core` riêng. Các
hàng kiểm toán chỉ cho phép thêm và được liên kết bằng hash. Đọc và yêu cầu bị
từ chối không ghi hàng kiểm toán. Quản trị model và mọi lần gọi model đều được
ghi trong bảng riêng của `cap-ai`; ledger gọi model lưu mục đích, revision model,
kết quả và số lượng token, đồng thời không lưu nội dung prompt hay câu trả lời.
Người dùng ứng dụng xem lịch sử của bản ghi khi vai trò của họ được phép đọc bản
ghi đó; chỉ cơ sở dữ liệu mới có thể đọc toàn bộ log. Chi tiết có trong
[Kiểm toán](audit.md).

## Ví dụ: mua sắm {#example-procurement}

Ứng dụng mua sắm có ba vai trò nghiệp vụ. Một người yêu cầu (phạm vi `own`) tạo
và gửi các yêu cầu của mình. Một quản lý (phạm vi `department`) xem các yêu cầu
đã gửi của bộ phận mình và phê duyệt chúng. Tài chính (phạm vi `organization`)
xem các yêu cầu sau khi gửi và phê duyệt ngân sách. Vai trò thứ tư,
`role_procurement_knowledge_manager`, duy trì thư viện tri thức của ứng dụng và
không có quyền truy cập vào các yêu cầu.

Khi quản lý mở danh sách, Hasura hỏi `dxos-authz` xem ông ta có đang nắm
`role_procurement_manager` hay không, rồi chỉ trả về các yêu cầu không ở trạng
thái nháp của bộ phận ông ta. Một yêu cầu thuộc bộ phận khác nằm ngoài phạm vi
của ông ta, nên việc phê duyệt yêu cầu đó bằng id trả về `404`. Manifest mua
sắm khai báo bộ lọc lệnh
`created_by: {_neq: X-Hasura-User-Id}` trên cả `approve` và `approve_budget`,
do đó `cap-process` từ chối bằng `403` khi quản lý tự phê duyệt yêu cầu do chính
mình tạo, và cũng áp dụng tương tự cho tài chính. Hàng kiểm toán của lần phê
duyệt ghi người phê duyệt, vai trò mà người đó thực thi và lệnh.

## Những gì được bảo đảm {#what-guarantees-you-get}

- Backend phân quyền mọi yêu cầu theo các gán vai trò hiện tại; token và header
  khách hàng chỉ nêu một vai trò để kiểm tra.
- Bản ghi nằm ngoài phạm vi của người gọi không hiển thị. GraphQL không trả về
  hàng nào, và lệnh hoặc lệnh lịch sử trả về `404`.
- Máy chủ đặt danh tính, quyền sở hữu, bộ phận, trạng thái và phiên bản.
- Mọi thay đổi dữ liệu ứng dụng và mọi thay đổi vai trò đều để lại hàng kiểm toán
  nêu tên tác nhân và vai trò đang thực thi.

## Giới hạn {#limits}

- Một cài đặt phục vụ một tổ chức; không có cô lập tenant bên trong cài đặt.
- Các phạm vi là `own`, `department` và `organization`. Một phạm vi bộ phận chỉ
  bao phủ một bộ phận, không bao gồm các bộ phận nằm dưới nó.
- Một bộ lọc bản ghi so sánh các cột của một bản ghi. Nó không thể yêu cầu hai
  người khác nhau cho hai bước của một quy trình: người nắm cả vai trò quản lý
  và vai trò tài chính có thể phê duyệt cả hai bước của yêu cầu do người khác
  tạo, nên hãy gán các vai trò đó cho những người khác nhau.
- Chuỗi kiểm toán phát hiện một hàng đã thay đổi so với đầu chuỗi đã biết.
  Neo checkpoint có chữ ký bên ngoài PostgreSQL là yêu cầu chưa được triển khai.
- [Chưa được triển khai](../architecture/index.md#not-yet-implemented) liệt kê
  những phần còn thiếu này và các phần thiếu khác, chẳng hạn high availability.

## Liên quan {#related}

- [Danh tính](identity.md), [Phân quyền](authorization.md) và
  [Kiểm toán](audit.md)
- [Bảo mật và nghiệm thu](../../reference/security/index.md): bất biến và
  kịch bản chấp nhận
- [Quy tắc runtime](../../reference/runtime-rules.md)
- [ADR 0005](../../adr/0005-department-and-application-data-model.md) và
  [ADR 0007](../../adr/0007-keycloak-authenticates-platform-authorizes.md)
- [Người dùng và vai trò](../../tasks/administer/users-and-roles.md)
- [Tệp](../building-blocks/files.md): quarantine, scanning và ai được phép đọc
  một tệp
- [Danh sách kiểm tra production](../../tasks/operate/production-checklist.md)
