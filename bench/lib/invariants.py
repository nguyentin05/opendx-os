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
"""Invariants checked after every load or fault run (benchmark method, Invariants).

The SQL extends missing.sql from the 2026-11-30 regression. `marker` is a SQL
condition on `r` (domain.procurement_requests) that selects the records the
run created, for example "r.vendor_name = 'L-1'".
"""
import pathlib

import dx

COMMANDS = "('submit','approve','approve_budget','reject','cancel')"


def counts() -> dict:
    """Platform row counts (counts.sql)."""
    out = {}
    for line in dx.psql((pathlib.Path(__file__).with_name("counts.sql")).read_text()).splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out


SQL = pathlib.Path(__file__).resolve().parents[1] / "invariants.sql"


def check(marker: str, server_errors: int, ok_commands: int | None = None) -> tuple[dict, dict]:
    """Return ({invariant: PASS|FAIL}, details) from bench/invariants.sql. server_errors counts 5xx outside any fault window."""
    sql = "\n".join(l for l in SQL.read_text().splitlines() if not l.startswith("--")).replace(":marker", marker)
    d = {k: int(v) for k, v in (l.split("|") for l in dx.psql(sql).splitlines())}
    details = dict(d, ok_commands=ok_commands, server_errors=server_errors)
    audit_ok = d["records_audit_mismatch"] == 0 and (ok_commands is None or ok_commands == d["command_audits"])
    inv = {
        "server_errors": "PASS" if server_errors == 0 else "FAIL",
        "audit": "PASS" if audit_ok else "FAIL",
        "outbox": "PASS" if d["undelivered"] == 0 else "FAIL",
        "effects_once": "PASS" if d["missing_work_items"] == 0 and d["duplicate_work_items"] == 0 and d["duplicate_workflow_steps"] == 0 else "FAIL",
        "orphans": "PASS" if d["orphan_work_items"] == 0 else "FAIL",
    }
    return inv, details
