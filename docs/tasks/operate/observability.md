---
title: Observability
description: Emit traces, metrics, and logs to an OpenTelemetry-compatible backend you operate.
diataxis: how-to
status: active
last_reviewed: 2026-12-01
---

# Observability

Goal: send the platform's traces, metrics, and logs to an OpenTelemetry
Collector that you operate.

The platform is **OpenTelemetry-compatible**: it emits telemetry in standard
formats, and an operator's own OpenTelemetry Collector receives it. The project
doesn't ship or run a Collector, Jaeger, Prometheus, or Grafana. With no
`OTEL_*` configuration, nothing extra runs.

## What each component emits

| Component | Traces | Metrics | Logs |
| --- | --- | --- | --- |
| `dxos-identity`, `cap-process`, `cap-hr`, `cap-data` | OTLP/HTTP from the OpenTelemetry SDK; `otelhttp` on the server and on outgoing clients, with W3C `traceparent` propagated to Kestra and Keycloak | HTTP server metrics and Go runtime metrics over OTLP | JSON on stdout, with `trace_id` and `span_id` on request-scoped lines |
| APISIX 3.10 | `opentelemetry` plugin, OTLP/HTTP; the plugin passes `traceparent` upstream. It samples nothing until a route enables it | `prometheus` plugin on `:9091` (`/apisix/prometheus/metrics`) | access log on stdout |
| Keycloak 26.0 | preview tracing (`--features=opentelemetry`, `KC_TRACING_ENABLED`, `KC_TRACING_ENDPOINT`) | `KC_METRICS_ENABLED` on the management port `:9000/metrics` | JSON console output with `KC_LOG_CONSOLE_OUTPUT=json` |
| Kestra 0.20 | Micronaut OTel with `kestra.traces.root` | OTLP metrics through `micronaut.metrics.export.otlp` | stdout |
| dxos-controller | — | controller-runtime Prometheus endpoint, disabled by default; the example component enables `:8080` | stdout |
| Hasura v2.45 CE | **not available** (OpenTelemetry export is an Enterprise feature) | **not available** (Prometheus metrics are an Enterprise feature) | JSON on stdout |
| PostgreSQL, Kubernetes | — | Collector receivers (`postgresql`, `kubeletstats`) | container logs read by the Collector (`filelog`) |

`cap-data` emits the same way, but no Compose or Kubernetes service runs it
yet.

## Environment variables

The Go services read only the standard OpenTelemetry variables. An endpoint is
required. Without one, the SDK providers aren't installed, and the service
behaves as before. For the same variables with the other settings of each
service, see [configuration](../../reference/configuration.md#observability).

| Variable | Meaning |
| --- | --- |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OTLP/HTTP base endpoint, for example `http://collector:4318`. `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` and `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` override it per signal |
| `OTEL_EXPORTER_OTLP_PROTOCOL` | `http/protobuf` for the bundled exporters |
| `OTEL_SERVICE_NAME` | Overrides the service name the binary sets (`dxos-identity`, `cap-process`, `cap-hr`, `cap-data`) |
| `OTEL_RESOURCE_ATTRIBUTES` | Standard comma-separated resource attributes, for example `deployment.environment=prod` |
| `OTEL_TRACES_EXPORTER` | `otlp` (the default) or `none` |

Kestra and Keycloak have their own switches:

| Variable | Meaning |
| --- | --- |
| `KESTRA_OTEL_ENABLED` | Enable Kestra traces (`true`) |
| `KESTRA_TRACES_ROOT` | `DEFAULT` to trace flow executions, `DISABLED` to stop |
| `KESTRA_OTLP_METRICS_ENABLED` | Enable Kestra OTLP metrics (OTLP/HTTP at `OTEL_EXPORTER_OTLP_ENDPOINT` + `/v1/metrics`) |
| `KESTRA_OTEL_ENDPOINT` | Collector OTLP/gRPC address for Kestra traces (`:4317`); Kestra doesn't support OTLP/HTTP for traces |
| `KC_FEATURES` | `opentelemetry` enables the preview tracing feature |
| `KC_TRACING_ENABLED`, `KC_TRACING_ENDPOINT`, `KC_TRACING_PROTOCOL` | Keycloak tracing; use `http/protobuf` with the OTLP/HTTP endpoint |
| `KC_METRICS_ENABLED` | Expose Keycloak metrics on the management port |
| `KC_LOG_CONSOLE_OUTPUT` | `json` for structured console logs (default `default`) |
| `OTEL_APISIX_SAMPLER` | `always_on` to send gateway spans; default `always_off` |
| `OTEL_COLLECTOR_ADDRESS` | Collector `host:port` for APISIX (OTLP/HTTP) |

On Compose, `deploy/compose/compose.yaml` passes only some of these from `deploy/compose/.env` to the
containers:

- the Go services: `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME`, and
  `OTEL_RESOURCE_ATTRIBUTES`;
- Kestra: the four `KESTRA_*` variables, `OTEL_EXPORTER_OTLP_ENDPOINT`, and
  `OTEL_TRACES_EXPORTER`;
- Keycloak: the `KC_*` variables in the table;
- APISIX: `OTEL_APISIX_SAMPLER` and `OTEL_COLLECTOR_ADDRESS`.

`OTEL_EXPORTER_OTLP_PROTOCOL` (listed in `deploy/compose/.env.example`), the
per-signal endpoints, and `OTEL_TRACES_EXPORTER` for the Go services aren't
passed, so setting them in `deploy/compose/.env` has no effect. To use one, add it to the service's
`environment`. On Kubernetes, the opt-in component described below sets the
variables.

APISIX loads the `opentelemetry` plugin on every route. Its sampler comes from
`OTEL_APISIX_SAMPLER` and defaults to `always_off`, because with no Collector
listening, each export attempt logs an error, although requests continue. To
send gateway spans and pass `traceparent` to the upstream, set it to
`always_on` together with `OTEL_COLLECTOR_ADDRESS` (default `127.0.0.1:4318`).
The Kubernetes component sets both. The Prometheus endpoint on `:9091` is
enabled unconditionally and only listens on the internal network.

## Kubernetes component

`deploy/k8s/components/otel` is an opt-in kustomize component. Add it to your
overlay:

```yaml
components:
  - ../../components/otel
```

The component does the following:

- Creates the `dxos-otel` ConfigMap with the Collector endpoint.
- Sets `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME`, and
  `OTEL_RESOURCE_ATTRIBUTES` on the Go services.
- Turns on Keycloak tracing, metrics, and JSON logs.
- Enables Kestra traces and OTLP metrics.
- Supplies APISIX's collector address.
- Adds Prometheus scrape annotations for APISIX, Keycloak, and the controller.

Without the component, the base renders exactly as before.

Change the two `dxos-otel` literals to the Collector Service in your cluster.
`deploy/k8s/components/otel/collector-example.yaml` shows a Collector with an
OTLP receiver, Prometheus scraping, `filelog`, `k8sattributes`, and a
placeholder OTLP exporter. Copy and adapt it; it's documentation, not a deployed
workload.

## Privacy

Don't put tokens, passwords, request bodies, query parameters, personal data,
or record contents in span attributes, metric labels, or logs. HTTP spans are
named by the matched route (`GET /api/cap/process/records/{app_id}/{table}/{entity_id}/history`),
not by the full URL. Request logs add only the trace and span identifiers.
Collector pipelines should drop or hash any attribute an operator adds beyond
this contract.

## Verify with a throwaway Collector

1. Start a Collector with an OTLP/HTTP receiver on port `4318` and the
   `debug` exporter (or Jaeger), where the services can reach it. On Compose,
   `127.0.0.1` inside a container is the container itself: attach the
   Collector to the project's network (`opendx-os_default`) and address it by
   its container name.
2. Set `OTEL_EXPORTER_OTLP_ENDPOINT=http://<collector>:4318` in
   `deploy/compose/.env`. For gateway spans, also set
   `OTEL_APISIX_SAMPLER=always_on` and `OTEL_COLLECTOR_ADDRESS=<collector>:4318`.
   Recreate the services with
   `docker compose -f deploy/compose/compose.yaml up -d`.
3. Make one request.

Expected result: one trace spanning APISIX → `dxos-identity` or
APISIX → `cap-process` → Kestra, metrics from the Go services, and a service log
line carrying the request's `trace_id`. Keycloak emits its own spans when
`KC_TRACING_ENABLED=true`.
