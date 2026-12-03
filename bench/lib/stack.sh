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
# Disposable benchmark stack: sourced by the suite runners.
#
#   BENCH_STACK_DIR   directory holding compose.yaml and the stack's .env (default: this repository)
#   BENCH_PROJECT     Compose project (default dxos-bench)
#   BENCH_PORT_BASE   first two digits of the published ports (default 46: 46173, 46432, ...)
#   BENCH_STACK_LOCK  lock file for hosts that run one stack at a time (default: none)
#   BENCH_OVERRIDES   extra Compose files, space separated (absolute paths)
#
# Commands run with a clean environment (env -i), so a shell's exported
# variables never leak into the stack.

BENCH_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BENCH_REPO="$(cd "$BENCH_DIR/.." && pwd)"
BENCH_STACK_DIR="${BENCH_STACK_DIR:-$BENCH_REPO}"
BENCH_PROJECT="${BENCH_PROJECT:-dxos-bench}"
BENCH_PORT_BASE="${BENCH_PORT_BASE:-46}"
BENCH_OVERRIDES="${BENCH_OVERRIDES:-}"
export BENCH_DIR BENCH_REPO BENCH_STACK_DIR BENCH_PROJECT

log() { printf '[bench %s] %s\n' "$(date +%T)" "$*" >&2; }

clean_env() {
    env -i HOME="$HOME" PATH="$PATH" USER="${USER:-$(id -un)}" LANG=C.UTF-8 TERM=dumb \
        BENCH_APISIX_YAML="${BENCH_APISIX_YAML:-}" "$@"
}

# BENCH_AI=1 adds the knowledge overlay (compose.rag.yaml), as make ai-up does.
dc() {
    local files=(-f compose.yaml) f
    [ "${BENCH_AI:-0}" = 1 ] && files+=(-f compose.rag.yaml)
    for f in $BENCH_OVERRIDES ${BENCH_CPUSET_FILE:-}; do files+=(-f "$f"); done
    (cd "$BENCH_STACK_DIR" && clean_env docker compose -p "$BENCH_PROJECT" "${files[@]}" "$@")
}

# psql as the database owner; extra arguments go to psql, SQL on stdin.
bench_psql() {
    docker exec -i "$BENCH_PROJECT-postgres-1" sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -qtA "$@"' sh "$@"
}

stack_lock() {
    [ -n "${BENCH_STACK_LOCK:-}" ] || return 0
    local waited=0
    while [ -e "$BENCH_STACK_LOCK" ] && ! grep -qx "$BENCH_STACK_DIR" "$BENCH_STACK_LOCK" 2>/dev/null; do
        [ "$waited" -ge 3600 ] && { log "stack lock $BENCH_STACK_LOCK held by $(cat "$BENCH_STACK_LOCK")"; return 1; }
        log "waiting for stack lock held by $(head -1 "$BENCH_STACK_LOCK")"
        sleep 30; waited=$((waited + 30))
    done
    printf '%s\n' "$BENCH_STACK_DIR" > "$BENCH_STACK_LOCK"
}

stack_unlock() {
    [ -n "${BENCH_STACK_LOCK:-}" ] && grep -qx "$BENCH_STACK_DIR" "$BENCH_STACK_LOCK" 2>/dev/null && rm -f "$BENCH_STACK_LOCK"
    return 0
}

# A fresh .env from scripts/init-env.sh with only the ports and project changed.
stack_env() {
    local env="$BENCH_STACK_DIR/.env" b="$BENCH_PORT_BASE" kv k
    [ -f "$env" ] && return 0
    clean_env "$BENCH_STACK_DIR/scripts/init-env.sh" "$env" >&2
    for kv in WORKSPACE_UI_PORT=${b}173 POSTGRES_PORT=${b}432 HASURA_PORT=${b}080 KESTRA_PORT=${b}082 \
              KEYCLOAK_PORT=${b}085 CAP_PROCESS_PORT=${b}091 APISIX_GATEWAY_PORT=${b}980 \
              COMPOSE_PROJECT_NAME="$BENCH_PROJECT"; do
        k="${kv%%=*}"
        if grep -qE "^#? ?${k}=" "$env"; then
            sed -i -E "s|^#? ?${k}=.*|${kv}|" "$env"
        else
            printf '%s\n' "$kv" >> "$env"
        fi
    done
}

app_status() { bench_psql -c "SELECT status FROM core.apps WHERE app_id='$1'" 2>/dev/null | tr -d '[:space:]'; }

wait_app() {
    local app="$1" limit="${2:-600}" start=$SECONDS
    until [ "$(app_status "$app")" = "Ready" ]; do
        [ $((SECONDS - start)) -ge "$limit" ] && { log "$app not Ready after ${limit}s"; return 1; }
        sleep 2
    done
}

seed_demo() {
    (cd "$BENCH_STACK_DIR" && clean_env DXOS_PSQL="docker exec -i $BENCH_PROJECT-postgres-1" \
        python3 scripts/seed-demo.py seed) >&2
}

# stack_up [ai]: lock, .env, build and start, wait for procurement, seed the demo users.
stack_up() {
    stack_lock || return 1
    stack_env
    if [ "${1:-}" = ai ]; then
        (cd "$BENCH_STACK_DIR" && clean_env scripts/ai-up.sh) >&2 || return 1
    else
        dc up -d --build >&2 || return 1
    fi
    wait_app procurement 600 || return 1
    seed_demo
}

stack_down() {
    BENCH_AI=1 dc down -v --remove-orphans >&2 || true
    stack_unlock
}

# raise_limits: gateway limit-count raised on every route (disposable stack only); adds the override file.
raise_limits() {
    export BENCH_APISIX_YAML="$BENCH_OUT/apisix-raised-limits.yaml"
    python3 - "$BENCH_STACK_DIR/platform/apisix/apisix.yaml" "$BENCH_APISIX_YAML" <<'PY'
import re, sys
text = open(sys.argv[1]).read()
out, n = re.subn(r"(limit-count:\n(?:\s+#.*\n)*\s+count: )\d+", r"\g<1>1000000", text)
assert n > 0, "no limit-count found"
open(sys.argv[2], "w").write(out)
print(f"[bench] raised {n} limit-count values (1200, 600, 300, 120 per 60 s) to 1000000 in {sys.argv[2]}", file=sys.stderr)
PY
    BENCH_OVERRIDES="$BENCH_OVERRIDES $BENCH_DIR/overrides/gateway-limits.yaml"
    export BENCH_OVERRIDES
}
LIMITS_NOTE="gateway limit-count raised to 1000000 per window on every route (shipped: 1200, 600, 300 and 120 per 60 s; bench/overrides/gateway-limits.yaml), disposable stack only"

# pin_stack <cpuset>: every stack service pinned to the CPU set (Compose override written to BENCH_OUT).
pin_stack() {
    local f="$BENCH_OUT/stack-cpuset-$1.yaml" s services
    services="$(BENCH_CPUSET_FILE='' dc config --services)"
    { printf '# SPDX-License-Identifier: Apache-2.0\n# Copyright 2026 DX-OS Open-Core Contributors\n# Generated by bench/lib/stack.sh pin_stack for the disposable benchmark stack.\n'
      echo "services:"; for s in $services; do printf '  %s:\n    cpuset: "%s"\n' "$s" "$1"; done; } > "$f"
    export BENCH_CPUSET_FILE="$f"
}
