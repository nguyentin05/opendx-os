---
title: CLI dxos-operator
description: Các lệnh xác thực, lập kế hoạch, cài đặt và reconcile ứng dụng.
diataxis: reference
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# CLI dxos-operator

```text
dxos-operator <command> [options]
```

| Lệnh | Mục đích |
| --- | --- |
| `validate <manifest.yaml>` | Xác thực nghiêm ngặt manifest, không có tác dụng phụ |
| `plan [-format sql\|hasura] <manifest.yaml>` | In DDL được tạo (`sql`, mặc định) hoặc metadata Hasura (`hasura`), không có tác dụng phụ |
| `apply <manifest.yaml>` | Cài đặt hoặc nâng cấp một ứng dụng |
| `reconcile [--interval 30s] (--dir <apps-dir> \| <apps-dir>)` | Cài đặt chính xác các ứng dụng trong thư mục, mỗi gói nằm trong một thư mục con, và gỡ cài đặt các ứng dụng còn lại; nếu không có `--interval`, chỉ chạy một lần |
| `export-crd <app-dir>` | In tài nguyên `DXApplication` cho một gói ứng dụng |
| `version` | In `dxos-operator <version> (DX-OS Open-Core OLP 2026)`. Bản build gắn `<version>` bằng `-ldflags "-X main.version=…"`: `make` trong `operator/` dùng `git describe`, `scripts/install.sh` dùng tệp `VERSION`, còn container image dùng build argument `VERSION` (mặc định `dev`). `go run` in `dev` |

Dịch vụ Compose `operator` chạy `reconcile` trên `apps/` mỗi 30 giây; xem
[cài đặt](../../tasks/operate/install-compose.md).

## Biến môi trường {#environment}

`apply`, `reconcile` và `dxos-controller` đọc các biến sau:

| Biến | Mục đích |
| --- | --- |
| `DATABASE_URL` | Kết nối PostgreSQL có đặc quyền của Operator (Compose dùng `POSTGRES_USER`; không bao giờ dùng tài khoản dịch vụ runtime) |
| `HASURA_URL`, `HASURA_ADMIN_SECRET` | API metadata của Hasura |
| `KESTRA_URL`, `KESTRA_USER`, `KESTRA_PASSWORD` | Tùy chọn. Triển khai workflow ứng dụng lên Kestra; nếu không có `KESTRA_URL`, Operator không triển khai flow |

## Cờ của `dxos-controller` {#dxos-controller-flags}

Controller `DXApplication` trên Kubernetes là binary riêng `dxos-controller`.

| Cờ | Mặc định | Mục đích |
| --- | --- | --- |
| `--metrics-bind-address` | `0` | Địa chỉ endpoint metrics hoặc `0` để tắt |
| `--health-probe-bind-address` | `:8081` | Địa chỉ endpoint health probe |
| `--leader-elect` | `false` | Bật bầu chọn leader để chỉ một manager reconcile |
| `--requeue-interval` | `5m` | Chu kỳ sửa drift cho tài nguyên `Ready` không đặt `spec.interval` |
| `--reconciliation-timeout` | `10m` | Thời lượng tối đa cho một lần reconcile tài nguyên hoặc `0` để tắt |
| `--concurrency` | `1` | Số lần reconcile đồng thời tối đa; các thao tác apply được tuần tự hóa bằng khóa cơ sở dữ liệu |

Controller reconcile các tài nguyên `DXApplication` phạm vi cluster bằng cùng
planner và applier như các lệnh `dxos-operator`, đồng thời báo tiến độ qua các
điều kiện status. Mỗi tài nguyên có thể:

- ghi đè chu kỳ sửa drift bằng `spec.interval`, là khoảng thời gian dương như
  `30s` hoặc `5m`;
- tạm dừng reconcile bằng `spec.suspend`;
- yêu cầu reconcile ngay bằng cách đặt hoặc thay đổi annotation
  `dxos.io/reconcileAt`; `status.lastHandledReconcileAt` báo giá trị đã được
  xử lý.

Controller cũng phát các chuyển trạng thái reconcile thành Kubernetes event,
ví dụ `Applied`, `DriftRepaired` và `ApplyFailed`. Một lần reconcile thất bại
được thử lại vài lần trong vài giây, sau đó giãn thời gian chờ xuống còn một
lần thử mỗi phút trong khi các điều kiện vẫn báo lỗi. Xem
[cài đặt](../../tasks/operate/install-compose.md#kubernetes-operator-development-cluster).
