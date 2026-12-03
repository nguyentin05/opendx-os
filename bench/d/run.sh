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
# D: deployment on Compose, 3 repetitions each (BENCH_D_REPS):
#   1. validate/plan, then first apply and unchanged re-apply of apps/procurement
#      from the host into a fresh stack while the operator container is not running
#   2. archive install to first Ready in an empty directory outside the git clone
#      (d/install.sh), with cached images, then with the project images rebuilt
#      without cache (BENCH_D_NOCACHE_REPS, default 3)
# The Kubernetes rows are NOT_RUN: the EKS cluster must not be touched.
set -euo pipefail
. "$(dirname "$0")/../lib/stack.sh"
trap 'stack_down' EXIT
reps="${BENCH_D_REPS:-3}"
bin="$BENCH_STACK_DIR/bin/dxos-operator"
[ -x "$bin" ] || { echo "no $bin: run the archive's install.sh into BENCH_STACK_DIR" >&2; exit 1; }
. <(grep -E '^(HASURA_PORT|KESTRA_PORT)=' "$BENCH_STACK_DIR/.env" 2>/dev/null || true)
for rep in $(seq 1 "$reps"); do
    stack_lock
    stack_env
    . <(grep -E '^(HASURA_PORT|KESTRA_PORT)=' "$BENCH_STACK_DIR/.env")
    dc up -d --build --scale operator=0 >&2
    log "D: rep $rep: waiting for Hasura and Kestra"
    for i in $(seq 1 150); do
        curl -fs "http://127.0.0.1:${HASURA_PORT}/healthz" >/dev/null 2>&1 \
            && [ "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${KESTRA_PORT}/api/v1/flows/search")" != 000 ] && break
        sleep 2
    done
    python3 "$BENCH_DIR/d/d.py" cli "$bin" "$rep"
    stack_down
done
python3 "$BENCH_DIR/d/d.py" cli-record
for mode in cached nocache; do
    n="$reps"; [ "$mode" = nocache ] && n="${BENCH_D_NOCACHE_REPS:-$reps}"
    files=()
    for rep in $(seq 1 "$n"); do
        "$BENCH_DIR/d/install.sh" "$BENCH_OUT/d-install-$mode-rep$rep.json" "$mode" || true
        files+=("$BENCH_OUT/d-install-$mode-rep$rep.json")
    done
    python3 "$BENCH_DIR/d/d.py" install "$mode" "${files[@]}"
done
python3 "$BENCH_DIR/lib/benchlib.py" not-run D "archive install to first Ready with an empty image cache (third-party images too)" \
    "removing the shared third-party images (Hasura, Keycloak, Kestra, APISIX, SeaweedFS, ClamAV) needs the user's approval; the no-cache rows rebuild only this project's images"
for t in "DXApplication to Ready on EKS" "drift repair time on EKS" "1, 10 and 50 DXApplication resources to Ready on EKS"; do
    python3 "$BENCH_DIR/lib/benchlib.py" not-run D "$t" "EKS cluster not upgraded to v1.0.0-rc.1 (cluster dxos-demo runs older images for a live demo and was not touched); no kind cluster was created"
done
