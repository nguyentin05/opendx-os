---
title: Mặt phẳng điều khiển
description: Operator, reconcile, quy tắc nâng cấp và Kubernetes controller.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Mặt phẳng điều khiển

`dxos-operator` là control plane. Công cụ này biến các gói ứng dụng thành bảng
cơ sở dữ liệu, grant, Hasura metadata, Kestra flow và một registry row đã công bố.
Công cụ hoạt động ngoài luồng: không request của người dùng nào phải chờ nó, và
các ứng dụng đã cài đặt tiếp tục phục vụ ngay cả khi công cụ đang dừng.

Công cụ dòng lệnh `dxos-operator` cung cấp `validate`, `plan`, `apply`,
`reconcile`, `export-crd` và `version`
([command reference](../../reference/cli/dxos-operator.md)).
`validate` và `plan` không có tác dụng phụ. Trong Compose, dịch vụ
`operator` chạy `reconcile --dir /apps` mỗi 30 giây theo mặc định
(`OPERATOR_RECONCILE_INTERVAL`). Một lệnh xác minh audit chưa được triển khai.
Các runtime consumer đọc cấu hình đã công bố mà không gọi Operator cho từng
request.

## Tại sao control plane tách biệt {#why-the-control-plane-is-separate}

Việc tạo DDL và quyền là chậm, cần thông tin xác thực của quản trị viên và có
thể thất bại giữa chừng. Giữ công việc này ngoài request path nghĩa là:

- các runtime service kết nối bằng các database role không thể thay đổi schema,
  trong khi chỉ Operator nắm quyền làm việc đó;
- một thay đổi thất bại hoặc bị gián đoạn không bao giờ để người dùng ở một
  phiên bản được áp dụng một nửa, vì chỉ apply hoàn tất mới công bố một registry
  row mới;
- cùng một planner và applier phục vụ công cụ dòng lệnh, vòng lặp Compose và
  Kubernetes controller.

## Cách một apply chạy {#how-one-apply-runs}

```mermaid
sequenceDiagram
    autonumber
    participant OP as Operator
    participant DB as PostgreSQL
    participant H as Hasura
    participant K as Kestra

    OP->>DB: take the apply lock (one apply at a time)
    OP->>DB: record the attempt in core.app_deployments (Applying)
    OP->>DB: compare live tables with the manifest
    alt incompatible change
        OP->>DB: attempt Failed, last_error set, previous version still Ready
    else compatible
        OP->>H: export a metadata snapshot
        OP->>DB: run DDL, revoke grants the plan does not declare
        OP->>H: drop undeclared permissions, apply declared metadata
        Note over OP,H: on error, restore the snapshot and record Failed
        OP->>DB: one transaction: core.apps Ready, roles, capabilities, attempt Ready
        OP->>K: deploy the declared flows, record them in core.app_workflows
    end
```

Một lần cài đặt đầu tiên ghi registry row `core.apps` với trạng thái `Applying`
và kết thúc ở `Ready` hoặc `Failed`. Một lần nâng cấp giữ registry row ở trạng
thái `Ready` của phiên bản trước cho đến khi transaction cuối cùng được commit;
một lỗi ghi `last_error` và để phiên bản cũ tiếp tục phục vụ. Các apply từ nhiều
Operator được tuần tự hóa trên một PostgreSQL advisory lock duy nhất, nên không
có hai apply nào chen chúc grant hoặc metadata.

## Reconcile {#reconcile}

Reconcile dùng tập manifest đang hoạt động để thêm cấu hình còn thiếu và thu hồi
cấu hình thừa trong các tài nguyên và vai trò được quản lý. Khi nhiều ứng dụng
dùng chung `core.*`, tổng quyền của chúng phải vẫn hợp lệ: reconcile một ứng dụng
không được xóa grant của ứng dụng khác.

Operator lập kế hoạch các tài nguyên toàn cục (bảng miền, trigger, Hasura
metadata) từ các định nghĩa ứng dụng đang hoạt động trong `core.apps`, không
phải từ một registry deployment đơn lẻ. Việc bỏ công bố một ứng dụng không xóa
grant của ứng dụng khác.

Trong Compose, mỗi lượt cài riêng từng gói mới hoặc thay đổi, nên một gói bị
từ chối không làm chậm các gói khác. Vòng lặp thử lại gói bị từ chối nhưng chưa
thay đổi sau 10 phút. Lượt tiếp theo gỡ cài đặt một ứng dụng đã cài đặt nếu
gói của ứng dụng đó bị xóa khỏi thư mục, trừ khi một gói nào đó trong thư mục
không hợp lệ, vì một gói không đọc được có thể là ứng dụng đã cài đặt đang được
chỉnh sửa.

Trước khi apply, Operator so sánh từng bảng miền trực tiếp với manifest của nó.
Một cột nullable mới tự động hội tụ; thay đổi type hoặc nullability, cột bắt
buộc mới hoặc cột trực tiếp không được khai báo sẽ chặn việc công bố bằng một
lỗi có cấu trúc trong khi phiên bản trước tiếp tục phục vụ. Một state bị xóa
nhưng vẫn được bản ghi sử dụng cũng bị từ chối theo cách tương tự. CHECK
constraint chưa được so sánh.

## Quản trị AI {#ai-administration}

Operator không quản lý AI provider và model. Một platform operator hiện tại
(`role_operator`) quản lý provider của cài đặt, revision model bất biến, slot
đang hoạt động và hai công tắc knowledge hosted trong Workspace AI Management,
còn runtime Tier 2 áp dụng các quyết định đó tại thời điểm dispatch. Operator
công bố knowledge policy của từng ứng dụng cùng registry row của ứng dụng;
bản thân tài liệu được tải lên tại runtime, không được đóng gói trong gói ứng
dụng. Xem [hướng dẫn quản trị AI](../../tasks/administer/ai-models.md).

## Cài đặt, nâng cấp và gỡ cài đặt {#install-upgrade-and-uninstall}

Sau khi DDL và Hasura metadata của ứng dụng thành công, install ghi registry row
`core.apps` (`Ready`), các vai trò của nó trong `core.roles` và các năng lực của
nó trong `core.app_capabilities` trong cùng một transaction.
`core.app_deployments` ghi lại từng lần thử. Một lần nâng cấp thất bại giữ
phiên bản trước ở trạng thái `Ready` và ghi `last_error`; một lần cài đặt đầu
tiên thất bại để registry row ở trạng thái `Failed`.

Một lần nâng cấp có thể thêm bảng, cột nullable hoặc state. Một bảng không còn
được khai báo sẽ mất quyền Hasura nhưng giữ nguyên các dòng. Thay đổi type hoặc
nullability, cột bắt buộc mới, cột không còn được khai báo hoặc state bị xóa
nhưng vẫn được bản ghi sử dụng đều làm từ chối nâng cấp.

Uninstall đánh dấu registry row là `Removed`, xóa quyền Hasura, ngừng knowledge
đóng gói, giải phóng năng lực và xóa các flow của ứng dụng. Uninstall giữ lại
bảng miền, dữ liệu, vai trò và phân công vai trò. Gateway route là tĩnh
(`platform/apisix/apisix.yaml`) và không thay đổi theo từng ứng dụng. Xóa dữ liệu
miền là một thao tác riêng, yêu cầu retention policy rõ ràng và phạm vi được ủy
quyền.

## Ví dụ: nâng cấp procurement {#example-upgrading-procurement}

Procurement `0.3.0` đã được cài đặt và đang phục vụ. Một developer thêm cột
nullable `delivery_date` vào `domain.procurement_requests`, liệt kê cột đó trong
`insert` và `update` của requester, trong `ui.formFields`, rồi tăng version.
`dxos-operator plan` in ra DDL và quyền được tạo ra mà không thay đổi gì.
Lượt reconcile tiếp theo thêm cột, áp dụng các quyền mới và công bố định nghĩa;
từ đó App Shell hiển thị trường này trên form request.

Nếu developer thay `quoted_amount` từ `numeric(14,2)` thành `text`, phép so
sánh trước apply sẽ từ chối gói với một lỗi có cấu trúc. Requester, manager và
finance tiếp tục hoạt động trên `0.3.0`, và `core.app_deployments` hiển thị lần
thử thất bại.
[Nâng cấp một ứng dụng](../../tasks/develop/upgrade-an-application.md) mô tả
các bước.

## Kubernetes controller {#kubernetes-controller}

Trên Kubernetes, binary `dxos-controller` reconcile các tài nguyên
`DXApplication` ở cấp cụm bằng cùng planner và applier với công cụ dòng lệnh
`dxos-operator` và báo tiến độ trong status condition
([ADR 0004](../../adr/0004-kubernetes-crd-operator.md)). Xem
[Triển khai trên Kubernetes](../../tasks/operate/deploy-kubernetes.md). Công cụ
dòng lệnh vẫn hoạt động mà không cần cụm.

Một resource ghi đè khoảng thời gian sửa chữa drift của controller (mặc định
5 phút, `--requeue-interval`) bằng `spec.interval` và tạm dừng reconcile của
riêng nó bằng `spec.suspend`; xóa một resource đang tạm dừng vẫn tiếp tục chạy,
vì vậy một lần gỡ cài đặt không bị trì hoãn. Việc đặt hoặc thay đổi annotation
`dxos.io/reconcileAt` yêu cầu reconcile ngay lập tức, và
`status.lastHandledReconcileAt` báo giá trị đã được xử lý.
`--reconciliation-timeout` (mặc định 10 phút) giới hạn một reconcile
(converge hoặc uninstall), và controller phát ra transition dưới dạng Kubernetes
event. Reconcile thất bại thử lại tối đa mười lần, cách nhau một giây, sau đó
backoff thành một lần thử mỗi phút khi lỗi vẫn được báo trong condition.
`--concurrency` cho phép controller reconcile nhiều resource cùng lúc, và các
apply của chúng được tuần tự hóa trên database lock.

## Sửa chữa drift {#drift-repair}

Mỗi reconcile, bao gồm periodic requeue của resource `Ready` và mỗi lượt
`reconcile` trong Compose, so sánh cài đặt với kế hoạch theo cả hai hướng.
Nó bao phủ Hasura metadata (bảng được theo dõi, relationship và permission) và
PostgreSQL privilege trên bảng của ứng dụng:

- một permission hoặc grant đã khai báo nhưng bị thiếu, hoặc một permission
  khác với kế hoạch, sẽ được áp dụng lại;
- trên bảng ứng dụng, một Hasura permission cho một role hoặc thuộc loại mà kế
  hoạch không khai báo sẽ bị xóa;
- trên bảng ứng dụng, một privilege không được kế hoạch khai báo, do bất kỳ role
  nào khác chủ bảng nắm giữ (`PUBLIC` cũng được tính), sẽ bị thu hồi, cùng với
  grant option. Column privilege cũng được so sánh.

Chỉ grant trong kế hoạch mới được áp dụng trên bảng ứng dụng, vì vậy một role
mà kế hoạch không biết sẽ mất privilege trên đó. Bảng Core dùng chung và bảng
năng lực không được so sánh. Khi registry đã giữ định nghĩa, phép kiểm tra tốn
một metadata export và một catalog query cho mỗi reconcile, và chỉ sự khác biệt
mới kích hoạt apply. Mỗi lần sửa chữa được ghi log (`repairing drift` và
`repaired drift`, kèm object và privilege của từng khác biệt) và ghi thành
`DriftRepaired` event. Các lần sửa chữa lặp lại của một resource tạo thành một
event series giữ lại ghi chú của lần sửa chữa đầu tiên; log nêu tên từng lần
sửa chữa.

Cùng các lượt đó giữ Kestra đồng bộ: chúng khôi phục flow bị xóa, vô hiệu hóa
hoặc chỉnh sửa trong engine theo định nghĩa được ghi trong
`core.app_workflows`.

## Những đảm bảo bạn nhận được {#what-guarantees-you-get}

- Người dùng nhận được hoặc phiên bản đã công bố trước hoặc phiên bản mới,
  không bao giờ nhận được một kế hoạch được áp dụng một nửa.
- Operator từ chối thay đổi schema không tương thích trước khi thay đổi gì.
- Lượt tiếp theo sửa chữa permission và grant bị lệch khỏi manifest theo cả hai
  hướng.
- Gỡ cài đặt không bao giờ xóa dữ liệu miền.

## Giới hạn {#limits}

- DDL chạy trước transaction cuối. Nếu một bước sau thất bại, các bảng hoặc cột
  đã thêm vẫn còn ở cơ sở dữ liệu, không được phiên bản trước sử dụng; Hasura
  metadata được khôi phục từ snapshot.
- CHECK constraint không được so sánh, vì vậy thay đổi `check` trong manifest
  không được phát hiện là drift.
- Bảng Core dùng chung và bảng năng lực nằm ngoài phạm vi sửa chữa drift.
- Không có bước migration dữ liệu: thay đổi cần migration sẽ bị từ chối chứ
  không được chuyển đổi.

## Liên quan {#related}

- [Manifest lifecycle](../../reference/manifest/lifecycle.md) để xem chính xác
  các state và hành động từ chối
- [command reference của `dxos-operator`](../../reference/cli/dxos-operator.md)
- [Nâng cấp một ứng dụng](../../tasks/develop/upgrade-an-application.md) và
  [Xử lý sự cố](../../tasks/operate/troubleshooting.md#an-application-is-missing-or-not-ready)
- [Các ứng dụng](../building-blocks/applications.md)
