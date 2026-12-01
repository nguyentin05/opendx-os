---
title: Keycloak xác thực, nền tảng phân quyền
description: Định danh từ Keycloak và quyền truy cập hiệu lực được xác định từ core.user_roles.
diataxis: explanation
status: active
last_reviewed: 2026-11-13
source_reviewed: 2026-11-13
---

# ADR 0007: Keycloak xác thực, nền tảng phân quyền

- **Trạng thái:** Đã chấp thuận
- **Ngày:** 2026-11-13

## Bối cảnh {#context}

Các ứng dụng và capability sở hữu các vai trò (`core.roles`, do operator ghi dữ liệu), còn thông tin người nào nắm giữ vai trò nào được ghi trong `core.user_roles` và được những người sử dụng nền tảng phân công trong phạm vi phòng ban. Tuy nhiên, Hasura và cap-process lại lấy vai trò của bên gọi từ access token (`x-hasura-allowed-roles`, được điền từ một thuộc tính người dùng Keycloak có định dạng tự do). Do đó, thông tin phân quyền tồn tại ở hai nơi mà không có cơ chế nào bảo đảm chúng luôn đồng nhất.

Việc đồng bộ Keycloak có nghĩa là operator phải tạo mọi vai trò của ứng dụng trong Keycloak và đẩy mọi lượt phân công vai trò vào đó. Nếu thực hiện bằng cách nhập lại tệp realm, Keycloak sẽ phải khởi động lại (khoảng 20 giây không thể đăng nhập hoặc làm mới token). Khi ghi đè, thao tác này còn có thể làm mất người dùng và khóa ký. Thực hiện thông qua Keycloak Admin API sẽ tránh được việc khởi động lại, nhưng vẫn phải duy trì hai bản sao dữ liệu; ngoài ra, một vai trò đã bị thu hồi vẫn tiếp tục có hiệu lực cho đến khi token của bên gọi hết hạn.

### Cách Hasura xác định vai trò của bên gọi {#how-hasura-learns-the-callers-role}

Hasura áp dụng quyền trên hàng và cột của một vai trò, nhưng không quyết định ai nắm giữ vai trò đó. Hasura xác định ID người dùng và vai trò của bên gọi theo một trong hai cách:

| Chế độ Hasura | Nguồn cung cấp vai trò |
| --- | --- |
| JWT (`HASURA_GRAPHQL_JWT_SECRET`) | Các claims bên trong token đã ký (`x-hasura-allowed-roles`, `x-hasura-default-role`) |
| Webhook (`HASURA_GRAPHQL_AUTH_HOOK`) | Một endpoint HTTP mà Hasura gọi kèm theo các header của client; endpoint phản hồi `X-Hasura-User-Id` và `X-Hasura-Role`, hoặc trả về 401 để từ chối |

Nếu vai trò không nằm trong token thì không thể sử dụng chế độ JWT, và nền tảng phải cung cấp endpoint để webhook gọi đến.

## Quyết định {#decision}

1. **Keycloak chỉ thực hiện xác thực.** Keycloak quản lý tài khoản, mật khẩu, SSO, MFA và PKCE, đồng thời cấp access token chỉ chứa thông tin định danh: `sub`, email và name, với audience là `dxos-runtime`. Token không chứa vai trò ứng dụng. Tệp realm (`platform/keycloak/realm-export.json`) được sử dụng để khởi tạo realm và client public duy nhất của hệ thống; tệp này chỉ được nhập vào một kho dữ liệu trống. Tệp không liệt kê các vai trò ứng dụng và việc cài đặt một ứng dụng không bao giờ tác động đến Keycloak.

2. **Nền tảng thực hiện phân quyền.** `core.user_roles` là nơi duy nhất ghi nhận người nào nắm giữ vai trò nào. Một vai trò có hiệu lực khi đó là vai trò của nền tảng, vai trò thuộc một ứng dụng đang ở trạng thái `Ready`, hoặc vai trò thuộc một capability đã được bật.

3. **`dxos-authz` xử lý webhook của Hasura.** Hasura chạy ở chế độ webhook. Với mỗi yêu cầu, `dxos-authz` xác minh token Keycloak dựa trên các khóa được công bố của realm và chỉ chấp nhận vai trò được chỉ định trong `X-Hasura-Role` nếu bên gọi thực sự nắm giữ vai trò đó. Bên gọi chỉ nắm giữ đúng một vai trò có thể bỏ qua header này. Dịch vụ trả về `X-Hasura-User-Id` và `X-Hasura-Role`, sau đó Hasura áp dụng bộ lọc hàng (own, department, organization) và quyền truy cập cột tương ứng với vai trò đó. Các quyền được cấp sẽ được lưu vào cache theo từng người dùng trong khoảng thời gian `ROLE_CACHE_TTL` (mặc định 5 giây), do đó vai trò đã bị thu hồi sẽ ngừng có hiệu lực trong khoảng thời gian này mà không cần cấp token mới. `GET /api/auth/me` (thông qua gateway) trả về thông tin định danh và các vai trò của bên gọi để giao diện người dùng có thể cung cấp chức năng chuyển đổi vai trò.

4. **Các dịch vụ capability xác định vai trò bằng cùng một mã nguồn.** Một dịch vụ như cap-process liên kết với package mà `dxos-authz` được xây dựng từ đó và tự đọc `core.user_roles` thông qua kết nối riêng; dịch vụ không gọi `dxos-authz` qua HTTP và không bao giờ tin cậy các vai trò được gửi kèm trong yêu cầu. Kết nối của dịch vụ không được phép ghi vào `core.users`, vì vậy dịch vụ chỉ đọc bản sao đồng bộ (mục 5): một người dùng được hệ thống nhận diện sau khi `dxos-authz` tiếp nhận yêu cầu đầu tiên từ người đó. Lời gọi `/api/auth/me` của giao diện người dùng khi đăng nhập sẽ thực hiện việc này.

5. **`core.users` là bản sao đồng bộ một chiều của thông tin định danh từ Keycloak.** Trường `id` của bảng chính là subject trong token. `dxos-authz` thêm bản ghi khi người dùng gửi yêu cầu lần đầu và cập nhật email cùng tên hiển thị khi token cho thấy có thay đổi; dịch vụ không bao giờ thay đổi `status`. Keycloak là nơi duy nhất được phép ghi các cột định danh:
   - Không có thành phần nào khác được chỉnh sửa email hoặc tên hiển thị.
   - Tài khoản được vô hiệu hóa trong Keycloak và bản sao đồng bộ sẽ đánh dấu tài khoản đó là `DISABLED`.
   - Người dùng bị xóa trong Keycloak sẽ được đánh dấu là `DISABLED`, không bị xóa khỏi cơ sở dữ liệu, vì các bản ghi và mục kiểm toán vẫn tham chiếu đến người dùng đó.

   Thông tin phòng ban (`cap_hr.staff`) và vai trò vẫn được quản lý trong nền tảng, không bao giờ được ghi từ Keycloak. Việc đồng bộ các tài khoản đã bị vô hiệu hóa (và liệt kê những người dùng chưa từng đăng nhập để có thể phân công phòng ban và vai trò cho họ) được thực hiện định kỳ thông qua Keycloak Admin API bằng một service account chỉ có quyền đọc.

6. **Nguyên tắc đặc quyền tối thiểu.** `dxos-authz` kết nối bằng tài khoản `dxos_authz`, tài khoản này có thể đọc registry và các quyền được cấp, nhưng chỉ được phép ghi vào `core.users.email` và `display_name`. Đăng nhập bằng mật khẩu thông qua script bị vô hiệu hóa trên client được cung cấp (`directAccessGrantsEnabled: false`); các bài kiểm thử tự tạo client riêng thông qua Admin API.

7. **Workflow engine là một service caller, không phải người dùng.** Workflow engine không có tài khoản đăng nhập Keycloak. cap-process chấp nhận các lời gọi tác động của nó thông qua thông tin xác thực của dịch vụ workflow (`WORKFLOW_SERVICE_TOKEN`) và cho phép dịch vụ hoạt động dưới danh nghĩa một tài khoản nền tảng nắm giữ `role_workflow`. Tài khoản này được khởi tạo bởi schema của nền tảng và là bản ghi duy nhất trong `core.users` không phải bản sao đồng bộ từ một danh tính Keycloak. Thông tin xác thực này chỉ được sử dụng tại các endpoint tác động, vốn không được gateway định tuyến đến; đồng thời, một tác động chỉ được phép thực hiện những gì các ứng dụng đã cài đặt khai báo ([triển khai workflow](../reference/api/events.md#workflow-deployment)).

8. **Operator phân công vai trò thông qua `dxos-authz`.** Người dùng nắm giữ vai trò nền tảng `role_operator` có thể liệt kê tài khoản, vai trò và cấp hoặc thu hồi một vai trò (`/api/auth/users`, `/api/auth/roles`, `/api/auth/users/{id}/roles/{role}`). `dxos-authz` vẫn không có quyền ghi trực tiếp vào `core.user_roles`: dịch vụ gọi `core.grant_role` và `core.revoke_role` để thực hiện thay đổi cùng với bản ghi kiểm toán tương ứng trong chuỗi `core` bằng một transaction duy nhất; các hàm này từ chối mọi kết nối khác. `role_workflow` không bao giờ được phân công cho một cá nhân, và operator không thể tự thu hồi `role_operator` của chính mình. Một bản cài đặt mới chưa có operator, vì vậy tài khoản có email được chỉ định bởi `BOOTSTRAP_OPERATOR_EMAIL` sẽ trở thành operator trong lần đăng nhập đầu tiên, đúng một lần, khi chưa có ai nắm giữ vai trò này. Token phải chứa `email_verified: true`, và người dùng không thể tự chỉnh sửa email hoặc tên của mình trong Keycloak.

## Vị trí của `dxos-authz` {#where-dxos-authz-sits}

`dxos-authz` là hạ tầng nền tảng Tier 1, nằm cùng tầng với Keycloak, APISIX và Hasura. Đây không phải là một capability: dịch vụ không có hành vi nghiệp vụ thuộc miền cụ thể, mọi ứng dụng đều phụ thuộc vào dịch vụ này dù có sử dụng capability nào hay không, và dịch vụ phải luôn hoạt động ngay cả khi tất cả capability đều bị vô hiệu hóa.

```text
Before:  UI --token with roles--> APISIX --/v1/graphql--> Hasura   (role read from the token)

After:   UI --identity token--> APISIX --/v1/graphql--> Hasura --webhook--> dxos-authz --> core.user_roles
         UI --identity token--> APISIX --/api/auth/me------------------> dxos-authz
         UI --identity token--> APISIX --/api/cap/process/*--> cap-process (same package, linked in) --> core.user_roles
```

Keycloak xác định bên gọi là ai; `dxos-authz` xác định vai trò nào của bên gọi được áp dụng cho yêu cầu này; Hasura và cap-process thực thi những gì vai trò đó được phép xem và thực hiện.

Mã nguồn của dịch vụ hiện nằm trong Go module `capabilities/` (`cmd/dxos-authz`, `internal/authz`, cùng với phần xác minh token trong `internal/auth`), chỉ nhằm mục đích để cap-process và `dxos-authz` dùng chung một phần triển khai mà không cần tạo module mới. Đây chỉ là giải pháp đóng gói tạm thời, không phải là sự phân định tầng kiến trúc. Việc chuyển cả hai package sang một module của nền tảng để các dịch vụ capability có thể import là công việc tiếp theo và không làm thay đổi hành vi.

## Hệ quả {#consequences}

- Việc cài đặt, nâng cấp hoặc gỡ bỏ một ứng dụng không bao giờ khiến Keycloak phải khởi động lại hoặc cấu hình lại.
- Việc cấp hoặc thu hồi vai trò có hiệu lực trong vòng vài giây và được ghi nhận (`granted_by`) tại nơi lưu trữ các dữ liệu khác của tổ chức.
- `dxos-authz` nằm trên đường xử lý của mọi yêu cầu GraphQL. Dịch vụ có quy mô nhỏ, không lưu trạng thái ngoài cache ngắn hạn và được kiểm tra tình trạng hoạt động. Nếu dịch vụ ngừng hoạt động hoặc không thể kết nối đến cơ sở dữ liệu, các yêu cầu GraphQL sẽ bị từ chối theo hướng an toàn. Mỗi yêu cầu phát sinh một lời gọi HTTP nội bộ; mỗi lần cache miss phát sinh thêm một truy vấn có sử dụng index.
- Hasura gọi webhook khi một kết nối subscription bắt đầu. Phản hồi của webhook chứa `Cache-Control: max-age=60`, vì vậy Hasura đóng WebSocket sau một phút và client phải xác thực lại. Nhờ đó, vai trò đã bị thu hồi hoặc tài khoản đã bị vô hiệu hóa sẽ mất quyền sử dụng subscription đang mở trong khoảng thời gian này.
- Hasura chỉ sử dụng một chế độ xác thực; cấu hình chế độ JWT được loại bỏ.
- cap-process phải ngừng đọc vai trò từ các claims trong token như một phần của quá trình chuyển đổi sang mô hình theo phạm vi ứng dụng (issues #29 và #31). Cho đến khi hoàn tất, các endpoint đã xác thực của dịch vụ sẽ từ chối những token mới.
- Người dùng sẽ tồn tại trong `core.users` kể từ yêu cầu đầu tiên. Với client Keycloak chỉ có quyền đọc `dxos-directory` (chỉ có quyền `view-users`), `dxos-authz` cũng đồng bộ danh sách người dùng trong realm vài phút một lần và mỗi khi operator liệt kê tài khoản. Nhờ đó, vai trò và phòng ban có thể được phân công trước lần đăng nhập đầu tiên (#23, #188). Tài khoản bị vô hiệu hóa hoặc xóa trong Keycloak sẽ chuyển thành `DISABLED` trong `core.users` (không bị xóa) và bị từ chối truy cập. Chỉ một lần đồng bộ đọc đầy đủ mới có thể vô hiệu hóa tài khoản; các service account của chính nền tảng không bao giờ bị thay đổi. Người dùng vẫn chỉ được tạo trong Keycloak hoặc trong hệ thống thư mục mà Keycloak liên kết; nền tảng không bao giờ ghi dữ liệu vào những nơi đó.

## Các phương án đã cân nhắc {#alternatives-considered}

- **Nhập lại tệp realm khi một ứng dụng được đăng ký.** Phương án này yêu cầu khởi động lại và làm mất trạng thái trong thời gian chạy. Bị từ chối.
- **Operator đồng bộ vai trò và các lượt phân công vào Keycloak thông qua Admin API, đồng thời giữ Hasura ở chế độ JWT.** Phương án này không cần khởi động lại, nhưng phải duy trì hai bản sao cần được đối soát và việc thu hồi quyền phải chờ đến khi token hết hạn. Bị từ chối để ưu tiên một nguồn dữ liệu duy nhất.
- **Keycloak protocol mapper đọc cơ sở dữ liệu của nền tảng.** Phương án này cần một Java SPI tùy chỉnh được triển khai bên trong Keycloak và khiến Keycloak phụ thuộc vào schema của nền tảng. Bị từ chối.
- **Cung cấp webhook từ cap-process.** Phương án này giúp tiết kiệm một container, nhưng mọi yêu cầu GraphQL của mọi ứng dụng khi đó đều phụ thuộc vào một capability Tier 2, kể cả các ứng dụng không sử dụng workflow. Phân quyền thuộc trách nhiệm của nền tảng. Bị từ chối.
- **Gateway plugin tra cứu vai trò và chèn các header Hasura.** APISIX sẽ cần quyền truy cập cơ sở dữ liệu và logic bảo mật được viết dưới dạng Lua plugin; Hasura cũng phải tin cậy các header được thiết lập từ phía trước thay vì tự xác minh. Phương án này khó kiểm thử và khó đánh giá hơn. Bị từ chối.
- **Sử dụng một vai trò Hasura dùng chung, chỉ quyết định quyền truy cập thông qua bộ lọc hàng.** Quyền của Hasura được cấu hình theo từng vai trò. Việc gộp các vai trò sẽ làm mất quyền truy cập cột riêng theo từng vai trò và khiến mọi bộ lọc phải tra cứu các quyền được cấp cho bên gọi. Bị từ chối.