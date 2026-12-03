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
"""F: correctness under faults during a steady L run.

usage: steady.py <rate> <measure seconds>

Restores the L dataset (BENCH_L_ROWS), runs the L workload at a constant
<rate> (60 s warm-up, then <measure> seconds) and injects the faults of
SCHEDULE at fixed offsets from the k6 start. k6 writes every request to a CSV
file; each fault's window is [injection, end of the fault + GRACE]. After the
run the outbox and work items drain (BENCH_L_DRAIN), then every invariant is
checked; a 5xx outside all fault windows fails server_errors.

Network faults run in the target container's network namespace from a small
image with tc and iptables (BENCH_NETTOOLS, built by f/run.sh).
"""
import csv
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "l"))
import l as L  # noqa: E402
from l import benchlib, dataset, dx, invariants  # noqa: E402

NET = os.environ.get("BENCH_NETTOOLS", "dxos-bench-nettools:local")
GRACE = 30
OUT = L.OUT


def sh(*cmd, check=True):
    return subprocess.run(cmd, capture_output=True, text=True, check=check).stdout.strip()


def netns(service, script):
    sh("docker", "run", "--rm", "--net", f"container:{dx.container(service)}", "--cap-add", "NET_ADMIN", NET, "sh", "-c", script)


def healthy(service, limit=300):
    t0 = time.time()
    while time.time() - t0 < limit:
        st = sh("docker", "inspect", "-f", "{{.State.Running}} {{if .State.Health}}{{.State.Health.Status}}{{end}}", dx.container(service), check=False)
        if st.startswith("true") and ("unhealthy" not in st and "starting" not in st):
            return round(time.time() - t0, 1)
        time.sleep(0.5)
    return None


def ip(service):
    return sh("docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}", dx.container(service)).split()[0]


def kestra_restart():
    sh("docker", "restart", dx.container("kestra"))
    return {"healthy_after_seconds": healthy("kestra")}


def cap_process_kill():
    sh("docker", "kill", dx.container("cap-process"))
    time.sleep(1)
    if sh("docker", "inspect", "-f", "{{.State.Running}}", dx.container("cap-process")) != "true":
        sh("docker", "start", dx.container("cap-process"))  # the restart policy did not bring it back
        restarted_by = "docker start"
    else:
        restarted_by = "restart policy"
    return {"restarted_by": restarted_by, "healthy_after_seconds": healthy("cap-process")}


def latency(service, ms, secs):
    def run():
        netns(service, f"tc qdisc add dev eth0 root netem delay {ms}ms {ms // 4}ms")
        try:
            time.sleep(secs)
        finally:
            netns(service, "tc qdisc del dev eth0 root")
        return {"delay_ms": ms, "jitter_ms": ms // 4, "seconds": secs, "interface": f"{service} eth0 (all its traffic)"}
    return run


def resets(service, rule, secs, what):
    def run():
        netns(service, f"iptables -A {rule} -j REJECT --reject-with tcp-reset")
        try:
            time.sleep(secs)
        finally:
            netns(service, f"iptables -D {rule} -j REJECT --reject-with tcp-reset")
        return {"seconds": secs, "rule": f"{service}: iptables {rule} REJECT tcp-reset", "what": what}
    return run


def schedule():
    kestra = ip("kestra")
    return [  # offset from k6 start (s), name, action
        (90, "Kestra restart", kestra_restart),
        (180, "cap-process killed mid-command (SIGKILL)", cap_process_kill),
        (270, "latency cap-process to Kestra (netem 200 ms on Kestra)", latency("kestra", 200, 60)),
        (360, "latency services to PostgreSQL (netem 50 ms on PostgreSQL)", latency("postgres", 50, 60)),
        (450, "connection resets cap-process to Kestra", resets("cap-process", f"OUTPUT -p tcp -d {kestra} --dport 8080", 20, "cap-process to Kestra")),
        (510, "connection resets services to PostgreSQL", resets("postgres", "INPUT -p tcp --dport 5432", 10, "every service to PostgreSQL")),
    ]


def main():
    rate, measure = int(sys.argv[1]), int(sys.argv[2])
    marker = "L-f-steady"
    reset_s = dataset.restore(L.SNAPSHOT)
    plan = schedule()
    faults = []
    work = pathlib.Path(tempfile.mkdtemp(prefix="dxos-bench-k6-"))
    raw = pathlib.Path(os.environ.get("BENCH_SNAP_DIR", str(L.SNAP_DIR))) / "f-requests.csv"
    try:
        (work / "tokens.json").write_text(json.dumps(dx.direct_tokens(L.USERS)))
        os.chmod(work / "tokens.json", 0o600)
        t0 = time.time()

        def injector():
            for off, name, act in plan:
                time.sleep(max(0, t0 + off - time.time()))
                start = time.time()
                try:
                    info, err = act(), None
                except Exception as e:  # noqa: BLE001 - recorded, the run goes on
                    info, err = {}, f"{type(e).__name__}: {e}"
                faults.append({"name": name, "start": start, "end": time.time(), "info": info, "error": err})
                print(f"[f] {name}: {round(time.time() - start, 1)} s {info} {err or ''}", flush=True)

        th = threading.Thread(target=injector, daemon=True)
        th.start()
        rc, cpu, mem = L.k6("workload.js", work, {"GW": dx.GW, "ORIGIN": dx.UI, "MARKER": marker, "RATE": rate, "WARMUP": 60,
                                                  "MEASURE": measure, "K6_CSV_TIME_FORMAT": "unix_milli"},
                            "f-steady", extra=("--out", f"csv={raw}"))
        th.join(120)
        summary = json.loads((work / "summary.json").read_text()) if (work / "summary.json").exists() else None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if summary is None:
        benchlib.not_run("F", "steady load with faults", f"k6 produced no summary (exit {rc}); see l-f-steady-k6.log")
        return
    (OUT / "f-steady-summary.json").write_text(json.dumps(summary, indent=1))
    reqs, durs, fails = [], [], []
    with open(raw) as f:
        for r in csv.DictReader(f):
            if r["metric_name"] == "http_reqs":
                reqs.append((int(r["timestamp"]) / 1000, int(r["status"] or 0), r["name"]))
            elif r["metric_name"] == "http_req_duration":
                durs.append((int(r["timestamp"]) / 1000, float(r["metric_value"])))
            elif r["metric_name"] == "failed_requests":
                # the workload's own counter: HTTP errors and GraphQL errors (HTTP 200 with "errors")
                fails.append((int(r["timestamp"]) / 1000, r["name"]))
    windows = [(f["start"], f["end"] + GRACE) for f in faults]
    inside = lambda t: any(a <= t <= b for a, b in windows)
    outside_5xx = sum(1 for t, s, _ in reqs if s >= 500 and not inside(t))
    drain_s = L.drain(f"r.vendor_name = '{marker}'")
    ok_all = L.metric(summary["metrics"], "ok_commands_all", "count") or 0
    inv, details = invariants.check(f"r.vendor_name = '{marker}'", outside_5xx, int(ok_all))
    g, sat = L.gen_cpu(cpu)
    base = [d for t, d in durs if t0 + 60 <= t < t0 + 90]  # measured, before the first fault
    baseline = benchlib.latency_summary(base)
    dd = json.loads((OUT / f"l-dataset-{L.ROWS}.json").read_text())["digest"]
    common = {"arrival_rate_per_second": rate, "measure_seconds": measure, "requests_total": len(reqs),
              "baseline_latency_ms": baseline, "five_xx_outside_fault_windows": outside_5xx, "generator_cpu_cores": g,
              "generator_saturated": sat, "drain_seconds": drain_s, "reset_seconds": reset_s, "peak_memory_mib": mem,
              "invariant_details": details}
    for i, f in enumerate(faults):
        a, b = f["start"], (faults[i + 1]["start"] if i + 1 < len(faults) else t0 + 60 + measure)
        win = [(t, s, n) for t, s, n in reqs if a <= t < b]
        bad = [(t, n) for t, n in fails if a <= t < b]
        five = [(t, s, n) for t, s, n in win if s >= 500]
        lat = benchlib.latency_summary([d for t, d in durs if a <= t < min(b, f["end"] + GRACE)])
        res = dict(common, fault=f["name"], injected_at_seconds=round(a - t0, 1), fault_seconds=round(f["end"] - a, 1),
                   injector=f["info"], injector_error=f["error"], requests=len(win), failed_requests=len(bad),
                   five_xx=len(five), failed_by_route={},
                   latency_ms_during_fault=lat,
                   recovery_seconds=round(max(0.0, bad[-1][0] - f["end"]), 1) if bad else 0.0,
                   last_failure_after_injection_seconds=round(bad[-1][0] - a, 1) if bad else None)
        for _, n in bad:
            res["failed_by_route"][n] = res["failed_by_route"].get(n, 0) + 1
        res["five_xx_by_route"] = {}
        for _, st, n in five:
            res["five_xx_by_route"][f"{n} {st}"] = res["five_xx_by_route"].get(f"{n} {st}", 0) + 1
        ok = f["error"] is None and not sat
        benchlib.write_record(benchlib.make_record(
            "F", f"{f['name']} during steady load", status="PASS" if ok else "FAIL", results=res, invariants=inv, dataset=dd,
            overrides=L.OVERRIDES, reason="" if ok else (f["error"] or "generator saturated"),
            sampling={"warmup_seconds": 60, "measure_seconds": measure, "repetitions": 1, "model": "constant arrival rate (open model), faults at fixed offsets"},
            notes=["invariants are those of the whole steady run, checked after the drain; failures inside a fault window are expected and reported, 5xx outside every window fail server_errors",
                   "recovery_seconds: last failed request after the fault ended (0 = no failure after the end); failed requests count HTTP errors and GraphQL errors (HTTP 200 with errors)",
                   "one run (time); images built locally from the release archive"]))
    (OUT / "f-steady.json").write_text(json.dumps({"t0_unix": t0, "faults": [dict(f, start=round(f["start"] - t0, 1), end=round(f["end"] - t0, 1)) for f in faults],
                                                   "common": common, "invariants": inv}, indent=2))


if __name__ == "__main__":
    main()
