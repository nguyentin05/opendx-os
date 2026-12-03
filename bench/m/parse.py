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
"""Parse `go test -bench -benchmem` output into one record per benchmark.

usage: parse.py <raw output> <count>
"""
import collections
import math
import pathlib
import re
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "lib"))
import benchlib  # noqa: E402

raw, count = pathlib.Path(sys.argv[1]), int(sys.argv[2])
text = raw.read_text()
LINE = re.compile(r"^(Benchmark\S+?)(?:-\d+)?\s+(\d+)\s+([\d.]+) ns/op\s+([\d.]+) B/op\s+([\d.]+) allocs/op", re.M)
runs = collections.defaultdict(list)
for name, n, ns, b, allocs in LINE.findall(text):
    runs[name].append((int(n), float(ns), float(b), float(allocs)))
pkg = (re.search(r"^pkg: (\S+)", text, re.M) or [None, "?"])[1]
go = (re.search(r"^go version (\S+)", text, re.M) or [None, "?"])[1]
env = benchlib.environment()["digest"]
subj = benchlib.subject()
if not runs:
    benchlib.write_record(benchlib.make_record("M", f"{pkg} (no benchmark output)", status="FAIL",
                                               reason=f"no benchmark lines in {raw.name}", env_digest=env, subj=subj))
for name, rows in runs.items():
    ns = [r[1] for r in rows]
    allocs = max(r[3] for r in rows)
    results = {
        "runs": len(rows),
        "ns_per_op": {"median": statistics.median(ns), "min": min(ns), "max": max(ns)},
        "bytes_per_op": statistics.median(r[2] for r in rows),
        "allocs_per_op": statistics.median(r[3] for r in rows),
        "alloc_ceiling": math.ceil(allocs),
        "go": go,
        "raw": raw.name,
        "benchstat": raw.name.replace("m-raw-", "m-benchstat-"),
    }
    ok = len(rows) == count and all(r[3] <= results["alloc_ceiling"] for r in rows)
    benchlib.write_record(benchlib.make_record(
        "M", f"{pkg.rsplit('/', 2)[-2]}/{pkg.rsplit('/', 1)[-1]} {name}", results=results,
        status="PASS" if ok else "FAIL",
        reason="" if ok else f"expected {count} runs, got {len(rows)}",
        sampling={"model": "go test -bench", "repetitions": count, "warmup": "go benchmark framework"},
        invariants={"allocations_within_ceiling": "PASS" if ok else "FAIL"},
        env_digest=env, subj=subj))
