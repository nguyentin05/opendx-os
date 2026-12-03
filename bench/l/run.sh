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
# L: load and sizing through the gateway (k6, open model), then sign-in apart.
# For each core count (BENCH_L_CORES, default "4 2": the stack pinned to cores
# 0-3 or 0-1, k6 on BENCH_K6_CPUS, default 6,7) and each dataset size
# (BENCH_L_SIZES, default "10000 100000"):
#   1. a step ramp (60 s per rate) finds the highest rate whose p95 < 500 ms and errors < 1%
#   2. three repetitions (60 s warm-up, 120 s measured) at that rate; if their
#      median fails, one step lower, and so on
#   3. a capacity record with the median and spread
# The dataset is restored from its snapshot before every run; invariants after every run.
set -euo pipefail
. "$(dirname "$0")/../lib/stack.sh"
export BENCH_K6_CPUS="${BENCH_K6_CPUS:-6,7}"
trap 'stack_down' EXIT
raise_limits
stack_up
L="$BENCH_DIR/l/l.py"
declare -A STAGES=([4]="4:60,8:60,12:60,16:60,24:60,32:60,40:60,48:60,64:60" [2]="2:60,4:60,6:60,8:60,12:60,16:60,24:60,32:60")
declare -A CPUSET=([4]="0-3" [2]="0-1")
for cores in ${BENCH_L_CORES:-4 2}; do
    pin_stack "${CPUSET[$cores]}"
    dc up -d >&2
    wait_app procurement 600
    sleep 30   # services settle after the recreate
    export BENCH_L_OVERRIDES="$LIMITS_NOTE;stack containers pinned to cores ${CPUSET[$cores]} (Compose cpuset override), k6 on cores $BENCH_K6_CPUS"
    for rows in ${BENCH_L_SIZES:-10000 100000}; do
        export BENCH_L_ROWS="$rows" BENCH_L_CONFIG="$cores cores, $rows requests"
        tag="c${cores}-n${rows}"
        [ -f "$BENCH_OUT/l-dataset-$rows.json" ] || python3 "$L" prepare "$rows"
        steps="${STAGES[$cores]}"
        out="$(python3 "$L" ramp "$tag-ramp" "$steps" | tee -a "$BENCH_OUT/l-runs.log" | sed -n 's/^JSON //p')"
        best="$(echo "$out" | python3 -c 'import json,sys; print(json.load(sys.stdin)["best"] or "")')"
        rates=(); for x in ${steps//,/ }; do r="${x%%:*}"; [ -n "$best" ] && [ "$r" -le "$best" ] && rates=("$r" "${rates[@]}"); done
        [ ${#rates[@]} -gt 0 ] || rates=("${steps%%:*}")
        for rate in "${rates[@]}"; do
            labels=()
            for rep in 1 2 3; do
                python3 "$L" run "$tag-r$rate-rep$rep" "$rate" 60 120 record | tee -a "$BENCH_OUT/l-runs.log"
                labels+=("$tag-r$rate-rep$rep")
            done
            python3 "$L" summarize "$cores" "$rate" "$tag-ramp" "${labels[@]}"
            grep -q '"status": "PASS"' "$BENCH_OUT/l-capacity-$cores-cores-$rows-requests.json" && break
            log "L: $tag median at $rate/s failed; one step lower"
        done
    done
    if [ "$cores" = 4 ]; then
        python3 "$L" signin
    fi
done
