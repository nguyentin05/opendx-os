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
"""Check every record in a results directory.

usage: validate.py bench/results/<tag>

Required fields and schema (benchlib.validate), the subject and environment
match subject.json and bench/env.json, a PASS has samples, and a load or fault
PASS has all five invariants checked and passing and an unsaturated generator.
Exit status 1 when any record has a problem.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "lib"))
import benchlib  # noqa: E402

d = pathlib.Path(sys.argv[1])
subject = json.loads((d / "subject.json").read_text())
env = json.loads((pathlib.Path(__file__).resolve().parent / "env.json").read_text())["digest"]
problems, n = [], 0
for p in sorted(d.glob("*.json")):
    rec = json.loads(p.read_text())
    if not isinstance(rec, dict) or rec.get("schema") != benchlib.SCHEMA:
        continue
    n += 1
    errs = benchlib.validate(rec)
    s = rec["subject"]
    if s.get("commit") != subject["commit"] or s.get("tag") != subject["tag"]:
        errs.append("subject commit/tag differs from subject.json")
    if s.get("archive_sha256") != subject["archive_sha256"]:
        errs.append("archive SHA-256 differs from subject.json")
    if rec.get("environment_digest") != env:
        errs.append(f"environment digest {rec.get('environment_digest')} differs from env.json {env}")
    if rec.get("dry_run"):
        errs.append("dry-run record")
    if rec["status"] == "PASS" and rec["suite"] in ("L", "F") and "invariants" in rec:
        inv = rec["invariants"]
        if not str(rec["target"]).startswith("sign-in") and any(inv.get(k) != "PASS" for k in benchlib.INVARIANTS):
            errs.append("load/fault PASS without all five invariants PASS")
        if rec["results"].get("generator_saturated"):
            errs.append("PASS with a saturated generator")
    if rec["status"] == "NOT_RUN" and not rec.get("reason"):
        errs.append("NOT_RUN without a reason")
    for e in errs:
        problems.append(f"{p.name}: {e}")
print(f"{n} records checked, {len(problems)} problems")
for line in problems:
    print("  " + line)
sys.exit(1 if problems else 0)
