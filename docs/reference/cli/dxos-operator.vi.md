---
title: CLI dxos-operator
description: Các lệnh dùng để xác thực, lập kế hoạch, cài đặt và đồng bộ, điều chỉnh trạng thái ứng dụng.
diataxis: reference
status: active
last_reviewed: 2026-11-23
source_reviewed: 2026-11-23
---

# CLI dxos-operator

```text
dxos-operator <command> [options]
```

| Lệnh | Mục đích |
| --- | --- |
| `validate <manifest.yaml>` | Xác thực nghiêm ngặt một manifest. Không gây ra tác động phụ |
| `plan [-format sql\|hasura] <manifest.yaml>` | In DDL được tạo (`sql`, mặc định) hoặc metadata Hasura (`hasura`). Không gây ra tác động phụ |
| `apply <manifest.yaml>` | Cài đặt hoặc nâng cấp một ứng dụng |
| `reconcile [--interval 30s] (--dir <apps-dir> \| <apps-dir>)` | Cài đặt chính xác các ứng dụng có trong một thư mục, mỗi gói nằm trong một thư mục con, đồng thời gỡ cài đặt các ứng dụng còn lại. Nếu không có `--interval`, lệnh chỉ chạy một lần |
| `export-crd <app-dir>` | In tài nguyên `DXApplication` cho một gói ứng dụng |
| `version` | In phiên bản của operator |

Dịch vụ `operator` trong Compose chạy lệnh `reconcile` trên thư mục `apps/` mỗi 30 giây; xem [cài đặt](../../tasks/operate/install-compose.md).

## Biến môi trường {#environment}

`apply`, `reconcile` và `dxos-controller` đọc các biến sau:

| Biến | Mục đích |
| --- | --- |
| `DATABASE_URL` | Kết nối PostgreSQL có quyền dành cho Operator (Compose sử dụng `POSTGRES_USER`; tuyệt đối không sử dụng tài khoản dịch vụ runtime) |
| `HASURA_URL`, `HASURA_ADMIN_SECRET` | API metadata của Hasura |
| `KESTRA_URL`, `KESTRA_USER`, `KESTRA_PASSWORD` | Không bắt buộc. Triển khai các workflow của ứng dụng lên Kestra; nếu không có `KESTRA_URL`, các flow sẽ không được triển khai |
| `RAG_PACKAGE_ARTIFACT_ROOT`, `CLAMAV_ADDRESS` | Không bắt buộc. Chuẩn bị staging và quét các nguồn tri thức được đóng gói dành cho cap-ai |

Lệnh `version` in ra một chuỗi cố định; lệnh này không cung cấp thông tin về phiên bản phát hành.

Controller `DXApplication` trên Kubernetes là một binary riêng biệt có tên `dxos-controller`; xem [cài đặt](../../tasks/operate/install-compose.md#kubernetes-operator-development-cluster).

## Các tham số của `dxos-controller` {#dxos-controller-flags}

| Tham số | Giá trị mặc định | Mục đích |
| --- | --- | --- |
| `--metrics-bind-address` | `0` | Địa chỉ endpoint metrics hoặc `0` để tắt |
| `--health-probe-bind-address` | `:8081` | Địa chỉ endpoint kiểm tra tình trạng hoạt động |
| `--leader-elect` | `false` | Bật cơ chế bầu chọn leader để chỉ một manager thực hiện reconcile |
| `--requeue-interval` | `5m` | Khoảng thời gian sửa sai lệch trạng thái đối với các tài nguyên ở trạng thái `Ready` không thiết lập `spec.interval` |
| `--reconciliation-timeout` | `10m` | Thời lượng tối đa cho một lần reconcile tài nguyên hoặc `0` để tắt giới hạn |
| `--concurrency` | `1` | Số lần reconcile đồng thời tối đa; các thao tác apply được tuần tự hóa bằng khóa cơ sở dữ liệu |

Controller thực hiện reconcile các tài nguyên `DXApplication` ở phạm vi cluster bằng cùng planner và applier được sử dụng bởi CLI, đồng thời báo cáo tiến trình thông qua các điều kiện trạng thái (status conditions). Mỗi tài nguyên có thể ghi đè khoảng thời gian sửa sai lệch trạng thái bằng `spec.interval` (một khoảng thời gian dương, chẳng hạn `30s` hoặc `5m`) và tạm dừng quá trình reconcile bằng `spec.suspend`; việc thiết lập hoặc thay đổi annotation `dxos.io/reconcileAt` sẽ yêu cầu thực hiện reconcile ngay lập tức. Giá trị của annotation này được ghi nhận trong `status.lastHandledReconcileAt`. Các chuyển đổi trạng thái trong quá trình reconcile cũng được phát ra dưới dạng Kubernetes events (ví dụ: `Applied`, `DriftRepaired` và `ApplyFailed`).

Khi một lần reconcile thất bại, hệ thống sẽ thử lại sau vài giây trong một vài lần, sau đó tăng dần khoảng thời gian chờ và chỉ thử lại một lần mỗi phút trong khi lỗi vẫn được ghi nhận trong các điều kiện trạng thái.

Xem [cài đặt](../../tasks/operate/install-compose.md#kubernetes-operator-development-cluster).