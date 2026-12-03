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
# F: correctness under faults during a steady L run at about half the measured
# 4-core capacity on the 10,000-request dataset (BENCH_F_RATE overrides it):
# Kestra restart, cap-process SIGKILL mid-command, latency and connection resets
# between cap-process and Kestra and between the services and PostgreSQL
# (f/steady.py). The controller pod delete needs Kubernetes: NOT_RUN.
# BENCH_KEEP_STACK=1 leaves the stack up afterwards for inspection.
set -euo pipefail
. "$(dirname "$0")/../lib/stack.sh"
export BENCH_K6_CPUS="${BENCH_K6_CPUS:-6,7}" BENCH_L_ROWS=10000 BENCH_L_CONFIG="4 cores, 10000 requests, faults"
trap '[ "${BENCH_KEEP_STACK:-0}" = 1 ] || stack_down' EXIT
docker image inspect "${BENCH_NETTOOLS:-dxos-bench-nettools:local}" >/dev/null 2>&1 || \
    printf 'FROM alpine:3.24\nRUN apk add --no-cache iproute2-tc iptables iproute2-ss\n' | docker build -q -t dxos-bench-nettools:local - >&2
raise_limits
stack_up
pin_stack 0-3
dc up -d >&2
wait_app procurement 600
sleep 30
export BENCH_L_OVERRIDES="$LIMITS_NOTE;stack containers pinned to cores 0-3 (Compose cpuset override), k6 on cores $BENCH_K6_CPUS"
cap="$BENCH_OUT/l-capacity-4-cores-10000-requests.json"
rate="${BENCH_F_RATE:-$(python3 -c 'import json,sys; r=json.load(open(sys.argv[1]))["results"]; print(max(1, (r["capacity_iterations_per_second"] or r["arrival_rate_per_second"]) // 2))' "$cap")}"
python3 "$BENCH_DIR/l/l.py" prepare 10000
python3 "$BENCH_DIR/f/steady.py" "$rate" "${BENCH_F_MEASURE:-540}"
python3 "$BENCH_DIR/lib/benchlib.py" not-run F "controller pod deleted mid-reconcile" \
    "needs Kubernetes: the EKS cluster is not upgraded to v1.0.0-rc.1 and must not be touched (live demo); no kind cluster was created"
