---
title: dxos-operator CLI
description: Commands for validating, planning, installing, and reconciling applications.
diataxis: reference
status: active
last_reviewed: 2026-11-30
---

# dxos-operator CLI

```text
dxos-operator <command> [options]
```

| Command | Purpose |
| --- | --- |
| `validate <manifest.yaml>` | Validate a manifest strictly, with no side effects |
| `plan [-format sql\|hasura] <manifest.yaml>` | Print the generated DDL (`sql`, default) or Hasura metadata (`hasura`), with no side effects |
| `apply <manifest.yaml>` | Install or upgrade one application |
| `reconcile [--interval 30s] (--dir <apps-dir> \| <apps-dir>)` | Install exactly the applications in a directory, one package per subdirectory, and uninstall the rest; without `--interval`, run once |
| `export-crd <app-dir>` | Print a `DXApplication` resource for an application package |
| `version` | Print `dxos-operator <version> (DX-OS Open-Core OLP 2026)`. The build stamps `<version>` with `-ldflags "-X main.version=…"`: `make` in `operator/` uses `git describe`, `scripts/install.sh` uses the `VERSION` file, and the container image uses its `VERSION` build argument (default `dev`). `go run` prints `dev` |

The Compose `operator` service runs `reconcile` over `apps/` every 30 seconds; see
[installation](../../tasks/operate/install-compose.md).

## Environment

`apply`, `reconcile`, and `dxos-controller` read these variables:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Operator-privileged PostgreSQL connection (Compose uses `POSTGRES_USER`; never a runtime service account) |
| `HASURA_URL`, `HASURA_ADMIN_SECRET` | Hasura metadata API |
| `KESTRA_URL`, `KESTRA_USER`, `KESTRA_PASSWORD` | Optional. Deploys application workflows to Kestra; without `KESTRA_URL`, the operator does not deploy flows |
| `RAG_PACKAGE_ARTIFACT_ROOT`, `CLAMAV_ADDRESS` | Optional. Stages and scans packaged knowledge sources for cap-ai |

## `dxos-controller` flags

The Kubernetes `DXApplication` controller is a separate binary, `dxos-controller`.

| Flag | Default | Purpose |
| --- | --- | --- |
| `--metrics-bind-address` | `0` | Metrics endpoint address, or `0` to disable |
| `--health-probe-bind-address` | `:8081` | Health probe endpoint address |
| `--leader-elect` | `false` | Enable leader election so only one manager reconciles |
| `--requeue-interval` | `5m` | Drift-repair period for `Ready` resources that do not set `spec.interval` |
| `--reconciliation-timeout` | `10m` | Maximum duration of one reconciliation of a resource, or `0` to disable |
| `--concurrency` | `1` | Maximum number of concurrent reconciles; applies serialize on a database lock |

The controller reconciles cluster-scoped `DXApplication` resources with the same
planner and applier as the `dxos-operator` commands and reports progress in status conditions. Each
resource may:

- override the drift-repair period with `spec.interval`, a positive duration
  such as `30s` or `5m`;
- pause its reconciliation with `spec.suspend`;
- request an immediate reconciliation by setting or changing the
  `dxos.io/reconcileAt` annotation; `status.lastHandledReconcileAt` reports the
  handled value.

The controller also emits reconciliation transitions as Kubernetes events, for
example `Applied`, `DriftRepaired`, and `ApplyFailed`. A failed reconciliation
retries a few times within seconds, then backs off to one attempt per minute
while the conditions keep reporting the failure.
See [installation](../../tasks/operate/install-compose.md#kubernetes-operator-development-cluster).
