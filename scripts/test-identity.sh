#!/bin/sh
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

# Checks OIDC discovery and that the gateway refuses spoofed identity headers.
# For the Compose stack in this directory, the URLs come from the ports in .env;
# for another installation set OIDC_ISSUER_URL and APISIX_URL.

set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# Like docker compose: the environment wins over .env, which wins over the default.
setting() {
    eval "value=\${$1:-}"
    if [ -z "$value" ] && [ -f "$ROOT/deploy/compose/.env" ]; then
        value="$(sed -n "s/^$1=//p" "$ROOT/deploy/compose/.env" | tail -n 1)"
    fi
    printf '%s' "${value:-$2}"
}
OIDC_ISSUER_URL="$(setting OIDC_ISSUER_URL "http://localhost:$(setting KEYCLOAK_PORT 8085)/realms/dxos")"
APISIX_URL="${APISIX_URL:-http://localhost:$(setting APISIX_GATEWAY_PORT 9080)}"

# 1. Verify OIDC discovery endpoint is reachable
if ! curl -fsS "${OIDC_ISSUER_URL}/.well-known/openid-configuration" >/dev/null; then
    echo "[test-identity] FAIL: no OIDC discovery under ${OIDC_ISSUER_URL}; start the stack, or set OIDC_ISSUER_URL and APISIX_URL" >&2
    exit 1
fi

# 2. Verify unauthenticated or spoofed-header request cannot read protected Hasura data
RESP="$(curl -sS -X POST "${APISIX_URL}/v1/graphql" \
    -H "Content-Type: application/json" \
    -H "X-Hasura-User-Id: 22222222-2222-4222-8222-222222222222" \
    -H "X-Hasura-Workspace-Id: 11111111-1111-4111-8111-111111111111" \
    -H "X-Hasura-Role: role_operator" \
    -d '{"query":"{ core_workspaces { id } }"}')"

echo "$RESP" | grep -q '"errors"' || {
    echo "[test-identity] FAIL: spoofed headers returned protected data: $RESP" >&2
    exit 1
}

echo "[test-identity] PASS: OIDC discovery and header-spoofing rejection verified."
