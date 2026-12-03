#!/usr/bin/env bash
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
#
# usage: bench/run.sh <m|p|d|f|ai|l|all> --subject <tag-or-sha> [--dry-run]
#
# Runs one suite or all of them (cheapest first) and writes opendx-bench-v1
# records. Official runs write to bench/results/<tag>/; --dry-run writes to
# $BENCH_DRYRUN_ROOT/bench-dryrun-<short-sha>/ (default ~/dxos-plans/results)
# and marks every record "dry_run": true. Set BENCH_ARCHIVE to the release
# archive to record its SHA-256; otherwise the archive is built locally with
# scripts/package_release.sh. See bench/README.md.
set -euo pipefail
. "$(dirname "$0")/lib/stack.sh"

suite="${1:-}"; shift || true
subject="" dry=0
while [ $# -gt 0 ]; do
    case "$1" in
        --subject) subject="${2:-}"; shift 2 ;;
        --dry-run) dry=1; shift ;;
        *) echo "unknown argument $1" >&2; exit 2 ;;
    esac
done
case "$suite" in m|p|d|f|ai|l|all) ;; *) sed -n '16,24p' "$0" >&2; exit 2 ;; esac
[ -n "$subject" ] || { echo "--subject is required" >&2; exit 2; }

commit="$(git -C "$BENCH_REPO" rev-parse --verify "${subject}^{commit}")"
short="${commit:0:7}"
if [ "$dry" = 1 ]; then
    BENCH_OUT="${BENCH_DRYRUN_ROOT:-$HOME/dxos-plans/results}/bench-dryrun-$short"
else
    [ -z "$(git -C "$BENCH_REPO" status --porcelain --untracked-files=no)" ] || { echo "refusing to measure a dirty tree" >&2; exit 1; }
    [ "$(git -C "$BENCH_REPO" rev-parse HEAD)" = "$commit" ] || { echo "check out $subject first" >&2; exit 1; }
    BENCH_OUT="$BENCH_DIR/results/$subject"
fi
mkdir -p "$BENCH_OUT"
export BENCH_OUT BENCH_SUBJECT="$subject" BENCH_DRY_RUN="$dry"

if [ ! -f "$BENCH_OUT/subject.json" ]; then
    archive="${BENCH_ARCHIVE:-}" note="release archive"
    if [ -z "$archive" ]; then
        log "packaging the release archive locally"
        (cd "$BENCH_REPO" && clean_env scripts/package_release.sh "$subject") > "$BENCH_OUT/package-release.log" 2>&1
        archive="$(ls -t "$BENCH_REPO"/dist/dxos-open-core-*.tar.gz | head -1)"
        note="built locally with scripts/package_release.sh (tar timestamps make it differ from the published asset)"
    fi
    python3 - "$subject" "$commit" "$archive" "$note" > "$BENCH_OUT/subject.json" <<'PY'
import hashlib, json, sys
tag, commit, archive, note = sys.argv[1:]
h = hashlib.sha256(open(archive, "rb").read()).hexdigest()
print(json.dumps({"tag": tag, "commit": commit, "archive_sha256": h, "archive": archive.rsplit("/", 1)[-1], "archive_note": note}, indent=2))
PY
    python3 "$BENCH_DIR/lib/benchlib.py" env > "$BENCH_OUT/environment.json"
fi

# Timebox per suite, in minutes.
declare -A BOX=([m]=25 [p]=90 [d]=150 [f]=90 [ai]=40 [l]=600)
run_suite() {
    local s="$1" start=$SECONDS rc=0
    log "suite $s: start (timebox ${BOX[$s]} min)"
    timeout --kill-after=60 "$((BOX[$s] * 60))" "$BENCH_DIR/$s/run.sh" > >(tee -a "$BENCH_OUT/$s-run.log") 2>&1 || rc=$?
    local secs=$((SECONDS - start))
    printf '{"suite": "%s", "rc": %d, "wall_clock_seconds": %d}\n' "$s" "$rc" "$secs" >> "$BENCH_OUT/wallclock.jsonl"
    if [ "$rc" -ne 0 ]; then
        local why="runner exited with status $rc"
        [ "$rc" -eq 124 ] && why="timebox of ${BOX[$s]} minutes exceeded"
        python3 "$BENCH_DIR/lib/benchlib.py" not-run "${s^^}" "suite runner" "$why; see $s-run.log" || true
        [ "$s" = m ] || stack_down
    fi
    log "suite $s: done in ${secs}s (rc $rc)"
}

if [ "$suite" = all ]; then
    for s in m p d f ai l; do run_suite "$s"; done
else
    run_suite "$suite"
fi
log "records in $BENCH_OUT"
