# Benchmarks

The harness for the v1.0.0 benchmark suites M, P, L, D and F. It follows the
[benchmark method](../docs/reference/performance.md#benchmark-method) (subject,
environment, data, sampling, invariants and the `opendx-bench-v1` record).
W, O and Q are not scheduled for v1.0.0 and have `NOT_RUN` records.

```bash
bench/run.sh <m|p|l|d|f> --subject <tag>
python3 bench/validate.py bench/results/<tag>
python3 bench/report.py bench/results/<tag>     # writes report.md
```

| File | Purpose |
| --- | --- |
| `record.py`, `lib/benchlib.py` | Write one record; a `PASS` without samples or with a failed invariant becomes `FAIL` |
| `validate.py` | Required fields, subject and environment digest, samples, invariants of load and fault records |
| `report.py` | `report.md`: each suite `PASS`, `FAIL` or `NOT_RUN` with the reason |
| `env.json` | The host fields and their digest (`env:` + 12 hex of SHA-256 of the canonical JSON) |
| `dataset.py` | `--seed 20261203 --requests N`: requests in every state with their work items, row counts and digest; `pg_dump -Fc` snapshot and timed restore |
| `invariants.sql`, `lib/invariants.py` | The five invariants after every load or fault run |
| `m/` | `go test -bench -benchmem -count=10` of the planner and authorization (`*_bench_test.go` next to the code), `benchstat` |
| `p/` | The same list query as organization, department and own scope on 10,000, 100,000 and 1,000,000 rows; `EXPLAIN (ANALYZE, BUFFERS)` |
| `l/` | k6 (official binary, open model): step ramp, then three repetitions at the highest passing rate, on 4 and 2 pinned cores and 10,000 and 100,000 requests; sign-in apart |
| `d/` | `validate`, `plan`, first and unchanged `apply`; archive install to first `Ready` with and without cached project images |
| `f/` | Faults during a steady L run: Kestra restart, cap-process `SIGKILL`, `tc netem` latency and TCP resets in the containers' network namespaces |

## Stack

Suites that need services start a disposable Compose project (`dxos-bench`,
ports 46xxx on 127.0.0.1) from `BENCH_STACK_DIR`: a directory installed from the
release archive with its `scripts/install.sh`. The stack's `.env` comes from
`scripts/init-env.sh`; only the ports and the project name change. Commands
run with `env -i`. The stack and its volumes are removed at the end of a suite.

| Variable | Meaning |
| --- | --- |
| `BENCH_STACK_DIR` | the installed release (compose.yaml, `.env`, `bin/dxos-operator`) |
| `BENCH_ARCHIVE` | the release archive (its `.sha256` next to it) |
| `BENCH_STACK_LOCK` | lock file for a host that runs one stack at a time |
| `BENCH_SNAP_DIR` | where dataset snapshots and raw k6 request logs go (outside the repository) |
| `BENCH_L_CORES`, `BENCH_L_SIZES`, `BENCH_K6_CPUS` | L core counts (default `4 2`), dataset sizes (`10000 100000`), k6 cores (`6,7`) |

Configuration that differs from the shipped defaults applies only to the
disposable stack and is listed in every record's `config_overrides`: the
gateway `limit-count` values are raised (P, L, F), the stack is pinned to a CPU
set (L, F), and benchmark tokens come from a temporary direct-grant Keycloak
client with a one-hour access-token lifespan, deleted after each run. `.env`
and tokens are never written to records or logs.
