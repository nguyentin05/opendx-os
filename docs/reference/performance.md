---
title: Performance
description: Benchmark method, environment, and measured results for OpenDX-OS releases.
diataxis: reference
status: active
last_reviewed: 2026-12-03
---

# Performance

This page has four parts: the [method](#benchmark-method) every benchmark
follows, the [results for v1.0.0-rc.1](#results-for-v100-rc1) measured under
that method, the [earlier informal rounds](#measured-results), and the
[suites still to run](#suites-still-to-run-for-v100) for v1.0.0.

!!! warning "One shared workstation, synthetic data"
    The v1.0.0-rc.1 results come from one shared workstation, not a dedicated
    host, with the load generator on the same machine and synthetic data. Suites
    M, P, L and D pass; F fails on two invariants in two of its three runs; W, O
    and Q are not run. Compare them only with results from the same machine
    and method, and not with other products.

## Benchmark method

A benchmark result is evidence only when another person can tell exactly what
was measured, on what, and how, and can run it again. Results use the statuses
of [verification](../contribute/verification.md#recording-results).

### Subject

- Measure one exact revision: a release candidate or release tag, identified by
  its full commit SHA, the archive SHA-256, and the image digests. Never measure
  a dirty tree, a branch tip that may move, or a pull request merge ref.
- Install from the release archive and the published images.
- Record any configuration that differs from the shipped defaults. Raising the
  gateway rate limits for a load run is allowed only on a disposable benchmark
  stack and must be stated next to the result.

### Environment

- Use a dedicated host. Record the CPU model, logical CPU count, memory, disk
  type, kernel, Docker and Compose versions, and the cloud instance type when
  there is one.
- For sizing runs, pin the stack's containers to a CPU set (`cpuset`) of 2 or 4
  cores and run the load generator on other cores. Record the CPU frequency
  governor; use `performance` when the host allows it.
- Record the environment as a short digest (a hash of the recorded fields), so
  that two results are compared only when their environments match.

### Data

- Generate the dataset with a script and a fixed random seed. Record the row
  counts per table and a dataset digest (SHA-256 of the sorted row counts and
  the seed).
- Reset to the same dataset before each run. A run that starts from leftover
  data is invalid.

### Sampling

- **Warm up, then measure.** Discard a warm-up period (load: 60 s; micro: the
  Go benchmark's own warm-up plus `-count=10`) and report only the measured
  window.
- **Repeat.** Run each measurement three times and report the median of the
  three runs, with the spread.
- **Report the distribution:** p50, p95, p99, and maximum latency, throughput,
  and error rate; for micro benchmarks, ns/op, B/op, and allocs/op.
- **Open model for load.** Drive load at a fixed or ramping arrival rate, not
  with a fixed number of looping users: a closed loop slows down with the
  system and hides queueing (coordinated omission). Report requests that could
  not be sent on time as dropped.
- **Measure the generator.** Record the load generator's own CPU use. A run in
  which the generator saturates is invalid.

### Invariants

A performance number is valid only if the system stayed correct while it was
produced. After every load or fault run:

| Invariant | Check |
| --- | --- |
| No server errors | No `5xx` responses outside the injected fault window |
| Every accepted command is audited once | Audit rows for the run equal the successful commands |
| Every committed event is delivered | No outbox event left undelivered after the drain period |
| Every workflow effect happens once | Processed workflow steps equal the effects the commands require; no duplicates |
| No orphan work items | No open work item on a record whose state no longer expects one |

A violated invariant makes the run FAIL, whatever its latency.

### Thresholds

- **Load suites:** a load level passes when the p95 latency of all requests is
  below 500 ms and fewer than 1% of requests fail. p99 is reported, not gated.
  The capacity of a configuration is the highest arrival rate that still
  passes.
- **Micro benchmarks:** each records an allocation ceiling with the result.
  Absolute time thresholds are not used across different hardware.
- **Relative comparison (planned after v1.0.0):** once a control revision is
  pinned, a change is compared with it on the same host in three alternating
  candidate and control pairs; a median p50 ratio above 1.5, or a throughput
  ratio below 1/1.5, is a regression.

### Result record

Each measurement produces one JSON record; the report for a release is
generated from the records.

```json
{
  "schema": "opendx-bench-v1",
  "suite": "load",
  "target": "procurement workload, 4 cores pinned",
  "subject": {
    "tag": "v1.0.0-rc.1",
    "commit": "<40-character SHA>",
    "archive_sha256": "<sha256>",
    "images": {"opendx-cap-process": "sha256:<digest>"}
  },
  "environment_digest": "env:<hash>",
  "dataset_digest": "sha256:<hash>",
  "config_overrides": ["gateway limit-count raised"],
  "sampling": {"warmup_seconds": 60, "measure_seconds": 120, "repetitions": 3, "model": "ramping-arrival-rate"},
  "results": {
    "arrival_rate_per_second": 300,
    "latency_ms": {"p50": 0, "p95": 0, "p99": 0, "max": 0},
    "error_rate": 0.0,
    "dropped": 0,
    "generator_cpu_cores": 0.0
  },
  "invariants": {"server_errors": "PASS", "audit": "PASS", "outbox": "PASS", "effects_once": "PASS", "orphans": "PASS"},
  "status": "PASS"
}
```

The values in this example are placeholders. A missing or zero-sample
measurement is FAIL or NOT_RUN, never PASS.

### Acceptance

1. Choose the subject tag and record its SHA, archive SHA-256, and image digests.
2. Record the environment and its digest.
3. Run every suite; write one record per measurement.
4. Check every record: required fields present, invariants checked, samples
   non-zero.
5. Generate the report from the records. Each suite shows PASS, FAIL, or
   NOT_RUN with its reason.
6. Link the report and the records from the release notes.

### Reporting rules

- State the limits next to the numbers: one host, synthetic data, the generator
  location, any changed configuration.
- Compare only results that share this method and an environment digest; do not
  compare with numbers another project produced with its own method.
- Keep results that would expose an unfixed security issue out of public pages
  until the fix is released.
- A benchmark that cannot reach a required input fails and says why.

### Prior art

- Pinned subject revisions, provenance in each result record, allocation
  ceilings, and paired control comparisons, as in
  [synapse-ce](https://github.com/KKloudTarus/synapse-ce)'s performance and
  benchmark acceptance workflows.
- The open and closed load models in
  [k6](https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/open-vs-closed/).
- Noise reduction for end-to-end runs from
  [Hasura](https://hasura.io/blog/decreasing-latency-noise-and-maximizing-performance-during-end-to-end-benchmarking).
- Counting completed rather than started work, from
  [Camunda](https://blog.bernd-ruecker.com/how-to-benchmark-your-camunda-8-cluster-48ada4b047b6).

## Results for v1.0.0-rc.1

Measured under this method on one shared workstation with synthetic data. The
[full results](https://github.com/nguyentin05/opendx-os/blob/main/benchmarks/v1.0.0-rc.1.md)
give every run, the setup, and the limits.

| Suite | Verdict | Headline |
| --- | --- | --- |
| M Micro | PASS | A plan for 50 tables in 24 ms; a permission check in about 1 µs |
| P Permission overhead | PASS | p95 latency at most 395 ms on 1,000,000 rows, in every scope |
| L Load and sizing | PASS | 80 requests per second on 4 cores and on 2 cores (60 on 2 cores with 100,000 requests) |
| D Deployment | PASS on Compose | Apply in 4.2 s; install to the first `Ready` application in 111 s with cached images |
| F Correctness under faults | FAIL | Two of three runs broke an invariant |
| W, O, Q | NOT_RUN | Not scheduled for v1.0.0 |

## Measured results

The rounds below were made before the method existed, on commits of `main`.
Each is a single observation, and no load was driven at a controlled arrival
rate: use them as indications of scale, not as capacity figures.

### Subjects and environments

| Round | Date | Subject (commit on `main`) | Environment |
| --- | --- | --- | --- |
| R1 Compose | 2026-11-29 | `f3d66e67e3d54098ec4a67f4570ddeaf3a472fd0` | **W**: one workstation, 8 logical CPUs, 15 GB RAM (about 6 GB free at the start, shared with a kind cluster), Docker 29, Compose v5.1.3. Stack built from source, base stack plus the AI overlay, ports on `127.0.0.1`, demo data from `scripts/seed-demo.py` |
| R1 kind | 2026-11-29 | `f3d66e67e3d54098ec4a67f4570ddeaf3a472fd0` | **K**: kind v0.33.0, node image `kindest/node:v1.37.0`, on workstation W. The development cluster of `scripts/k8s/dev-cluster.sh`: PostgreSQL, Hasura, and the controller only (no Kestra, no cap-process), controller `--requeue-interval=20s` |
| R1 EKS | 2026-11-29 | Images built from `f30523c99e944cbad30f087bd028e7277912c1bc`, deployed by digest | **E**: an Amazon EKS v1.36.5 cluster, 2 nodes, region ap-southeast-2, one ALB, the `components/keda` component. The client was in Vietnam: about 1 s of each request time is TLS round trips |
| R2 AI | 2026-11-29 | `1f0ab4c859c577d077c47e3dc2c2307487fa530c` | Workstation W, Compose with the AI overlay, `AI_MODEL_TIMEOUT_SECONDS=60`. Hosted models on the OpenRouter free tier (LLM `nvidia/nemotron-3-ultra-550b-a55b:free`, EMBEDDING `nvidia/nemotron-3.5-embed-8b:free`, dimension 4096) |
| R3 Compose | 2026-11-30 | `f9569260806cd10379f4136e399236c3ac58561d` | Workstation W, Compose with the AI overlay started by `make ai-up`; hosted models and timeouts as in R2 |
| R3 kind | 2026-11-30 | `f9569260806cd10379f4136e399236c3ac58561d` | Environment K |

All rounds used the shipped defaults except for shifted ports (and, in R1 and
R2, the Keycloak and UI origins that follow them), the Compose project name, the
AI timeouts named above, and a database name for one test script in R3.

### Deployment (suite D)

| Measurement | Result | Round |
| --- | --- | --- |
| Hot-add on Compose: copy a package (a renamed copy of `apps/process-fixture` with its workflow) into `apps/` until `Ready` | 29.2 s | R1 Compose |
| The same, on a quiet stack | 24.3 s | R3 Compose |
| The same, while Kestra was still working through about 76 executions left by a fault test | 45.8 s | R3 Compose |
| Remove that package until `Removed` (data kept) | 42 s (R1); 27.6 s and 49.8 s (R3) | R1, R3 Compose |
| `kubectl apply` of the `process-fixture` `DXApplication` until `Ready` | 7.3 s | R1 kind |
| `kubectl apply` of the `procurement` `DXApplication` until `Ready` | 5 s | R1 kind |
| The same `process-fixture` resource until `Ready`, all conditions true | 25.7 s | R1 EKS |
| Version raised with an added nullable column, until the new `activeVersion` | 5.3 s | R1 kind |
| `kubectl delete` of a `DXApplication` until the command returned | 6.9 s (kind); 17.7 s (EKS) | R1 kind, R1 EKS |
| Hasura permission removed by hand, until restored by the periodic reconcile | 12 s (20 s requeue, kind); 26 s (EKS) | R1 kind, R1 EKS |
| The same, with the `dxos.io/reconcileAt` annotation set | 1 s | R1 kind |
| The same, with `spec.interval: 90s` | 72 s | R1 kind |
| Database grant revoked by hand, until restored | 6 s | R3 kind |
| Permission and grant added by hand outside the plan, until removed | 11 s | R3 kind |
| Standby controller (two replicas, `--leader-elect`) taking over after the leader pod was deleted | 15 s | R1 kind |
| `docker compose up -d --build` of the base stack on a fresh clone | 82 s | R1 Compose |
| `make ai-up` (base stack and AI overlay) on a fresh clone | 3 min 35 s | R3 Compose |
| `scripts/k8s/dev-cluster.sh up` | 3 min 22 s (R1); 3 min 28 s (R3) | R1, R3 kind |

The Compose hot-add time includes the wait for the next pass of the Operator
(`OPERATOR_RECONCILE_INTERVAL`, `30s` by default), so it depends on when the
package lands relative to a pass.

### Scale from zero on Kubernetes

| Measurement | Result | Round |
| --- | --- | --- |
| First request to cap-process from zero replicas (record history `GET`), through the public endpoint | 2.59 s (1.12 s warm) | R1 EKS |
| First request to cap-hr from zero replicas (`/api/cap/hr/me`) | 2.16 s (1.09 s warm) | R1 EKS |
| Scale back to zero after the last request | About 5 min (`scaledownPeriod: 300`) | R1 EKS |

### Faults and recovery (suite F)

Requests through the gateway while an upstream service is stopped or killed
(R3 Compose, fault matrix over identity, Hasura, cap-process, Kestra, and APISIX):

| Measurement | Result |
| --- | --- |
| Slowest call of any client while an upstream was down | 2.01 s (a `504` from the UI proxy, or a GraphQL read) |
| Upload, command, and download with cap-process stopped or killed | `503` in 0.00 to 0.14 s, one `504` at 2.00 s |
| Records left half-written | None (every created record consistent) |

Recovery after the service was started again (R1 Compose: a requester loops
upload, scan, insert, and submit while a manager reads every 0.5 s; the service
is stopped with `docker stop`, or killed with `SIGKILL`, for 12 s):

| Service | Recovery after `stop` | Recovery after `kill` |
| --- | --- | --- |
| PostgreSQL | 6.9 s | 2.0 s |
| Keycloak | 0.8 s (no errors while down: cached keys and tokens) | 0.4 s |
| dxos-identity | 0.2 s | 0.6 s |
| Hasura | 0.9 s | 5.1 s |
| APISIX | 2.3 s | 3.2 s |
| cap-process | 29.2 s | 16.5 s |
| Kestra | 0.4 s (no errors while down: the outbox retries) | 0.4 s |
| ClamAV (scans resume) | 20.5 s | 14.4 s |
| cap-ai | 0.1 s | 0.6 s |
| cap-ai-worker | 0.1 s | 0.1 s |

Workflow effects after faults (R3 Compose): a 10-run fault matrix with 137
submits, a Kestra `SIGKILL` 1 s after 60 parallel submits, and PostgreSQL
killed during 80 parallel submits. Right after the faults, some requests had no
review work item yet and 31 events were waiting for delivery. After the
5-minute redelivery window: **0 of 277 requests missing a work item, 0
duplicates**, and all 293 events delivered with no error.

PostgreSQL killed during 80 parallel submits (R1 and R3 Compose): 27 commands
committed and 53 returned `503`. Retrying all 80 with the same idempotency keys
gave 80 successes; the 27 committed ones returned their original result, and
every record had exactly one audit row, one event, and one command receipt.
PostgreSQL answered reads again 1.1 s after it was started (R1).

Backup and restore (R3 Compose): a backup taken with the documented procedure,
all data volumes removed, and the restore run. All 13 compared row counts were
equal (users, roles, applications, files, audit, AI documents and chunks, Kestra
executions, and others); sign-in, reads, attachment downloads, and library
downloads worked, and a new submit got its review work item 4 s later. The duration of
backup and restore was not measured.

### Interactive latency

| Measurement | Result | Round |
| --- | --- | --- |
| Assistant, grounded answer with one citation (1 query embedding and 2 LLM calls) | 12.2 s | R3 Compose |
| Assistant, question about another user's private document (no evidence) | 11.9 s | R3 Compose |
| Assistant, grounded answer with one slow LLM call (23.2 s) | 31.8 s | R3 Compose |
| Assistant, general answer without retrieval | 3.7 s | R2 AI |
| Model probes (LLM and EMBEDDING) | 5.3 s and 5.2 s (R3); 6.7 s and 5.8 s (R2) | R2, R3 |
| Small PDF and Markdown documents indexed (`READY`) | Within 5 s | R3 Compose |
| Sign-in with authorization code and PKCE, three demo users | 376, 418, and 527 ms | R3 Compose |
| First GraphQL list after start (cold), then later lists | 1.0 s, then 4 to 50 ms | R2 AI |
| 210 timed calls through the UI origin | Median 19 ms, maximum 260 ms | R2 AI |
| Live update: a manager's subscription receiving a submitted request | 0.89 s after the command | R1 Compose |
| Review work item visible after a submit | 3 s | R3 Compose |
| 5,000 requests inserted, then scoped list pages per role | 5.9 s to insert; 10 to 78 ms per page | R1 Compose |

Model latency depends on the provider: the hosted free-tier models above
dominate every Assistant time in this table.

### Known issue under bursts

1,150 small GraphQL requests from one client, 20 in parallel (R3 Compose):
1,138 returned `200` and 12 returned `502` (about 1%), from connections to
Hasura closed while the gateway reused them. At normal use no `502` was seen
(0 of 37 calls in the R3 smoke test, 0 of 522 in R2).

## Suites still to run for v1.0.0

!!! note "Status for v1.0.0"
    M, P, L, D and F have records for v1.0.0-rc.1 (see
    [the results](#results-for-v100-rc1)). Still to run: W, O and Q, and the
    Kubernetes rows of D and F.

| ID | Suite | What it measures | Runs on | Priority |
| --- | --- | --- | --- | --- |
| M | Micro | Go benchmarks without a database or service: the Operator planner (`BuildPlan`, `GenerateDDL`, `GenerateHasuraOperations`) on generated manifests with 5, 20, and 50 tables, and capability authorization (`CanSee`, `Matches`) with own, department, and organization scopes and with nested record filters. ns/op, B/op, allocs/op, and an allocation ceiling each | Any machine | Required |
| L | Load and sizing | Through the gateway, as signed-in users: create a procurement request, list open requests with a filter, run the next command, read the history, list one's own requests. Datasets of 10,000 and 100,000 requests; ramping arrival rate until the service level fails; repeated with the stack pinned to 2 and 4 cores; peak memory per service. Password sign-ins and token refreshes measured apart | Benchmark host | Required |
| P | Permission overhead | The same list query as organization, department, and own scope on 10,000, 100,000 and 1,000,000 rows; p50 and p95 per scope and size, with the `EXPLAIN (ANALYZE, BUFFERS)` plan | Benchmark host | Required |
| W | Workflow throughput | Completed effects per second, lag from command commit to the visible work item (p50, p95), outbox backlog, and drain time after a burst | Benchmark host | Recommended |
| D | Deployment | `validate`, `plan`, and `apply` times for the procurement manifest (first and unchanged re-apply); install to first ready application from an empty VM, with and without cached images; `DXApplication` to `Ready` on EKS; drift repair time and the cost of the drift check per reconcile; 1, 10, and 50 resources to `Ready` with controller CPU and memory (`controller_runtime_reconcile_time_seconds`, `workqueue_depth`) | Benchmark host, EKS | Required |
| F | Correctness under faults | During a steady load run: Kestra restart, cap-process killed mid-command, controller pod deleted mid-reconcile, latency and connection resets between cap-process and Kestra and between services and PostgreSQL. Recovery time and retried deliveries; every invariant must hold | Benchmark host | Required |
| O | Operations | Two-hour soak at half capacity (memory slope, connections, outbox and audit growth); backup and restore drill with 100,000 requests and their files (recovery time and point); idle footprint and image sizes; hosting cost of a VM that meets the sizing | Benchmark host | Recommended |
| Q | Quality | Recall@k and MRR of personal-library search on a labeled Vietnamese question set with a lexical baseline; Workspace UI Lighthouse and axe scores, and bundle size; OpenSSF Scorecard; image and baseline web scans | Benchmark host, CI | Optional |

Out of scope for v1.0.0: comparisons with other products, a CI regression gate
with a pinned control revision, and multi-node or high-availability
deployments. Results are published in
[`benchmarks/`](https://github.com/nguyentin05/opendx-os/tree/main/benchmarks); the
benchmark scripts and raw records are kept outside the repository.

## Related

- [Verification and evidence](../contribute/verification.md)
- [Deploy on Kubernetes](../tasks/operate/deploy-kubernetes.md)
- [Workflow deployment and events](api/events.md)
- [Backup and restore](../tasks/operate/backup-restore.md)
