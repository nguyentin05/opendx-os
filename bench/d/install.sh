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
# usage: d/install.sh <timings.json> [cached|nocache]
# Archive install to first Ready on Compose: check and extract the release
# archive in an empty directory outside the git clone, run install.sh, start
# the installed tree's stack and wait until procurement is Ready. The archive
# is BENCH_ARCHIVE, or the one bench/run.sh recorded in subject.json.
set -euo pipefail
. "$(dirname "$0")/../lib/stack.sh"
out="$1" mode="${2:-cached}"
archive="${BENCH_ARCHIVE:?set BENCH_ARCHIVE to the release archive}"
if [ "$mode" = nocache ]; then
    # Only this benchmark's project images; third-party images and other projects stay.
    docker image ls --format '{{.Repository}}:{{.Tag}}' | grep "^$BENCH_PROJECT-" | xargs -r docker image rm >&2 || true
fi
work="$(mktemp -d "${TMPDIR:-/tmp}/dxos-bench-install.XXXXXX")"
case "$work" in "$BENCH_REPO"/*) echo "work directory inside the git clone" >&2; exit 1 ;; esac
trap 'BENCH_STACK_DIR="$work/installed" stack_down; rm -rf "$work"' EXIT
t0=$(date +%s.%N)
(cd "$(dirname "$archive")" && { [ ! -f "$archive.sha256" ] || sha256sum -c "$(basename "$archive").sha256" >&2; })
mkdir "$work/src" && tar -C "$work/src" -xzf "$archive"
t1=$(date +%s.%N)
src="$(ls -d "$work"/src/*/)"
clean_env "$src/scripts/install.sh" "$work/installed" >&2
t2=$(date +%s.%N)
export BENCH_STACK_DIR="$work/installed"
stack_lock
stack_env
if [ "$mode" = nocache ]; then dc build --no-cache --pull >&2; else dc build >&2; fi
tb=$(date +%s.%N)
dc up -d >&2
t3=$(date +%s.%N)
ready=null
wait_app procurement 900 && ready="$(echo "$(date +%s.%N) - $t0" | bc)"
python3 - "$out" "$t0" "$t1" "$t2" "$tb" "$t3" "$ready" <<'PY'
import json, sys
out, t0, t1, t2, tb, t3, ready = sys.argv[1], *map(float, sys.argv[2:7]), sys.argv[7]
json.dump({"extract_seconds": round(t1 - t0, 1), "install_sh_seconds": round(t2 - t1, 1), "build_seconds": round(tb - t2, 1),
           "compose_up_seconds": round(t3 - tb, 1),
           "ready_seconds": None if ready == "null" else round(float(ready), 1)}, open(out, "w"), indent=2)
PY
cat "$out" >&2
