---
title: Khả năng quan sát
description: Phát ra trace, metric và log tới một backend tương thích OpenTelemetry do bạn vận hành.
diataxis: how-to
status: active
last_reviewed: 2026-12-01
source_reviewed: 2026-12-01
---

# Khả năng quan sát

Mục tiêu: gửi trace, metric và log của nền tảng tới một OpenTelemetry
Collector do bạn vận hành.

Nền tảng tương thích **OpenTelemetry**: nền tảng phát ra dữ liệu telemetry ở
các định dạng chuẩn, và Collector OpenTelemetry do điều hành viên vận hành sẽ
nhận dữ liệu đó. Dự án không cung cấp hoặc chạy Collector, Jaeger, Prometheus
hay Grafana. Khi không có cấu hình `OTEL_*`, không có tiến trình bổ sung nào
chạy.

## Mỗi thành phần phát ra gì {#what-each-component-emits}

| Thành phần | Trace | Metric | Log |
| --- | --- | --- | --- |
| `dxos-authz`, `cap-process`, `cap-hr`, `cap-data` | OTLP/HTTP từ OpenTelemetry SDK; `otelhttp` trên server và trên các outgoing client, với `traceparent` của W3C được truyền tới Kestra và Keycloak | HTTP server metric và Go runtime metric qua OTLP | JSON trên stdout, với `trace_id` và `span_id` trên các dòng thuộc request |
| APISIX 3.10 | plugin `opentelemetry`, OTLP/HTTP; plugin truyền `traceparent` tới upstream. Plugin không lấy mẫu cho đến khi một route bật tính năng này | plugin `prometheus` trên `:9091` (`/apisix/prometheus/metrics`) | access log trên stdout |
| Keycloak 26.0 | tính năng tracing ở giai đoạn preview (`--features=opentelemetry`, `KC_TRACING_ENABLED`, `KC_TRACING_ENDPOINT`) | `KC_METRICS_ENABLED` trên management port `:9000/metrics` | JSON console output với `KC_LOG_CONSOLE_OUTPUT=json` |
| Kestra 0.20 | Micronaut OTel với `kestra.traces.root` | OTLP metric qua `micronaut.metrics.export.otlp` | stdout |
| dxos-controller | — | endpoint Prometheus của controller-runtime, mặc định bị tắt; thành phần ví dụ bật `:8080` | stdout |
| Hasura v2.45 CE | **không khả dụng** (xuất OpenTelemetry là tính năng Enterprise) | **không khả dụng** (Prometheus metric là tính năng Enterprise) | JSON trên stdout |
| PostgreSQL, Kubernetes | — | Collector receiver (`postgresql`, `kubeletstats`) | container log được Collector đọc (`filelog`) |

`cap-data` phát ra theo cùng cách, nhưng chưa có dịch vụ Compose hay Kubernetes
nào chạy thành phần này.

## Biến môi trường {#environment-variables}

Các dịch vụ Go chỉ đọc các biến OpenTelemetry chuẩn. Cần có endpoint. Nếu
không có, SDK provider không được cài đặt và dịch vụ hoạt động như trước. Để xem
cùng các biến này với các thiết lập khác của từng dịch vụ, xem
[cấu hình](../../reference/configuration.md#observability).

| Biến | Ý nghĩa |
| --- | --- |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OTLP/HTTP base endpoint, ví dụ `http://collector:4318`. `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` và `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` ghi đè endpoint này theo từng signal |
| `OTEL_EXPORTER_OTLP_PROTOCOL` | `http/protobuf` cho các bundled exporter |
| `OTEL_SERVICE_NAME` | Ghi đè service name do binary đặt (`dxos-authz`, `cap-process`, `cap-hr`, `cap-data`) |
| `OTEL_RESOURCE_ATTRIBUTES` | Các resource attribute chuẩn cách nhau bằng dấu phẩy, ví dụ `deployment.environment=prod` |
| `OTEL_TRACES_EXPORTER` | `otlp` (mặc định) hoặc `none` |

Kestra và Keycloak có các công tắc riêng:

| Biến | Ý nghĩa |
| --- | --- |
| `KESTRA_OTEL_ENABLED` | Bật trace của Kestra (`true`) |
| `KESTRA_TRACES_ROOT` | `DEFAULT` để theo dõi trace của các lượt thực thi flow, `DISABLED` để dừng |
| `KESTRA_OTLP_METRICS_ENABLED` | Bật OTLP metric của Kestra (OTLP/HTTP tại `OTEL_EXPORTER_OTLP_ENDPOINT` + `/v1/metrics`) |
| `KESTRA_OTEL_ENDPOINT` | Địa chỉ OTLP/gRPC của Collector cho trace Kestra (`:4317`); Kestra không hỗ trợ OTLP/HTTP cho trace |
| `KC_FEATURES` | `opentelemetry` bật tính năng tracing ở giai đoạn preview |
| `KC_TRACING_ENABLED`, `KC_TRACING_ENDPOINT`, `KC_TRACING_PROTOCOL` | Tracing của Keycloak; dùng `http/protobuf` với endpoint OTLP/HTTP |
| `KC_METRICS_ENABLED` | Expose metric của Keycloak trên management port |
| `KC_LOG_CONSOLE_OUTPUT` | `json` cho structured console log (mặc định `default`) |
| `OTEL_APISIX_SAMPLER` | `always_on` để gửi gateway span; mặc định `always_off` |
| `OTEL_COLLECTOR_ADDRESS` | Collector `host:port` cho APISIX (OTLP/HTTP) |

Trên Compose, `compose.yaml` chỉ truyền một số biến sau từ `.env` tới các
container:

- các dịch vụ Go: `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME` và
  `OTEL_RESOURCE_ATTRIBUTES`;
- Kestra: bốn biến `KESTRA_*`, `OTEL_EXPORTER_OTLP_ENDPOINT` và
  `OTEL_TRACES_EXPORTER`;
- Keycloak: các biến `KC_*` trong bảng;
- APISIX: `OTEL_APISIX_SAMPLER` và `OTEL_COLLECTOR_ADDRESS`.

`OTEL_EXPORTER_OTLP_PROTOCOL` (được liệt kê trong `.env.example`), các
per-signal endpoint và `OTEL_TRACES_EXPORTER` cho các dịch vụ Go không được
truyền, vì vậy việc đặt chúng trong `.env` không có tác dụng. Để sử dụng một
trong các thiết lập đó, hãy thêm biến vào `environment` của dịch vụ. Trên
Kubernetes, thành phần opt-in được mô tả bên dưới sẽ đặt các biến này.

APISIX tải plugin `opentelemetry` trên mọi route. Sampler của nó đến từ
`OTEL_APISIX_SAMPLER` và mặc định là `always_off`, vì nếu không có Collector
đang lắng nghe, mỗi lần xuất dữ liệu sẽ ghi lỗi dù request vẫn tiếp tục. Để gửi
gateway span và truyền `traceparent` tới upstream, hãy đặt giá trị thành
`always_on` cùng với `OTEL_COLLECTOR_ADDRESS` (mặc định
`127.0.0.1:4318`). Thành phần Kubernetes đặt cả hai biến này. Endpoint
Prometheus trên `:9091` luôn được bật và chỉ lắng nghe trên mạng nội bộ.

## Thành phần Kubernetes {#kubernetes-component}

`deploy/k8s/components/otel` là một thành phần kustomize opt-in. Thêm thành
phần này vào overlay:

```yaml
components:
  - ../../components/otel
```

Thành phần thực hiện các việc sau:

- Tạo ConfigMap `dxos-otel` với Collector endpoint.
- Đặt `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME` và
  `OTEL_RESOURCE_ATTRIBUTES` trên các dịch vụ Go.
- Bật tracing, metric và JSON log của Keycloak.
- Bật trace và OTLP metric của Kestra.
- Cung cấp địa chỉ Collector cho APISIX.
- Thêm Prometheus scrape annotation cho APISIX, Keycloak và controller.

Nếu không có thành phần này, base render vẫn hoàn toàn như trước.

Thay hai giá trị literal `dxos-otel` bằng Collector Service trong cluster của
bạn. `deploy/k8s/components/otel/collector-example.yaml` minh họa một Collector
có OTLP receiver, Prometheus scraping, `filelog`, `k8sattributes` và một
placeholder OTLP exporter. Hãy sao chép và điều chỉnh; đây là tài liệu, không
phải là workload đã triển khai.

## Quyền riêng tư {#privacy}

Không đặt token, mật khẩu, request body, query parameter, dữ liệu cá nhân hoặc
nội dung bản ghi trong span attribute, metric label hoặc log. HTTP span được đặt
tên theo route khớp
(`GET /api/cap/process/records/{app_id}/{table}/{entity_id}/history`), không
phải theo toàn bộ URL. Request log chỉ bổ sung trace và span identifier. Các
Collector pipeline phải loại bỏ hoặc băm mọi attribute do điều hành viên thêm
ngoài hợp đồng này.

## Xác minh bằng Collector dùng một lượt {#verify-with-a-throwaway-collector}

1. Khởi động một Collector có OTLP/HTTP receiver trên cổng `4318` và
   `debug` exporter (hoặc Jaeger), tại nơi các dịch vụ có thể truy cập. Trên
   Compose, `127.0.0.1` bên trong container chính là container đó: hãy gắn
   Collector vào network của dự án (`opendx-os_default`, hoặc
   `opendx-os-ai_default` khi dùng AI) và truy cập qua container name.
2. Đặt `OTEL_EXPORTER_OTLP_ENDPOINT=http://<collector>:4318` trong `.env`. Đối
   với gateway span, hãy đặt thêm `OTEL_APISIX_SAMPLER=always_on` và
   `OTEL_COLLECTOR_ADDRESS=<collector>:4318`. Tạo lại các dịch vụ bằng
   `docker compose up -d`.
3. Thực hiện một request.

Kết quả mong đợi: một trace trải dài APISIX → `dxos-authz` hoặc
APISIX → `cap-process` → Kestra, metric từ các dịch vụ Go và một dòng service
log mang `trace_id` của request. Keycloak phát ra span riêng của nó khi
`KC_TRACING_ENABLED=true`.
