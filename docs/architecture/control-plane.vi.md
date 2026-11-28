---
title: Mặt phẳng điều khiển
description: Operator, cơ chế đồng bộ và điều chỉnh trạng thái, các quy tắc nâng cấp và Kubernetes controller.
diataxis: explanation
audience: [platform-developer, operator]
status: active
owner: platform
last_reviewed: 2026-11-24
---

# Mặt phẳng điều khiển

`dxos-operator` là mặt phẳng điều khiển. Công cụ này lập kế hoạch và áp dụng cấu hình ứng dụng theo cơ chế ngoài luồng (out of band); nó không nằm trên luồng xử lý yêu cầu đồng bộ.

CLI `dxos-operator` cung cấp các lệnh `validate`, `plan`, `apply`, `reconcile`, `export-crd` và `version` ([Tài liệu tham chiếu CLI](../reference/cli/dxos-operator.vi.md)). Các lệnh `validate` và `plan` không tạo ra bất kỳ tác động phụ nào. Trong môi trường Compose, dịch vụ `operator` chạy lệnh `reconcile --dir /apps --interval 30s`; một gói ứng dụng bị xóa khỏi thư mục sẽ được gỡ cài đặt trong lần chạy tiếp theo. Lệnh xác minh kiểm toán hiện chưa được triển khai. Cấu hình trải qua các trạng thái `Pending -> Applying -> Ready | Failed`, kèm theo phiên bản manifest và thông tin lỗi có cấu trúc. Chỉ cấu hình ở trạng thái sẵn sàng mới được công bố; nếu quá trình cập nhật thất bại, phiên bản trước đó vẫn tiếp tục được sử dụng. Các thành phần sử dụng tại thời điểm thực thi đọc cấu hình đã công bố mà không cần gọi Operator trong từng yêu cầu.

## Đồng bộ và điều chỉnh trạng thái (Reconcile)

Reconcile bổ sung các cấu hình còn thiếu và thu hồi những cấu hình vượt quá trong phạm vi tài nguyên và vai trò do hệ thống quản lý, dựa trên tập manifest đang hoạt động. Nhiều ứng dụng cùng sử dụng `core.*` phải có các quyền hợp lệ khi xét tổng thể; quá trình reconcile một ứng dụng không được xóa các quyền đã cấp cho ứng dụng khác.

Các tài nguyên dùng chung trên toàn hệ thống (bảng miền nghiệp vụ, trigger, metadata Hasura) được lập kế hoạch dựa trên các định nghĩa ứng dụng đang hoạt động trong `core.apps`, chứ không dựa trên registry của một lần triển khai riêng lẻ. Việc hủy công bố một ứng dụng không làm mất các quyền đã cấp cho những ứng dụng khác.

Trước khi áp dụng, Operator so sánh từng bảng miền nghiệp vụ đang tồn tại với manifest tương ứng. Việc thêm một cột cho phép giá trị `NULL` sẽ được tự động đồng bộ. Tuy nhiên, nếu thay đổi kiểu dữ liệu hoặc thuộc tính cho phép `NULL`, thêm một cột bắt buộc mới hoặc phát hiện một cột đang tồn tại nhưng không được khai báo, quá trình công bố sẽ bị chặn bằng thông báo lỗi có cấu trúc, trong khi phiên bản trước đó vẫn tiếp tục được sử dụng. Trường hợp xóa một trạng thái vẫn đang được các bản ghi sử dụng cũng bị từ chối theo cách tương tự. Các ràng buộc CHECK hiện chưa được đưa vào quá trình so sánh.

## CLI cấp phát mô hình

`dxos-model` là một công cụ mặt phẳng điều khiển ngoài luồng thứ hai, nằm trong Go module của các capability, phục vụ cho quy trình sử dụng mô hình được lưu trữ trên nền tảng (hosted-model) tùy chọn ([Tài liệu tham chiếu CLI](../reference/cli/dxos-model.vi.md)). Operator chủ động chạy tệp thực thi này trong một môi trường triển khai được bảo vệ để xác thực và nhập các khai báo danh mục mô hình, thực hiện một lệnh gọi xác minh tổng hợp và tiến hành các thay đổi đối với model-slot cũng như phê duyệt xử lý PERSONAL có ghi nhận kiểm toán.

Công cụ này không phải là thành phần phụ thuộc của Operator và cũng không phải dịch vụ chạy thường trực:

- Dịch vụ `operator` không chạy, không chờ và không gọi công cụ này; không có đường xử lý Runtime hoặc đường reconcile nào import package của nó;
- Các dịch vụ Runtime đọc cấu hình đã công bố và các slot trong cơ sở dữ liệu, do đó một lần chạy `dxos-model` không bao giờ nằm trên luồng xử lý yêu cầu;
- Công cụ này không được triển khai dưới dạng container trong stack cơ sở. Overlay tùy chọn `compose.model-adapter.yaml` chỉ khởi chạy model adapter, không khởi chạy CLI;
- Công cụ không sở hữu danh tính ứng dụng và không lưu giữ thông tin xác thực dài hạn: mỗi lần chạy xác thực bằng một operator token đã được xác minh và mở chính xác một phiên đăng nhập triển khai có giới hạn quyền, sau đó kết thúc.

Bản thân model adapter là một tích hợp ranh giới Tier 2, không thuộc mặt phẳng điều khiển: nó chuyển đổi giao thức hiện có với phạm vi giới hạn thành một lệnh gọi đến upstream đã được xem xét và phê duyệt, đồng thời không sở hữu cơ sở dữ liệu, danh tính hay quyết định về chính sách.

## Cài đặt, nâng cấp và gỡ cài đặt

Khi cài đặt một ứng dụng, sau khi DDL và metadata Hasura được áp dụng thành công, hệ thống ghi các thông tin sau trong cùng một transaction: bản ghi `core.apps` (ở trạng thái `Ready`), các vai trò của ứng dụng trong `core.roles` và các capability của ứng dụng trong `core.app_capabilities`. Mỗi lần thử đều được ghi nhận trong `core.app_deployments`. Nếu nâng cấp thất bại, phiên bản trước đó vẫn giữ trạng thái `Ready` và lỗi được ghi vào `last_error`; nếu lần cài đặt đầu tiên thất bại, bản ghi sẽ chuyển sang trạng thái `Failed`.

Một lần nâng cấp có thể bổ sung bảng, cột cho phép giá trị `NULL` hoặc trạng thái mới. Một bảng không còn được khai báo sẽ mất các quyền Hasura nhưng vẫn giữ nguyên các hàng dữ liệu. Quá trình nâng cấp sẽ bị từ chối nếu có thay đổi kiểu dữ liệu hoặc thuộc tính cho phép `NULL`, thêm một cột bắt buộc mới, một cột không còn được khai báo hoặc xóa một trạng thái vẫn đang được các bản ghi sử dụng.

Khi gỡ cài đặt, hệ thống đánh dấu bản ghi ở trạng thái `Removed`, xóa các quyền Hasura, ngừng cung cấp tri thức được đóng gói, giải phóng các capability và xóa các flow của ứng dụng. Các bảng miền nghiệp vụ, dữ liệu, vai trò và các phân công vai trò vẫn được giữ lại. Các route của gateway được khai báo tĩnh trong (`platform/apisix/apisix.yaml`) và không thay đổi theo từng ứng dụng. Việc xóa dữ liệu miền nghiệp vụ là một thao tác riêng, yêu cầu phải có chính sách lưu giữ dữ liệu rõ ràng và phạm vi quyền được cấp phép.

## Kubernetes controller

Trên Kubernetes, tệp thực thi `dxos-controller` đồng bộ các tài nguyên `DXApplication` ở phạm vi cluster bằng cùng planner và applier được sử dụng bởi CLI `dxos-operator`, đồng thời báo cáo tiến trình thông qua các điều kiện trạng thái (status conditions). Xem [cài đặt](../operations/installation.vi.md#kubernetes-operator-development-cluster). CLI vẫn hoạt động bình thường ngay cả khi không có cluster.

Một tài nguyên có thể ghi đè chu kỳ sửa chữa sai lệch trạng thái (drift-repair) của controller bằng `spec.interval` và tạm dừng quá trình reconcile của chính tài nguyên đó bằng `spec.suspend`; tuy nhiên, nếu xóa một tài nguyên đang bị tạm dừng, quá trình gỡ cài đặt vẫn được thực hiện để tránh bị trì hoãn. Việc thiết lập hoặc thay đổi annotation `dxos.io/reconcileAt` sẽ yêu cầu thực hiện reconcile ngay lập tức; giá trị đã được xử lý sẽ được báo cáo trong `status.lastHandledReconcileAt`. Mỗi lần reconcile (đồng bộ trạng thái hoặc gỡ cài đặt) đều bị giới hạn bởi `--reconciliation-timeout`, và các lần chuyển trạng thái được phát ra dưới dạng Kubernetes event. Khi reconcile thất bại, hệ thống sẽ thử lại nhanh trong một vài lần đầu, sau đó giãn thời gian chờ và giảm xuống còn một lần thử mỗi phút, đồng thời tiếp tục báo cáo lỗi trong các điều kiện trạng thái. Tùy chọn `--concurrency` cho phép reconcile nhiều tài nguyên cùng lúc; các thao tác áp dụng của chúng sẽ được tuần tự hóa thông qua một database lock.

Để biết các quy tắc chính xác về vòng đời, xem [Vòng đời Manifest](../reference/manifest/lifecycle.vi.md).