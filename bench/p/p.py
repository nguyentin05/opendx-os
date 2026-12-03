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
"""P: the same list query as organization, department and own scope on a seeded table.

usage: p.py <rows> <timed requests per scope> <repetitions>

The dataset comes from bench/dataset.py (seed 20261203). Each scope gets a
warm-up, then the timed requests through the gateway, repeated; the record
holds the median of the repetitions' p50/p95 and their spread. Then
EXPLAIN (ANALYZE, BUFFERS) of the SQL that Hasura generates for it.
"""
import json
import os
import pathlib
import re
import sys
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import statistics  # noqa: E402
import benchlib  # noqa: E402
import dataset  # noqa: E402
import dx  # noqa: E402

ROWS, N, REPS = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
SEED = 20261203
WARMUP = 20
OUT = pathlib.Path(os.environ["BENCH_OUT"])
LIST = ("query { domain_procurement_requests(order_by: {created_at: desc}, limit: 20) "
        "{ id vendor_name item_description quoted_amount status version updated_at } }")
SCOPES = [  # scope, user, role
    ("organization", "giang.vo", dx.FIN),
    ("department", "cuong.le", dx.MGR),
    ("own", "an.nguyen", dx.REQ),
]

t0 = time.time()
load_s = dataset.generate(ROWS, SEED)
counts = dataset.counts()
by_state = dict(l.split("|") for l in dx.psql("SELECT status, count(*) FROM domain.procurement_requests GROUP BY 1 ORDER BY 1").splitlines())
digest = benchlib.dataset_digest(counts, SEED)
env = benchlib.environment()["digest"]
subj = benchlib.subject()
hasura = f"http://localhost:{dx.ENV['HASURA_PORT']}"


def uid(user):
    return dx.psql(f"SELECT id FROM core.users WHERE split_part(email, '@', 1) = '{user}'")


def visible(scope, user):
    cond = {"own": f"created_by = '{uid(user)}'",
            "department": f"status <> 'DRAFT' AND org_unit_id = (SELECT org_unit_id FROM cap_hr.staff WHERE user_id = '{uid(user)}')",
            "organization": "status <> 'DRAFT'"}[scope]
    return int(dx.psql(f"SELECT count(*) FROM domain.procurement_requests WHERE {cond}"))


def explain(scope, user, role):
    body = json.dumps({"query": {"query": LIST}, "user": {"x-hasura-role": role, "x-hasura-user-id": uid(user)}}).encode()
    req = urllib.request.Request(f"{hasura}/v1/graphql/explain", body, {
        "Content-Type": "application/json", "X-Hasura-Admin-Secret": dx.ENV["HASURA_ADMIN_SECRET"]})
    with urllib.request.urlopen(req, timeout=30) as r:
        plan = json.loads(r.read())
    sql = plan[0]["sql"]
    analyzed = dx.psql(f"EXPLAIN (ANALYZE, BUFFERS) {sql}")
    path = OUT / f"p-explain-{scope}-{ROWS}.txt"
    path.write_text(f"-- Hasura SQL for role {role} ({scope} scope), user {user}\n{sql}\n\n-- EXPLAIN (ANALYZE, BUFFERS)\n{analyzed}\n")
    seq = re.findall(r"Seq Scan on (\S+)", analyzed)
    removed = [int(x) for x in re.findall(r"Rows Removed by Filter: (\d+)", analyzed)]
    idx = re.findall(r"Index(?: Only)? Scan(?: Backward)? using (\S+)", analyzed)
    exec_ms = float((re.search(r"Execution Time: ([\d.]+)", analyzed) or [0, 0])[1])
    # rows the scans of procurement_requests produced, before the sort and the 20-row limit
    scanned = sum(int(m) for m in re.findall(r"Scan[^\n]* on procurement_requests[^\n]*actual time=[\d.]+\.\.[\d.]+ rows=(\d+)", analyzed))
    return {"file": path.name, "seq_scans": seq, "indexes": idx, "rows_removed_by_filter": sum(removed),
            "rows_scanned": scanned, "execution_ms": exec_ms}


for scope, user, role in SCOPES:
    dx.STATS.update({"429": 0, "502": 0, "5xx": 0, "calls": 0})
    lat, errors, reps = [], [], []
    for rep in range(REPS):
        one = []
        for i in range(WARMUP + N):
            t = time.perf_counter()
            s, b = dx.http(f"{dx.GW}/v1/graphql", {"query": LIST}, dx.tok(user), headers={"X-Hasura-Role": role})
            ms = (time.perf_counter() - t) * 1000
            ok = s == 200 and isinstance(b, dict) and "errors" not in b and len(b["data"]["domain_procurement_requests"]) > 0
            if i >= WARMUP:
                (one.append(ms) if ok else errors.append(f"{s} {str(b)[:120]}"))
        lat += one
        reps.append(benchlib.latency_summary(one))
    stats = dict(dx.STATS)
    rows_visible = visible(scope, user)
    plan = explain(scope, user, role)
    table_scan = any("procurement_requests" in x for x in plan["seq_scans"])
    finding = table_scan or plan["rows_scanned"] > 10 * 20
    summary = {k: statistics.median(r[k] for r in reps) for k in ("p50", "p95", "p99", "max")}
    summary["samples"] = len(lat)
    summary["spread"] = {k: [min(r[k] for r in reps), max(r[k] for r in reps)] for k in ("p50", "p95")}
    summary["repetitions"] = reps
    inv = {"server_errors": "PASS" if stats["5xx"] == 0 else "FAIL", "audit": "NOT_APPLICABLE (read-only)",
           "outbox": "NOT_APPLICABLE (read-only)", "effects_once": "NOT_APPLICABLE (read-only)", "orphans": "NOT_APPLICABLE (read-only)"}
    notes = [f"dataset: {ROWS} rows inserted by the database owner with direct SQL (session_replication_role=replica, seed {SEED}) in {load_s}s; "
             f"states {by_state}",
             f"{REPS} repetitions of {N} timed requests; latency_ms holds the median of the repetitions and the spread [min, max]",
             f"client: Python urllib, sequential, through the gateway {dx.GW}; warm-up {WARMUP} requests discarded"]
    if finding:
        notes.append(f"FINDING candidate: to return a 20-row page the plan reads {plan['rows_scanned']} rows "
                     f"({'sequential scan of the whole table' if table_scan else 'every row the scope can see'}) and sorts them; "
                     "cost grows with the table or the visible set, not with the rows returned")
    status = "PASS" if len(lat) >= N * REPS and not errors else "FAIL"
    benchlib.write_record(benchlib.make_record(
        "P", f"list query, {scope} scope, {ROWS} rows", status=status, dataset=digest,
        overrides=[x for x in [os.environ.get("BENCH_P_OVERRIDES")] if x], env_digest=env, subj=subj,
        sampling={"warmup_requests": WARMUP, "measured_requests": N, "repetitions": REPS, "model": "sequential timed loop (one request at a time)"},
        results={"latency_ms": summary, "role": role, "user": user, "rows_visible": rows_visible, "rows_total": counts["domain.procurement_requests"],
                 "page_size": 20, "errors": len(errors), "error_samples": errors[:5], "http": stats, "explain": plan,
                 "table_size_finding": finding},
        invariants=inv, notes=notes, reason="" if status == "PASS" else f"{len(errors)} failed requests"))
