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

# Checks a running `docker compose up` stack: every service is up (and healthy
# where it has a healthcheck), the runtime roles log in with their .env
# passwords, Kestra uses its own database, the operator has installed the
# application packages whose capabilities are enabled, and each HTTP entry point
# answers.
#
#   docker compose -f deploy/compose/compose.yaml up -d --build
#   scripts/test-compose.sh            # waits up to WAIT_SECONDS (default 300)
#
# Honors COMPOSE_PROJECT_NAME and the *_PORT variables, like compose itself.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [ -f deploy/compose/.env ]; then
    set -a
    # shellcheck disable=SC1091
    . ./deploy/compose/.env
    set +a
fi

WAIT_SECONDS="${WAIT_SECONDS:-300}"
SERVICES=(postgres identity hasura keycloak seaweedfs clamav kestra operator cap-process cap-hr apisix workspace-ui)
failures=0

pass() { echo "  PASS  $*"; }
fail() { echo "  FAIL  $*"; failures=$((failures + 1)); }

service_state() {
    # "<state> <health>"; health is empty when the service has no healthcheck.
    docker compose -f deploy/compose/compose.yaml ps -a --format '{{.State}} {{.Health}}' "$1" 2>/dev/null | head -n1
}

echo "[test-compose] Waiting up to ${WAIT_SECONDS}s for services"
deadline=$((SECONDS + WAIT_SECONDS))
while :; do
    pending=()
    for svc in "${SERVICES[@]}"; do
        read -r state health <<<"$(service_state "$svc") "
        if [ "$state" != "running" ] || { [ -n "$health" ] && [ "$health" != "healthy" ]; }; then
            pending+=("$svc")
        fi
    done
    [ ${#pending[@]} -eq 0 ] && break
    if [ $SECONDS -ge $deadline ]; then
        break
    fi
    sleep 5
done

echo "[test-compose] Services"
for svc in "${SERVICES[@]}"; do
    read -r state health <<<"$(service_state "$svc") "
    if [ "$state" = "running" ] && { [ -z "$health" ] || [ "$health" = "healthy" ]; }; then
        pass "$svc ${health:-running}"
    else
        fail "$svc state=${state:-missing} health=${health:-none}"
    fi
done

echo "[test-compose] Database"
psql_as() {
    # Log in from a separate container over the compose network, with the
    # password the postgres service was given. (Inside the postgres container
    # loopback connections are trusted, which would prove nothing.)
    local role="$1" password_var="$2" db="$3" sql="$4"
    local out
    if out="$(docker compose -f deploy/compose/compose.yaml run --rm --no-deps -T --entrypoint sh postgres -c \
        "PGPASSWORD=\"\$$password_var\" psql -h postgres -U $role -d $db -tAc \"$sql\" 2>&1" 2>/dev/null)"; then
        echo "$out"
    else
        echo "$out" | tail -n1
        return 1
    fi
}
for pair in dxos_hasura:HASURA_DATABASE_PASSWORD dxos_process:PROCESS_DATABASE_PASSWORD dxos_authz:AUTHZ_DATABASE_PASSWORD dxos_hr:HR_DATABASE_PASSWORD; do
    role="${pair%%:*}"
    out="$(psql_as "$role" "${pair#*:}" '$POSTGRES_DB' 'SELECT current_user')" || true
    if [ "$out" = "$role" ]; then pass "$role logs in"; else fail "$role cannot log in: $out"; fi
done
out="$(psql_as dxos_kestra KESTRA_DATABASE_PASSWORD dxos_kestra \
    "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'")" || true
if [[ "$out" =~ ^[0-9]+$ ]] && [ "$out" -gt 0 ]; then
    pass "Kestra created ${out} tables in dxos_kestra"
else
    fail "Kestra database has no tables: $out"
fi
out="$(docker compose -f deploy/compose/compose.yaml exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tA' \
    <<<"SELECT string_agg(cap_id, ',' ORDER BY cap_id) FROM core.capabilities WHERE enabled" 2>&1)" || true
if [ -n "$out" ]; then pass "enabled capabilities: $out"; else fail "no capability registered"; fi

echo "[test-compose] Applications"
# OPERATOR_APPS_DIR is relative to the Compose project directory (deploy/compose).
apps_dir="${OPERATOR_APPS_DIR:-../../apps}"
case "$apps_dir" in
    /*) ;;
    *) apps_dir="$ROOT/deploy/compose/$apps_dir" ;;
esac
want="$(find "$apps_dir" -mindepth 2 -maxdepth 2 -name manifest.yaml | wc -l)"
# The third column names the capabilities an app declares that ENABLED_CAPABILITIES
# leaves off; the operator refuses such an app, so it is not expected Ready.
app_status() {
    docker compose -f deploy/compose/compose.yaml exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tA -F " "' <<<"
        SELECT a.app_id, a.status, coalesce((
            SELECT string_agg(cap, ',' ORDER BY cap)
              FROM jsonb_array_elements_text(a.spec->'capabilities') cap
             WHERE NOT EXISTS (SELECT 1 FROM core.capabilities c WHERE c.cap_id = cap AND c.enabled)), '')
          FROM core.apps a WHERE a.status <> 'Removed' ORDER BY 1" 2>&1
}
# The operator's first pass may still be running.
while :; do
    rows="$(app_status)"
    ready="$(awk '$2 == "Ready"' <<<"$rows" | grep -c . || true)"
    disabled="$(awk '$2 != "Ready" && $3 != ""' <<<"$rows" | grep -c . || true)"
    [ "$ready" -ge $((want - disabled)) ] || [ $SECONDS -ge $deadline ] && break
    sleep 5
done
while read -r app status missing; do
    [ -z "$app" ] && continue
    if [ "$status" = "Ready" ]; then
        pass "$app Ready"
    elif [ -n "$missing" ]; then
        pass "$app not installed: needs ${missing}, which ENABLED_CAPABILITIES leaves off"
    else
        fail "$app $status"
    fi
done <<<"$rows"
if [ "$ready" -lt $((want - disabled)) ]; then
    fail "${ready} of $((want - disabled)) packages in ${apps_dir} installed (see: docker compose -f deploy/compose/compose.yaml logs operator)"
fi

echo "[test-compose] HTTP entry points"
probe() {
    local name="$1" url="$2" want="$3" code
    code="$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$url" || true)"
    if [ "$code" = "$want" ]; then pass "$name $url -> $code"; else fail "$name $url -> $code (want $want)"; fi
}
probe hasura "http://localhost:${HASURA_PORT:-8080}/healthz" 200
probe cap-process "http://localhost:${CAP_PROCESS_PORT:-8091}/healthz" 200
probe keycloak "http://localhost:${KEYCLOAK_PORT:-8085}/realms/dxos" 200
probe gateway "http://localhost:${APISIX_GATEWAY_PORT:-9080}/realms/dxos" 200
probe workspace-ui "http://localhost:${WORKSPACE_UI_PORT:-5173}/" 200
headers="$(curl -sI -m 10 "http://localhost:${WORKSPACE_UI_PORT:-5173}/" | tr -d '\r' || true)"
for header in "Content-Security-Policy: .*frame-ancestors 'none'" 'X-Content-Type-Options: nosniff' 'Referrer-Policy: no-referrer' 'Server: nginx$'; do
    if grep -qi "^${header}" <<<"$headers"; then pass "workspace-ui sends ${header}"; else fail "workspace-ui is missing ${header}"; fi
done
# Module workers (the pdf.js worker) only run when served as JavaScript.
worker="$(docker compose -f deploy/compose/compose.yaml exec -T workspace-ui sh -c 'ls /usr/share/nginx/html/assets/*.mjs' 2>/dev/null | head -n1 | tr -d '\r' || true)"
type="$(curl -sI -m 10 "http://localhost:${WORKSPACE_UI_PORT:-5173}/assets/${worker##*/}" | tr -d '\r' | grep -i '^content-type:' || true)"
if [ -n "$worker" ] && grep -qi 'application/javascript' <<<"$type"; then
    pass "workspace-ui serves ${worker##*/} as JavaScript"
else
    fail "workspace-ui serves the .mjs worker as '${type:-nothing}'"
fi
# Kestra's API sits behind basic auth: 401 without credentials means it is serving.
probe kestra "http://localhost:${KESTRA_PORT:-8082}/api/v1/configs" 401
# Without a Keycloak token nothing is served: identity answers 401, and Hasura
# refuses the GraphQL request.
probe identity "http://localhost:${APISIX_GATEWAY_PORT:-9080}/api/auth/me" 401
probe cap-hr "http://localhost:${APISIX_GATEWAY_PORT:-9080}/api/cap/hr/me" 401
out="$(curl -s -m 10 -H 'Content-Type: application/json' -H 'X-Hasura-Role: role_procurement_manager' \
    -H 'X-Hasura-User-Id: 22222222-2222-4222-8222-222222222222' \
    -d '{"query":"{ domain_procurement_requests { id } }"}' "http://localhost:${APISIX_GATEWAY_PORT:-9080}/v1/graphql" || true)"
if [[ "$out" == *'"errors"'* ]]; then pass "GraphQL without a token is refused"; else fail "GraphQL without a token answered: $out"; fi

if [ "$failures" -gt 0 ]; then
    echo "[test-compose] FAIL: ${failures} check(s) failed"
    exit 1
fi
echo "[test-compose] PASS"
