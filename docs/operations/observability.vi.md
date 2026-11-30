---
title: Khả năng quan sát
description: Gửi traces, metrics và logs đến backend tương thích với OpenTelemetry do đơn vị vận hành quản lý.
diataxis: how-to
audience: [operator]
status: active
owner: platform
last_reviewed: 2026-11-27
---

# Khả năng quan sát

Nền tảng **tương thích với OpenTelemetry**: nền tảng phát telemetry theo các định dạng tiêu chuẩn và nhận dữ liệu thông qua OpenTelemetry Collector do operator tự vận hành. Dự án không đóng gói hoặc chạy Collector, Jaeger, Prometheus hay Grafana. Khi không có cấu hình `OTEL_*`, sẽ không có thành phần bổ sung nào được khởi chạy.

## Dữ liệu do từng thành phần phát ra

| Thành phần | Traces | Metrics | Logs |
| --- | --- | --- | --- |
| `dxos-authz`, `cap-process`, `cap-hr`, `cap-data` | OTLP/HTTP từ OpenTelemetry SDK; sử dụng `otelhttp` trên máy chủ và các client gửi request đi, đồng thời truyền tiếp `traceparent` theo chuẩn W3C đến Kestra và Keycloak | OTLP: metrics của HTTP server và runtime Go | JSON trên stdout, kèm `trace_id` và `span_id` trong các dòng log thuộc phạm vi request |
| APISIX 3.10 | Plugin `opentelemetry`, OTLP/HTTP; plugin truyền tiếp `traceparent` đến upstream. Plugin không lấy mẫu dữ liệu cho đến khi một route bật tính năng này | Plugin `prometheus` trên `:9091` (`/apisix/prometheus/metrics`) | Access log trên stdout |
| Keycloak 26.0 | Tracing ở chế độ preview (`--features=opentelemetry`, `KC_TRACING_ENABLED`, `KC_TRACING_ENDPOINT`) | `KC_METRICS_ENABLED` trên cổng quản lý `:9000/metrics` | Đầu ra console dạng JSON với `KC_LOG_CONSOLE_OUTPUT=json` |
| Kestra 0.20 | Micronaut OTel với `kestra.traces.root` | Metrics OTLP thông qua `micronaut.metrics.export.otlp` | stdout |
| dxos-controller | — | Endpoint Prometheus của controller-runtime, mặc định bị tắt; component ví dụ bật endpoint `:8080` | stdout |
| Hasura v2.45 CE | **Không khả dụng**: xuất dữ liệu OpenTelemetry là tính năng của phiên bản Enterprise | **Không khả dụng**: metrics Prometheus là tính năng của phiên bản Enterprise | JSON trên stdout |
| PostgreSQL, Kubernetes | — | Các receiver của Collector (`postgresql`, `kubeletstats`) | Log container được Collector đọc thông qua `filelog` |

## Biến môi trường

Các Go service chỉ đọc những biến môi trường OpenTelemetry tiêu chuẩn. Cần có endpoint; nếu không có endpoint, các SDK provider sẽ không được cài đặt và service tiếp tục hoạt động như trước.

| Biến | Ý nghĩa |
| --- | --- |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Endpoint cơ sở OTLP/HTTP, ví dụ `http://collector:4318`. `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` và `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` ghi đè endpoint này riêng cho từng loại tín hiệu |
| `OTEL_EXPORTER_OTLP_PROTOCOL` | `http/protobuf` dành cho các exporter được đóng gói sẵn |
| `OTEL_SERVICE_NAME` | Ghi đè tên service do binary thiết lập (`dxos-authz`, `cap-process`, `cap-hr`, `cap-data`) |
| `OTEL_RESOURCE_ATTRIBUTES` | Các thuộc tính resource tiêu chuẩn, phân tách bằng dấu phẩy, ví dụ `deployment.environment=prod` |
| `OTEL_TRACES_EXPORTER` | `otlp` (mặc định) hoặc `none` |

Kestra và Keycloak có các công tắc cấu hình riêng:

| Biến | Ý nghĩa |
| --- | --- |
| `KESTRA_OTEL_ENABLED` | Bật tracing cho Kestra (`true`) |
| `KESTRA_TRACES_ROOT` | `DEFAULT` để theo dõi quá trình thực thi flow, `DISABLED` để tắt |
| `KESTRA_OTLP_METRICS_ENABLED` | Bật metrics OTLP cho Kestra (OTLP/HTTP tại `OTEL_EXPORTER_OTLP_ENDPOINT` + `/v1/metrics`) |
| `KESTRA_OTEL_ENDPOINT` | Địa chỉ OTLP/gRPC của Collector dành cho traces của Kestra (`:4317`); Kestra không hỗ trợ OTLP/HTTP cho traces |
| `KC_FEATURES` | `opentelemetry` để bật tính năng tracing ở chế độ preview |
| `KC_TRACING_ENABLED`, `KC_TRACING_ENDPOINT`, `KC_TRACING_PROTOCOL` | Cấu hình tracing cho Keycloak; sử dụng `http/protobuf` với endpoint OTLP/HTTP |
| `KC_METRICS_ENABLED` | Xuất metrics của Keycloak trên cổng quản lý |
| `KC_LOG_CONSOLE_OUTPUT` | `json` để xuất log console có cấu trúc (mặc định là `default`) |
| `OTEL_APISIX_SAMPLER` | `always_on` để gửi các span của gateway; mặc định là `always_off` |
| `OTEL_COLLECTOR_ADDRESS` | Địa chỉ `host:port` của Collector dành cho APISIX (OTLP/HTTP) |

Trên Compose, các biến này được đọc từ `.env`; xem `.env.example`. Trên Kubernetes, component tùy chọn được mô tả bên dưới sẽ thiết lập chúng.

APISIX tải plugin `opentelemetry` trên mọi route. Bộ lấy mẫu của plugin được cấu hình thông qua `OTEL_APISIX_SAMPLER` và mặc định là `always_off`: khi không có Collector đang lắng nghe, mỗi lần thử export sẽ ghi một lỗi vào log, mặc dù các request vẫn tiếp tục được xử lý. Đặt giá trị này thành `always_on` cùng với `OTEL_COLLECTOR_ADDRESS` (mặc định `127.0.0.1:4318`) để gửi các span của gateway và truyền tiếp `traceparent` đến upstream; component Kubernetes sẽ thiết lập cả hai biến này. Endpoint Prometheus trên `:9091` luôn được bật và chỉ lắng nghe trên mạng nội bộ.

## Component Kubernetes

`deploy/k8s/components/otel` là một Kustomize component tùy chọn:

```yaml
components:
  - ../../components/otel
```

Component này tạo ConfigMap `dxos-otel` chứa endpoint của Collector, thiết lập `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME` và `OTEL_RESOURCE_ATTRIBUTES` cho các Go service, bật tracing, metrics và JSON logs cho Keycloak, bật tracing và metrics OTLP cho Kestra, cung cấp địa chỉ Collector cho APISIX, đồng thời bổ sung các annotation phục vụ Prometheus scrape cho APISIX, Keycloak và controller. Nếu không sử dụng component này, cấu hình cơ sở sẽ được render chính xác như trước.

Thay đổi hai giá trị `dxos-otel` trong cấu hình thành Service của Collector trong cluster. Tệp `deploy/k8s/components/otel/collector-example.yaml` minh họa một Collector có OTLP receiver, Prometheus scraping, `filelog`, `k8sattributes` và một OTLP exporter placeholder. Hãy sao chép và điều chỉnh tệp này; đây là tài liệu tham khảo, không phải workload được triển khai.

## Quyền riêng tư

Không đưa token, mật khẩu, nội dung request, query parameter, dữ liệu cá nhân hoặc nội dung bản ghi vào span attribute, metric label hay log. HTTP span được đặt tên theo route khớp với request (`GET /api/cap/process/records/{app_id}/{table}/{entity_id}/history`), không sử dụng URL đầy đủ. Request log chỉ bổ sung các mã định danh trace và span. Các pipeline của Collector cần loại bỏ hoặc băm mọi attribute mà operator bổ sung ngoài đặc tả này.

## Xác minh bằng Collector tạm thời

Chạy các service với `OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318`, cấu hình `debug` exporter của Collector trỏ đến cùng tiến trình (hoặc đến Jaeger), sau đó gửi một request. Kết quả mong đợi là một trace trải dài qua APISIX → `dxos-authz` hoặc APISIX → `cap-process` → Kestra, metrics từ các Go service và một dòng log của service chứa `trace_id` của request. Keycloak sẽ phát các span riêng khi `KC_TRACING_ENABLED=true`.