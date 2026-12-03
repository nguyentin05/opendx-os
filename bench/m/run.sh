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
# M: Go micro benchmarks of the operator planner and capability authorization.
set -euo pipefail
. "$(dirname "$0")/../lib/stack.sh"
count="${BENCH_M_COUNT:-10}"
for pkg in operator:./internal/planner capabilities:./internal/registry; do
    mod="${pkg%%:*}" path="${pkg#*:}"
    raw="$BENCH_OUT/m-raw-${mod}.txt"
    log "M: go test -bench in $mod/$path (-count=$count)"
    (cd "$BENCH_REPO/$mod" && go version && go test -run '^$' -bench . -benchmem -count="$count" "$path") > "$raw" 2>&1
    benchstat "$raw" > "$BENCH_OUT/m-benchstat-${mod}.txt" 2>&1 || log "M: benchstat failed for $mod"
    python3 "$BENCH_DIR/m/parse.py" "$raw" "$count"
done
