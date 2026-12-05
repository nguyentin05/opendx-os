#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
#
# Creates or updates the confidential service clients used by dxos-authz.
# dxos-directory only reads accounts; dxos-identity-admin also creates, updates,
# disables and resets them. Either client is disabled (or never created) when
# its secret is empty because a confidential client must never have one. The
# script also enables master-realm lockout and is safe to run again.
set -euo pipefail

realm="${KEYCLOAK_REALM:-dxos}"
directory_secret="${KEYCLOAK_DIRECTORY_SECRET:-}"
identity_secret="${KEYCLOAK_IDENTITY_SECRET:-}"
kc() { /opt/keycloak/bin/kcadm.sh "$@" --config /tmp/kcadm.config; }

for attempt in $(seq 60); do
    if kc config credentials --server "$KEYCLOAK_URL" --realm master \
        --user "$KEYCLOAK_ADMIN" --password "$KEYCLOAK_ADMIN_PASSWORD" >/dev/null 2>&1; then
        break
    fi
    [ "$attempt" -lt 60 ] || { echo "[keycloak] FAIL: Keycloak at $KEYCLOAK_URL is unreachable" >&2; exit 1; }
    sleep 5
done

kc update realms/master -s bruteForceProtected=true -s permanentLockout=false -s failureFactor=5 \
    -s waitIncrementSeconds=60 -s maxFailureWaitSeconds=900 -s maxDeltaTimeSeconds=43200 \
    -s quickLoginCheckMilliSeconds=1000 -s minimumQuickLoginWaitSeconds=60
echo "[keycloak] realm master locks an account for a while after five wrong passwords"

provision() {
    local client_id="$1" secret="$2" secret_name="$3" roles="$4"
    local id client role
    id="$(kc get clients -r "$realm" -q "clientId=$client_id" --fields id --format csv --noquotes)"
    if [ -z "$secret" ]; then
        [ -z "$id" ] || kc update "clients/$id" -r "$realm" -s enabled=false
        echo "[keycloak] $client_id disabled: $secret_name is not set"
        return
    fi
    if ! [[ "$secret" =~ ^[A-Za-z0-9]{16,}$ ]]; then
        echo "[keycloak] FAIL: $secret_name must be at least 16 letters or digits" >&2
        return 1
    fi

    # The secret goes through stdin, not the command line.
    client='{"clientId":"'"$client_id"'","enabled":true,"publicClient":false,"serviceAccountsEnabled":true,
    "standardFlowEnabled":false,"implicitFlowEnabled":false,"directAccessGrantsEnabled":false,
    "clientAuthenticatorType":"client-secret","secret":"'"$secret"'"}'
    if [ -z "$id" ]; then
        printf '%s' "$client" | kc create clients -r "$realm" -f - >/dev/null
    else
        printf '%s' "$client" | kc update "clients/$id" -r "$realm" -f -
    fi
    for role in $roles; do
        kc add-roles -r "$realm" --uusername "service-account-$client_id" \
            --cclientid realm-management --rolename "$role"
    done
    echo "[keycloak] $client_id is enabled with realm-management roles: $roles"
}

provision dxos-directory "$directory_secret" KEYCLOAK_DIRECTORY_SECRET view-users
provision dxos-identity-admin "$identity_secret" KEYCLOAK_IDENTITY_SECRET "view-users manage-users"
