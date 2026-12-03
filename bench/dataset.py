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
"""Seeded procurement dataset, its digest, and the snapshot used to reset between runs.

usage: dataset.py --seed 20261203 --requests N [--snapshot FILE] [--out FILE]
       dataset.py --restore FILE

Generation replaces the procurement requests and their work items with N
requests spread over the demo requesters (departments KD and KT), in every
state, with a version that matches the state and the review work item that the
state expects (SUBMITTED: open; BUDGET_REVIEW, APPROVED, REJECTED: done; DRAFT
and CANCELLED, cancelled from DRAFT: none). Rows are written by the database
owner with session_replication_role = replica, so owner and department are
set explicitly and no audit or outbox rows are written for them.

The digest is SHA-256 of the sorted per-table row counts and the seed. The
snapshot is pg_dump -Fc of the tables a run changes; restore() truncates them
and loads it again, and returns the seconds it took.

Needs BENCH_STACK_DIR / BENCH_PROJECT (see lib/stack.sh) for the stack.
"""
import argparse
import json
import pathlib
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "lib"))
import benchlib  # noqa: E402
import dx  # noqa: E402

REQUESTERS = ("an.nguyen", "binh.tran", "cuong.le")
# state, version, work item column ('' = no work item)
STATES = (("DRAFT", 1, ""), ("SUBMITTED", 2, "TODO"), ("BUDGET_REVIEW", 3, "DONE"),
          ("APPROVED", 4, "DONE"), ("REJECTED", 3, "DONE"), ("CANCELLED", 2, ""))
RESET_TABLES = ("domain", "cap_work", "cap_process")  # whole schemas
RESET_CORE = ("files", "audit_logs", "outbox_events")
SOURCE_TYPE = "domain.procurement_requests"


def generate(n: int, seed: int, prefix: str = "data") -> float:
    t0 = time.time()
    states = ", ".join(f"('{s}', {v}, '{w}')" for s, v, w in STATES)
    names = ", ".join(f"'{u}'" for u in REQUESTERS)
    dx.psql(f"""
SET session_replication_role = replica;
DELETE FROM cap_work.work_items WHERE app_id = 'procurement';
TRUNCATE domain.procurement_requests CASCADE;
SELECT setseed({seed} / 1e8);
CREATE TEMP TABLE st(k serial, status text, version int, col text);
INSERT INTO st(status, version, col) VALUES {states};
CREATE TEMP TABLE req AS
SELECT gen_random_uuid() AS id, q.uid, q.ou, s.status, s.version, s.col, g,
       now() - random() * interval '365 days' AS ts, round((1000 + random() * 1e7)::numeric, 2) AS amount
FROM generate_series(0, {n - 1}) g
JOIN (SELECT row_number() OVER (ORDER BY u.email) - 1 AS k, u.id AS uid, s.org_unit_id AS ou
      FROM core.users u JOIN cap_hr.staff s ON s.user_id = u.id
      WHERE split_part(u.email, '@', 1) IN ({names})) q ON q.k = g % {len(REQUESTERS)}
JOIN st s ON s.k = 1 + (g / {len(REQUESTERS)}) % {len(STATES)};
INSERT INTO domain.procurement_requests
    (id, created_by, org_unit_id, status, version, vendor_name, item_description, quoted_amount, created_at, updated_at)
SELECT id, uid, ou, status, version, '{prefix} vendor ' || (g % 97), '{prefix} item ' || g, amount, ts, ts FROM req;
INSERT INTO cap_work.work_items (app_id, title, description, priority, board_column, source_type, source_id, source_version, created_by, created_at, updated_at)
SELECT 'procurement', 'Review procurement request', '', 'MEDIUM', col, '{SOURCE_TYPE}', id, 2, uid, ts, ts FROM req WHERE col <> '';
ANALYZE domain.procurement_requests;
ANALYZE cap_work.work_items;
""")
    return round(time.time() - t0, 1)


def counts() -> dict:
    rows = dx.psql(
        "SELECT 'domain.procurement_requests', count(*) FROM domain.procurement_requests UNION ALL "
        "SELECT 'domain.procurement_requests.' || status, count(*) FROM domain.procurement_requests GROUP BY status UNION ALL "
        "SELECT 'cap_work.work_items', count(*) FROM cap_work.work_items UNION ALL "
        "SELECT 'cap_work.work_items.open', count(*) FROM cap_work.work_items WHERE board_column <> 'DONE' UNION ALL "
        "SELECT 'core.users', count(*) FROM core.users UNION ALL SELECT 'cap_hr.org_units', count(*) FROM cap_hr.org_units UNION ALL "
        "SELECT 'cap_hr.staff', count(*) FROM cap_hr.staff UNION ALL SELECT 'core.files', count(*) FROM core.files")
    return {k: int(v) for k, v in (l.split("|") for l in rows.splitlines())}


def _exec(args, **kw):
    return subprocess.run(["docker", "exec", "-i", dx.container("postgres"), "sh", "-c", args[0], "sh", *args[1:]], **kw)


def _tables() -> list[str]:
    schemas = ", ".join(f"'{s}'" for s in RESET_TABLES)
    core = ", ".join(f"'{t}'" for t in RESET_CORE)
    return dx.psql(f"SELECT format('%I.%I', schemaname, tablename) FROM pg_tables WHERE schemaname IN ({schemas}) "
                   f"OR (schemaname = 'core' AND tablename IN ({core})) ORDER BY 1").splitlines()


def snapshot(path: pathlib.Path) -> float:
    t0 = time.time()
    args = ["-Fc", "--data-only"]
    for t in _tables():
        args += ["-t", t]
    r = _exec(['pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" "$@"', *args], capture_output=True, check=True)
    path.write_bytes(r.stdout)
    return round(time.time() - t0, 1)


def restore(path: pathlib.Path) -> float:
    """Truncate the run tables and load the snapshot; a deadlock with a late workflow callback is retried."""
    t0 = time.time()
    names = ", ".join(_tables())
    for attempt in range(6):
        try:
            dx.psql(f"TRUNCATE {names};")
            r = _exec(['pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --data-only --disable-triggers --single-transaction'],
                      input=path.read_bytes(), capture_output=True)
            if r.returncode == 0:
                break
            err = r.stderr.decode(errors="replace")
        except RuntimeError as e:
            err = str(e)
        print(f"[dataset] restore attempt {attempt + 1} failed: {err.strip()[:200]}", file=sys.stderr)
        time.sleep(10)
    else:
        raise SystemExit("restore failed")
    dx.psql("ANALYZE;")
    return round(time.time() - t0, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--requests", type=int)
    ap.add_argument("--snapshot", type=pathlib.Path)
    ap.add_argument("--out", type=pathlib.Path)
    ap.add_argument("--restore", type=pathlib.Path)
    a = ap.parse_args()
    if a.restore:
        print(json.dumps({"restore_seconds": restore(a.restore)}))
        return
    gen_s = generate(a.requests, a.seed)
    c = counts()
    info = {"requests": a.requests, "seed": a.seed, "counts": c, "digest": benchlib.dataset_digest(c, a.seed),
            "generate_seconds": gen_s}
    if a.snapshot:
        info["snapshot"] = a.snapshot.name
        info["snapshot_seconds"] = snapshot(a.snapshot)
        info["snapshot_bytes"] = a.snapshot.stat().st_size
    text = json.dumps(info, indent=2)
    if a.out:
        a.out.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
