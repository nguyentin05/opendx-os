# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""L: load and sizing through the gateway with k6, plus sign-in apart.

usage: l.py prepare <requests>          seed the dataset (bench/dataset.py, seed 20261203), the quote-file pool, take the snapshot
       l.py ramp <label> <stages>       one step ramp ("4:60,8:60,..."); per-step p95 and errors; not a result record
       l.py run <label> <rate> <warmup> <measure> [record]
                                        restore the snapshot, fetch tokens, run k6, drain, check invariants
       l.py signin                      password sign-ins and token refreshes per second

Environment: BENCH_OUT, BENCH_K6 (k6 binary, default k6 on PATH), BENCH_K6_CPUS (default 6,7),
BENCH_L_DRAIN (seconds to wait for the outbox and work items, default 600), BENCH_L_OVERRIDES
(text for config_overrides, ';'-separated), BENCH_L_CONFIG (label of the configuration, e.g. "4 cores, 10000 requests").
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
sys.path.insert(0, str(HERE.parent))
import benchlib  # noqa: E402
import dataset  # noqa: E402
import dx  # noqa: E402
import invariants  # noqa: E402

OUT = pathlib.Path(os.environ.get("BENCH_OUT", "."))
K6 = os.environ.get("BENCH_K6", "k6")
CPUS = os.environ.get("BENCH_K6_CPUS", "6,7")
DRAIN = int(os.environ.get("BENCH_L_DRAIN", "600"))
CONFIG = os.environ.get("BENCH_L_CONFIG", "")
SEED = 20261203
OFFSET, POOL = 500000, 40000
ROWS = int(os.environ.get("BENCH_L_ROWS", "10000"))
SNAP_DIR = pathlib.Path(os.environ.get("BENCH_SNAP_DIR", str(pathlib.Path.home() / "dxos-bench-rc1" / "snap")))
SNAPSHOT = SNAP_DIR / f"l-snapshot-{ROWS}.dump"
OVERRIDES = [x for x in os.environ.get("BENCH_L_OVERRIDES", "").split(";") if x]
USERS = ("an.nguyen", "binh.tran", "cuong.le", "dung.pham")


def prepare(rows):
    assert rows == ROWS, "set BENCH_L_ROWS to the size being prepared"
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    # Leftovers of earlier runs (another size) must not enter this snapshot.
    dx.psql("TRUNCATE core.audit_logs, core.outbox_events, core.files CASCADE; "
            "DO $$ DECLARE t text; BEGIN FOR t IN SELECT format('%I.%I', schemaname, tablename) FROM pg_tables "
            "WHERE schemaname = 'cap_process' LOOP EXECUTE 'TRUNCATE ' || t || ' CASCADE'; END LOOP; END $$;")
    gen_s = dataset.generate(rows, SEED)
    # Quote files: CLEAN metadata rows only (no object), one per iteration, uploaded by the requester of that iteration.
    dx.psql(f"""
INSERT INTO core.files (id, app_id, bucket, object_key, file_name, scan_status, sha256_hash, uploaded_by, mime_type, size_bytes, scanned_at)
SELECT (CASE WHEN i % 2 = 0 THEN 'a' ELSE 'b' END || '0000000-0000-4000-8000-' || lpad(to_hex(i), 12, '0'))::uuid,
       'procurement', 'dxos-attachments', 'bench/' || i, 'quote-' || i || '.pdf', 'CLEAN', repeat('0', 64),
       (SELECT id FROM core.users WHERE split_part(email, '@', 1) = CASE WHEN i % 2 = 0 THEN 'an.nguyen' ELSE 'binh.tran' END),
       'application/pdf', 1000, now()
FROM (SELECT generate_series(0, {POOL - 1}) AS i UNION ALL SELECT generate_series({OFFSET}, {OFFSET + POOL - 1})) g
ON CONFLICT DO NOTHING;
ANALYZE core.files;
""")
    snap_s = dataset.snapshot(SNAPSHOT)
    restore_s = dataset.restore(SNAPSHOT)  # timed once here; every run restores again
    counts = dataset.counts()
    info = {"requests": rows, "seed": SEED, "counts": counts, "digest": benchlib.dataset_digest(counts, SEED),
            "generate_seconds": gen_s, "snapshot_seconds": snap_s, "snapshot_bytes": SNAPSHOT.stat().st_size,
            "restore_seconds": restore_s, "quote_file_pool": 2 * POOL, "seconds": round(time.time() - t0, 1)}
    (OUT / f"l-dataset-{rows}.json").write_text(json.dumps(info, indent=2))
    print(f"[l] dataset ready in {info['seconds']}s: {counts}")


def containers():
    names = subprocess.run(["docker", "ps", "--filter", f"label=com.docker.compose.project={dx.PROJECT}", "--format", "{{.Names}} {{.ID}}"],
                           capture_output=True, text=True).stdout.split("\n")
    out = {}
    for line in filter(None, names):
        name, cid = line.split()
        full = subprocess.run(["docker", "inspect", "-f", "{{.Id}}", cid], capture_output=True, text=True).stdout.strip()
        out[name.removeprefix(dx.PROJECT + "-").rsplit("-", 1)[0]] = pathlib.Path(f"/sys/fs/cgroup/system.slice/docker-{full}.scope/memory.current")
    return out


class Sampler:
    """Peak memory per service (cgroup memory.current each second) and the k6 process CPU (pidstat -p <pid> 1)."""

    def __init__(self):
        self.mem, self.cpu, self.done = {}, [], threading.Event()
        self.paths = containers()

    def start(self, pid):
        self.pidstat = subprocess.Popen(["pidstat", "-h", "-u", "-p", str(pid), "1"], stdout=subprocess.PIPE, text=True,
                                        env=dict(os.environ, LC_ALL="C"))  # 24-hour time: one token, so columns line up
        threading.Thread(target=self._mem, daemon=True).start()
        threading.Thread(target=self._cpu, daemon=True).start()

    def _mem(self):
        while not self.done.is_set():
            for svc, path in self.paths.items():
                try:
                    self.mem[svc] = max(self.mem.get(svc, 0), int(path.read_text()))
                except (OSError, ValueError):
                    pass
            time.sleep(1)

    def _cpu(self):
        col = None
        for line in self.pidstat.stdout:
            f = line.split()
            if line.startswith("#"):
                col = f.index("%CPU") - 1 if "%CPU" in f else None
            elif col is not None and len(f) > col:
                try:
                    self.cpu.append(float(f[col]))
                except ValueError:
                    pass

    def stop(self):
        self.done.set()
        self.pidstat.terminate()
        return {k: round(v / 2**20, 1) for k, v in sorted(self.mem.items())}


def k6(script, work, env, name, extra=()):
    script_env = dict({k: str(v) for k, v in env.items()}, WORK=str(work))
    env = dict(os.environ, **script_env)  # K6_* settings are read from the process environment
    flags = [x for k, v in script_env.items() for x in ("-e", f"{k}={v}")]
    cmd = ["taskset", "-c", CPUS, K6, "run", "--quiet", "--no-color", *flags, *extra, str(HERE / script)]
    log = open(OUT / f"l-{name}-k6.log", "w")
    s = Sampler()
    p = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT)
    s.start(p.pid)
    rc = p.wait()
    mem = s.stop()
    log.close()
    return rc, s.cpu, mem


def metric(m, key, field):
    return ((m.get(key) or {}).get("values") or {}).get(field)


def drain(cond):
    t0 = time.time()
    while time.time() - t0 < DRAIN:
        _, d = invariants.check(cond, 0)
        if d["undelivered"] == 0 and d["missing_work_items"] == 0:
            break
        time.sleep(5)
    return round(time.time() - t0, 1)


def gen_cpu(cpu):
    ncpu = len(CPUS.split(","))
    mx = round(max(cpu) / 100, 2) if cpu else None
    return ({"mean": round(sum(cpu) / len(cpu) / 100, 2) if cpu else None, "max": mx, "cpuset": CPUS, "samples": len(cpu),
             "tool": "pidstat -p <k6 pid> 1"}, mx is not None and mx >= 0.9 * ncpu)


def five_xx_evidence(label, seconds):
    logs = subprocess.run(["docker", "logs", "--since", f"{int(seconds)}s", dx.container("apisix")], capture_output=True, text=True)
    lines = [l for l in (logs.stdout + logs.stderr).splitlines() if re.search(r'" 5\d\d ', l) or "[error]" in l]
    (OUT / f"l-{label}-5xx.log").write_text("\n".join(lines[-400:]) + "\n")


def execute(label, env):
    marker = f"L-{label}"
    reset_s = dataset.restore(SNAPSHOT)
    work = pathlib.Path(tempfile.mkdtemp(prefix="dxos-bench-k6-"))
    try:
        (work / "tokens.json").write_text(json.dumps(dx.direct_tokens(USERS)))
        os.chmod(work / "tokens.json", 0o600)
        t0 = time.time()
        rc, cpu, mem = k6("workload.js", work, dict(env, GW=dx.GW, ORIGIN=dx.UI, MARKER=marker), label)
        wall = round(time.time() - t0, 1)
        summary = json.loads((work / "summary.json").read_text()) if (work / "summary.json").exists() else None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if summary is not None:
        (OUT / f"l-{label}-summary.json").write_text(json.dumps(summary, indent=1))
    return marker, reset_s, rc, cpu, mem, wall, summary


def ramp(label, stages):
    marker, reset_s, rc, cpu, mem, wall, summary = execute(label, {"STAGES": stages, "RATE": 1})
    if summary is None:
        raise SystemExit(f"k6 produced no summary (exit {rc}); see l-{label}-k6.log")
    m = summary["metrics"]
    steps, best, first_fail = [], None, None
    for i, (r, d) in enumerate(tuple(map(int, x.split(":"))) for x in stages.split(",")):
        T = f"{{step:{i}}}"
        p95, err = metric(m, f"http_req_duration{T}", "p(95)"), metric(m, f"http_req_failed{T}", "rate") or 0.0
        reqs = metric(m, f"http_reqs{T}", "count") or 0
        if not reqs:  # the ramp stopped before this step
            steps.append({"rate": r, "seconds": d, "requests": 0, "reached": False})
            continue
        ok = p95 is not None and p95 < 500 and err < 0.01
        steps.append({"rate": r, "seconds": d, "requests": metric(m, f"http_reqs{T}", "count"), "p50": metric(m, f"http_req_duration{T}", "med"),
                      "p95": p95, "p99": metric(m, f"http_req_duration{T}", "p(99)"), "error_rate": round(err, 5),
                      "status_5xx": metric(m, f"status_5xx{T}", "count") or 0, "pass": ok})
        if ok and first_fail is None:
            best = r
        elif not ok and first_fail is None:
            first_fail = r
    g, sat = gen_cpu(cpu)
    cond = f"r.vendor_name = '{marker}'"
    drain_s = drain(cond)
    res = {"config": CONFIG, "stages": stages, "steps": steps, "highest_passing_step": best, "first_failing_step": first_fail,
           "dropped": metric(m, "dropped_iterations", "count") or 0, "generator_cpu_cores": g, "generator_saturated": sat,
           "peak_memory_mib": mem, "reset_seconds": reset_s, "drain_seconds": drain_s, "wall_seconds": wall}
    (OUT / f"l-{label}.json").write_text(json.dumps(res, indent=2))
    print(f"[l] ramp {label}: highest passing {best}, first failing {first_fail}, gen max {g['max']}")
    print("JSON " + json.dumps({"best": best, "first_fail": first_fail}))


def run(label, rate, warmup, measure, record):
    marker, reset_s, rc, cpu, mem, wall, summary = execute(label, {"RATE": rate, "WARMUP": warmup, "MEASURE": measure})
    if summary is None:
        benchlib.not_run("L", f"load {label}", f"k6 produced no summary (exit {rc}); see l-{label}-k6.log")
        return None
    m = summary["metrics"]
    S = "{scenario:measure}"
    reqs = metric(m, f"http_reqs{S}", "count") or 0
    lat = {"p50": metric(m, f"http_req_duration{S}", "med"), "p95": metric(m, f"http_req_duration{S}", "p(95)"),
           "p99": metric(m, f"http_req_duration{S}", "p(99)"), "max": metric(m, f"http_req_duration{S}", "max"), "samples": reqs}
    failed = metric(m, f"failed_requests{S}", "count") or 0  # HTTP errors and GraphQL errors (HTTP 200 with "errors")
    err = max(metric(m, f"http_req_failed{S}", "rate") or 0.0, failed / reqs if reqs else 0.0)
    status_502 = metric(m, "status_502", "count") or 0
    status_5xx = metric(m, "status_5xx", "count") or 0
    ok_all = metric(m, "ok_commands_all", "count") or 0
    dropped = metric(m, f"dropped_iterations{S}", "count") or 0
    iters = metric(m, f"iterations{S}", "count") or 0
    cond = f"r.vendor_name = '{marker}'"
    drain_s = drain(cond)
    if status_5xx:
        five_xx_evidence(label, wall + drain_s + 30)
    inv, details = invariants.check(cond, int(status_5xx), int(ok_all))
    g, saturated = gen_cpu(cpu)
    passes = lat["p95"] is not None and lat["p95"] < 500 and err < 0.01
    res = {
        "config": CONFIG, "arrival_rate_per_second": rate, "requests_per_iteration": 5, "iterations": iters, "requests": reqs,
        "throughput_rps": round(reqs / measure, 1) if measure else None,
        "latency_ms": {k: (round(v, 2) if isinstance(v, float) else v) for k, v in lat.items()},
        "error_rate": round(err, 5), "failed_requests": failed, "dropped": dropped, "status_502": status_502, "status_5xx": status_5xx,
        "generator_cpu_cores": g, "generator_saturated": saturated, "service_level_pass": passes, "k6_exit": rc,
        "peak_memory_mib": mem, "reset_seconds": reset_s, "drain_seconds": drain_s, "wall_seconds": wall,
        "invariant_details": details, "k6": subprocess.run([K6, "version"], capture_output=True, text=True).stdout.strip(),
    }
    print(f"[l] {label}: rate {rate}/s p95 {lat['p95']} err {err:.4f} 5xx {status_5xx} gen max {g['max']} pass {passes} inv {inv}")
    if record:
        dd = json.loads((OUT / f"l-dataset-{ROWS}.json").read_text())["digest"]
        status = "PASS" if passes and not saturated else "FAIL"
        reason = "" if status == "PASS" else ("generator saturated: run invalid" if saturated else "service level not met (p95 < 500 ms, errors < 1%)")
        benchlib.write_record(benchlib.make_record(
            "L", f"load {label}", status=status, results=res, invariants=inv, dataset=dd, overrides=OVERRIDES, reason=reason,
            sampling={"warmup_seconds": warmup, "measure_seconds": measure, "repetitions": 1, "model": "ramping-arrival-rate (warm-up ramp, then constant)"},
            notes=["one repetition; the configuration's summary record holds the median of three",
                   "dataset restored from a pg_dump -Fc snapshot before the run; quote files are pre-seeded CLEAN metadata rows",
                   "tokens from a temporary Keycloak client with direct grants, deleted after; nobody signs in inside the loop",
                   "images built locally from the release archive (see subject.images_note)"]))
    return res


def signin():
    work = pathlib.Path(tempfile.mkdtemp(prefix="dxos-bench-k6-"))
    try:
        (work / "signin.json").write_text(json.dumps({"password": dx.PW}))
        os.chmod(work / "signin.json", 0o600)
        dur = int(os.environ.get("BENCH_L_SIGNIN_SECONDS", "60"))
        rc, cpu, _ = k6("signin.js", work, {"KC": dx.KC, "ORIGIN": dx.UI, "VUS": os.environ.get("BENCH_L_SIGNIN_VUS", "5"), "DURATION": dur}, "signin")
        summary = json.loads((work / "signin-summary.json").read_text()) if (work / "signin-summary.json").exists() else None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if summary is None:
        benchlib.not_run("L", "sign-in apart", f"k6 produced no summary (exit {rc}); see l-signin-k6.log")
        return
    (OUT / "l-signin-summary.json").write_text(json.dumps(summary, indent=1))
    m = summary["metrics"]
    g, sat = gen_cpu(cpu)
    for op, counter, trend, failc in (("password sign-ins", "signins_ok", "signin_ms", "signin_failures"),
                                      ("token refreshes", "refreshes_ok", "refresh_ms", "refresh_failures")):
        n = metric(m, counter, "count") or 0
        fails = metric(m, failc, "count") or 0
        res = {"config": CONFIG, "samples": n, "per_second": round(n / dur, 2), "latency_ms": {k: metric(m, trend, f) for k, f in
               (("p50", "med"), ("p95", "p(95)"), ("p99", "p(99)"), ("max", "max"))}, "failures": fails,
               "vus": int(os.environ.get("BENCH_L_SIGNIN_VUS", "5")), "seconds": dur, "generator_cpu_cores": g, "generator_saturated": sat}
        ok = n > 0 and fails == 0 and not sat
        benchlib.write_record(benchlib.make_record(
            "L", f"sign-in apart: {op}", status="PASS" if ok else "FAIL", results=res, overrides=OVERRIDES,
            reason="" if ok else ("generator saturated" if sat else f"{fails} failures"),
            sampling={"measure_seconds": dur, "repetitions": 1, "model": "constant VUs (closed loop): completed operations per second"},
            invariants={k: "NOT_APPLICABLE" for k in benchlib.INVARIANTS},
            notes=["direct to Keycloak (the UI's OIDC origin), authorization code + PKCE with client dxos-portal",
                   "closed loop on purpose: one VU per demo account, because concurrent sign-ins of one account fail (dry-run finding L-3)"]))


def summarize(cores, rate, ramp_label, labels):
    """One record per configuration: capacity = the rate whose median of three repetitions passes."""
    import statistics
    recs = []
    for lb in labels:
        f = OUT / f"l-load-{benchlib._slug(lb)}.json"
        if f.exists():
            recs.append(json.loads(f.read_text()))
    ramp = json.loads((OUT / f"l-{ramp_label}.json").read_text()) if (OUT / f"l-{ramp_label}.json").exists() else None
    target = f"capacity, {cores} cores, {ROWS} requests"
    if not recs:
        benchlib.not_run("L", target, "no measured repetition completed")
        return
    res = [r["results"] for r in recs]
    med = lambda xs: statistics.median(xs)
    lat = {k: med([r["latency_ms"][k] for r in res]) for k in ("p50", "p95", "p99", "max")}
    lat["samples"] = sum(r["latency_ms"]["samples"] for r in res)
    err = med([r["error_rate"] for r in res])
    inv = {k: ("PASS" if all(r["invariants"][k] == "PASS" for r in recs) else "FAIL") for k in benchlib.INVARIANTS}
    sat = any(r["generator_saturated"] for r in res)
    passes = lat["p95"] < 500 and err < 0.01 and len(recs) >= 3
    mem = {}
    for r in res:
        for k, v in (r.get("peak_memory_mib") or {}).items():
            mem[k] = max(mem.get(k, 0), v)
    results = {
        "config": CONFIG, "capacity_iterations_per_second": rate if passes else None, "arrival_rate_per_second": rate,
        "requests_per_iteration": 5, "capacity_requests_per_second": rate * 5 if passes else None,
        "latency_ms": lat, "latency_spread_ms": {k: [min(r["latency_ms"][k] for r in res), max(r["latency_ms"][k] for r in res)] for k in ("p50", "p95", "p99")},
        "error_rate": err, "error_rate_spread": [min(r["error_rate"] for r in res), max(r["error_rate"] for r in res)],
        "dropped": sum(r["dropped"] for r in res), "throughput_rps": med([r["throughput_rps"] for r in res]),
        "generator_cpu_cores": {"max": max((r["generator_cpu_cores"]["max"] or 0) for r in res), "cpuset": CPUS},
        "generator_saturated": sat, "peak_memory_mib": mem, "repetitions": [r["target"] for r in recs],
        "repetition_status": [r["status"] for r in recs], "drain_seconds": [r["results"]["drain_seconds"] for r in recs],
        "ramp": ramp and {"stages": ramp["stages"], "steps": ramp["steps"], "highest_passing_step": ramp["highest_passing_step"],
                          "first_failing_step": ramp["first_failing_step"]},
    }
    status = "PASS" if passes and not sat else "FAIL"
    reason = "" if status == "PASS" else ("generator saturated" if sat else f"median of {len(recs)} repetitions at {rate}/s does not meet the service level")
    benchlib.write_record(benchlib.make_record(
        "L", target, status=status, results=results, invariants=inv, dataset=recs[0]["dataset_digest"], overrides=OVERRIDES, reason=reason,
        sampling={"warmup_seconds": 60, "measure_seconds": 120, "repetitions": len(recs), "model": "ramping-arrival-rate; step ramp to find the rate, then constant rate repetitions"},
        notes=["latency and error rate are the median of the repetitions; spread is [min, max]",
               "capacity: highest arrival rate (iterations/s, 5 requests each) whose median of three repetitions has p95 < 500 ms and errors < 1%",
               "images built locally from the release archive (see subject.images_note)"]))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "prepare":
        prepare(int(sys.argv[2]))
    elif cmd == "ramp":
        ramp(sys.argv[2], sys.argv[3])
    elif cmd == "run":
        r = run(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), len(sys.argv) > 6 and sys.argv[6] == "record")
        print("JSON " + json.dumps({"pass": bool(r and r["service_level_pass"] and not r["generator_saturated"]),
                                    "p95": r and r["latency_ms"]["p95"], "err": r and r["error_rate"]}))
    elif cmd == "signin":
        signin()
    elif cmd == "summarize":
        summarize(sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5:])
