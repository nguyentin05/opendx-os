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
"""Benchmark records (opendx-bench-v1), subject, environment and dataset digests.

Every suite writes its measurements through write_record(), which refuses a
PASS without samples. Settings come from the environment that bench/run.sh
exports: BENCH_OUT (record directory), BENCH_SUBJECT (tag or SHA),
BENCH_DRY_RUN (1 for a dry run) and BENCH_PROJECT (Compose project).
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import platform
import re
import subprocess
import time

SCHEMA = "opendx-bench-v1"
STATUSES = ("PASS", "FAIL", "NOT_RUN")
INVARIANTS = ("server_errors", "audit", "outbox", "effects_once", "orphans")
REQUIRED = ("schema", "suite", "target", "subject", "environment_digest", "dataset_digest",
            "config_overrides", "sampling", "results", "invariants", "status")
REPO = pathlib.Path(__file__).resolve().parents[2]


def _run(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def environment() -> dict:
    """The host fields the method requires, and their digest."""
    cpu = ""
    try:
        cpu = next((l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), "")
        mem_kb = next(int(l.split()[1]) for l in open("/proc/meminfo") if l.startswith("MemTotal"))
    except (OSError, StopIteration):
        mem_kb = 0
    try:
        governor = pathlib.Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor").read_text().strip()
    except OSError:
        governor = "unknown"
    # The disk that holds Docker's data root (the stack's volumes), not the root file system.
    root = _run("docker", "info", "--format", "{{.DockerRootDir}}") or "/"
    disk = _run("sh", "-c", f"d=$(df --output=source {root} | tail -1); p=$(lsblk -ndo PKNAME \"$d\" 2>/dev/null); "
                            "lsblk -ndo ROTA,MODEL \"${p:+/dev/$p}${p:-$d}\" 2>/dev/null")
    fields = {
        "cpu_model": cpu,
        "logical_cpus": os.cpu_count(),
        "memory_gib": round(mem_kb / 1048576, 1),
        "disk": ("hdd " if disk.startswith("1") else "ssd " if disk.startswith("0") else "") + disk[1:].strip() + f" (Docker data root {root})",
        "kernel": platform.release(),
        "docker": _run("docker", "version", "--format", "{{.Server.Version}}"),
        "compose": _run("docker", "compose", "version", "--short"),
        "cpu_governor": governor,
        "instance_type": os.environ.get("BENCH_INSTANCE_TYPE", "none (physical host)"),
        "host": "shared workstation (desktop session), not a dedicated host",
    }
    # Canonical JSON: sorted keys, no whitespace.
    digest = "env:" + sha256_text(json.dumps(fields, sort_keys=True, separators=(",", ":")))[:12]
    return {"fields": fields, "digest": digest}


def dataset_digest(counts: dict, seed) -> str:
    """SHA-256 of the sorted per-table row counts and the seed."""
    lines = sorted(f"{k}={v}" for k, v in counts.items()) + [f"seed={seed}"]
    return "sha256:" + sha256_text("\n".join(lines))


def images(project: str | None = None) -> dict:
    """Image IDs of the subject's locally built images for the Compose project."""
    project = project or os.environ.get("BENCH_PROJECT", "dxos-bench")
    out = {}
    for line in _run("docker", "image", "ls", "--format", "{{.Repository}}:{{.Tag}} {{.ID}}").splitlines():
        name, _, ident = line.partition(" ")
        if name.startswith(project + "-"):
            full = _run("docker", "image", "inspect", "--format", "{{.Id}}", name)
            out[name.split(":")[0].removeprefix(project + "-")] = full or ident
    return out


def subject(out_dir: pathlib.Path | None = None) -> dict:
    """Tag, 40-character commit, archive SHA-256 (from subject.json, written by run.sh) and image IDs."""
    out_dir = pathlib.Path(out_dir or os.environ.get("BENCH_OUT", "."))
    base = {"tag": os.environ.get("BENCH_SUBJECT", ""), "commit": "", "archive_sha256": ""}
    path = out_dir / "subject.json"
    if path.exists():
        base.update(json.loads(path.read_text()))
    if not base["commit"]:
        base["commit"] = _run("git", "-C", str(REPO), "rev-parse", "HEAD")
    base["images"] = images()
    return base


def latency_summary(samples_ms: list[float]) -> dict:
    """p50, p95, p99 and max by nearest rank; an empty list gives zero samples."""
    s = sorted(samples_ms)
    if not s:
        return {"samples": 0}

    def rank(p):
        return round(s[max(0, min(len(s) - 1, int(-(-p * len(s) // 100)) - 1))], 2)

    return {"samples": len(s), "p50": rank(50), "p95": rank(95), "p99": rank(99), "max": round(s[-1], 2)}


def _sample_count(results) -> int:
    """The number of samples behind a result: the largest 'samples'/'iterations'/'requests'/'n' found."""
    best = 0
    if isinstance(results, dict):
        for k, v in results.items():
            if k in ("samples", "iterations", "requests", "n", "runs") and isinstance(v, (int, float)):
                best = max(best, int(v))
            else:
                best = max(best, _sample_count(v))
    elif isinstance(results, list):
        for v in results:
            best = max(best, _sample_count(v))
    return best


def make_record(suite: str, target: str, *, results: dict | None = None, status: str = "FAIL",
                sampling: dict | None = None, invariants: dict | None = None, dataset: str = "none",
                overrides: list | None = None, reason: str = "", notes: list | None = None,
                env_digest: str | None = None, subj: dict | None = None) -> dict:
    """Build one record and enforce the method: no samples or a broken invariant is never PASS."""
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}")
    rec = {
        "schema": SCHEMA,
        "suite": suite,
        "target": target,
        "subject": subj if subj is not None else subject(),
        "environment_digest": env_digest or environment()["digest"],
        "dataset_digest": dataset,
        "config_overrides": list(overrides or []),
        "sampling": sampling or {},
        "results": results or {},
        "invariants": invariants or {k: "NOT_RUN" for k in INVARIANTS},
        "status": status,
        "dry_run": os.environ.get("BENCH_DRY_RUN") == "1",
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    if reason:
        rec["reason"] = reason
    if notes:
        rec["notes"] = list(notes)
    return enforce(rec)


def enforce(rec: dict) -> dict:
    """Downgrade a PASS that the method does not allow, and say why."""
    if rec["status"] != "PASS":
        return rec
    why = []
    if _sample_count(rec.get("results")) <= 0:
        why.append("no samples")
    bad = [k for k, v in (rec.get("invariants") or {}).items() if v == "FAIL"]
    if bad:
        why.append("invariant failed: " + ", ".join(bad))
    if why:
        rec["status"] = "FAIL"
        rec["reason"] = "; ".join(filter(None, [rec.get("reason", ""), *why]))
    return rec


def validate(rec: dict) -> list[str]:
    """Problems with a record; an empty list means it is complete."""
    errs = [f"missing {k}" for k in REQUIRED if k not in rec]
    if rec.get("schema") != SCHEMA:
        errs.append("wrong schema")
    if rec.get("status") not in STATUSES:
        errs.append("bad status")
    for k in ("tag", "commit", "archive_sha256", "images"):
        if k not in (rec.get("subject") or {}):
            errs.append(f"missing subject.{k}")
    if rec.get("status") == "PASS" and _sample_count(rec.get("results")) <= 0:
        errs.append("PASS without samples")
    if rec.get("status") == "NOT_RUN" and not rec.get("reason"):
        errs.append("NOT_RUN without reason")
    return errs


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()[:80]


def write_record(rec: dict, out_dir: pathlib.Path | str | None = None) -> pathlib.Path:
    out = pathlib.Path(out_dir or os.environ.get("BENCH_OUT", "."))
    out.mkdir(parents=True, exist_ok=True)
    rec = enforce(rec)
    errs = validate(rec)
    if errs:
        raise ValueError("invalid record: " + ", ".join(errs))
    path = out / f"{rec['suite'].lower()}-{_slug(rec['target'])}.json"
    path.write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n")
    print(f"[bench] {rec['status']:7} {rec['suite']} {rec['target']} -> {path}")
    return path


def not_run(suite: str, target: str, reason: str, **kw) -> pathlib.Path:
    return write_record(make_record(suite, target, status="NOT_RUN", reason=reason, **kw))


if __name__ == "__main__":
    # bench/lib/benchlib.py not-run <suite> <target> <reason>  |  env  |  subject
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else "env"
    if cmd == "not-run":
        not_run(sys.argv[2], sys.argv[3], sys.argv[4])
    elif cmd == "env":
        print(json.dumps(environment(), indent=2))
    elif cmd == "subject":
        print(json.dumps(subject(), indent=2))
