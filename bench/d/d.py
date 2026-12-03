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
"""D: deployment timings on Compose.

usage: d.py cli <operator binary> <rep>   validate, plan, first apply and unchanged re-apply of apps/procurement
                                          into a fresh stack; raw seconds to d-cli-rep<rep>.json
       d.py cli-record                     one record per command: median and spread of the repetitions
       d.py install <mode> <timings.json>...  archive install to first Ready (timings written by install.sh)

`cli` must run before the operator container starts, so the first apply is a real first apply.
"""
import json
import os
import pathlib
import statistics
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "lib"))
import benchlib  # noqa: E402

OUT = pathlib.Path(os.environ.get("BENCH_OUT", "."))
NA = {k: "NOT_APPLICABLE" for k in benchlib.INVARIANTS}
NOTE_IMAGES = "images built locally from the release archive (see subject.images_note)"


def rec(target, status, results, sampling, reason="", notes=None):
    benchlib.write_record(benchlib.make_record("D", target, status=status, results=results, sampling=sampling,
                                               invariants=NA, reason=reason, notes=notes))


def timed(cmd, env=None):
    t = time.perf_counter()
    p = subprocess.run(cmd, capture_output=True, text=True, env=env)
    return round(time.perf_counter() - t, 3), p


def cli(binary, rep):
    import dx
    E = dx.ENV

    def app_status(app):
        return dx.psql(f"SELECT status FROM core.apps WHERE app_id = '{app}'")

    manifest = str(dx.ROOT / "apps" / "procurement" / "manifest.yaml")
    out, log = {}, []
    for name, args in (("validate", ["validate", manifest]), ("plan sql", ["plan", manifest]),
                       ("plan hasura", ["plan", "-format", "hasura", manifest])):
        s, p = timed([binary, *args])
        out[name] = {"seconds": s, "rc": p.returncode}
        log.append(f"$ dxos-operator {' '.join(args)}\nrc={p.returncode}\n{p.stdout[-400:]}{p.stderr[-400:]}")
    env = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp"),
           "DATABASE_URL": f"postgres://{E.get('POSTGRES_USER', 'dxos_admin')}:{E['POSTGRES_PASSWORD']}@127.0.0.1:{E['POSTGRES_PORT']}/{E.get('POSTGRES_DB', 'dxos_db')}?sslmode=disable",
           "HASURA_URL": f"http://127.0.0.1:{E['HASURA_PORT']}", "HASURA_ADMIN_SECRET": E["HASURA_ADMIN_SECRET"],
           "KESTRA_URL": f"http://127.0.0.1:{E['KESTRA_PORT']}", "KESTRA_USER": E.get("KESTRA_USER", "admin@dxos.local"),
           "KESTRA_PASSWORD": E["KESTRA_PASSWORD"]}
    for name in ("first apply", "unchanged re-apply"):
        before = app_status("procurement") or "absent"
        s, p = timed([binary, "apply", manifest], env)
        after = app_status("procurement")
        out[name] = {"seconds": s, "rc": p.returncode, "status_before": before, "status_after": after}
        log.append(f"$ dxos-operator apply {manifest}\nrc={p.returncode}\n{p.stdout[-400:]}{p.stderr[-400:]}")
    (OUT / f"d-cli-rep{rep}.json").write_text(json.dumps(out, indent=2))
    text = "\n\n".join(log)
    for k in ("POSTGRES_PASSWORD", "HASURA_ADMIN_SECRET", "KESTRA_PASSWORD"):
        if E.get(k):
            text = text.replace(E[k], "***")
    (OUT / f"d-cli-rep{rep}.txt").write_text(text)


def cli_record():
    reps = [json.loads(p.read_text()) for p in sorted(OUT.glob("d-cli-rep*.json"))]
    for name in ("validate", "plan sql", "plan hasura", "first apply", "unchanged re-apply"):
        rows = [r[name] for r in reps if name in r]
        secs = [r["seconds"] for r in rows]
        ok = bool(rows) and all(r["rc"] == 0 for r in rows) and all(r.get("status_after", "Ready") == "Ready" for r in rows)
        if name == "first apply":
            ok = ok and all(r["status_before"] == "absent" for r in rows)
        res = {"runs": len(secs), "seconds": {"median": statistics.median(secs), "min": min(secs), "max": max(secs), "all": secs} if secs else None}
        if rows and "status_before" in rows[0]:
            res["status_before"] = [r["status_before"] for r in rows]
            res["status_after"] = [r["status_after"] for r in rows]
        rec(f"dxos-operator {name} (apps/procurement)", "PASS" if ok else "FAIL", res,
            {"repetitions": len(secs), "model": "one timed command per repetition; each repetition on a fresh stack (new volumes)"},
            "" if ok else "a repetition failed or did not end Ready",
            notes=["the operator binary built by the archive's install.sh (bin/dxos-operator)",
                   "apply runs from the host against the published PostgreSQL, Hasura and Kestra ports, with the operator container stopped",
                   NOTE_IMAGES])


def install(mode, paths):
    runs = [json.loads(pathlib.Path(p).read_text()) for p in paths]
    ok_runs = [r for r in runs if r.get("ready_seconds") is not None]
    keys = ("extract_seconds", "install_sh_seconds", "build_seconds", "compose_up_seconds", "ready_seconds")
    res = {"runs": len(ok_runs), "attempts": len(runs),
           **{k: {"median": statistics.median([r[k] for r in ok_runs]), "min": min(r[k] for r in ok_runs), "max": max(r[k] for r in ok_runs)}
              for k in keys if ok_runs and all(k in r for r in ok_runs)},
           "per_run": runs}
    ok = bool(ok_runs) and len(ok_runs) == len(runs)
    what = {"cached": "cached images and build cache",
            "nocache": "project images removed and rebuilt with --no-cache --pull; third-party images (Hasura, Keycloak, Kestra, APISIX, SeaweedFS, ClamAV) stayed cached"}[mode]
    rec(f"archive install to first Ready on Compose ({what})", "PASS" if ok else "FAIL", res,
        {"repetitions": len(runs), "model": "wall clock from checksum check to procurement Ready, empty directory each time"},
        "" if ok else "procurement did not reach Ready in every repetition",
        notes=["archive checked with its .sha256 and extracted in an empty directory outside the git clone; install.sh; init .env; compose up",
               "ready_seconds is the total from the start; the other keys are the phases", NOTE_IMAGES])


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "cli":
        cli(sys.argv[2], sys.argv[3])
    elif cmd == "cli-record":
        cli_record()
    elif cmd == "install":
        install(sys.argv[2], sys.argv[3:])
