#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
#
# Creates or updates the clients that call the Keycloak Admin API, plus the
# client that only owns the platform's role names (ADR 0016).
# dxos-directory only reads accounts; dxos-identity-admin also creates, updates,
# disables and resets them; dxos-operator-keycloak maintains the role
# definitions in dxos-runtime. A confidential client is disabled (or never
# created) when its secret is empty because it must never have one. The script
# also enables master-realm lockout and is safe to run again.
set -euo pipefail

realm="${KEYCLOAK_REALM:-dxos}"
directory_secret="${KEYCLOAK_DIRECTORY_SECRET:-}"
identity_secret="${KEYCLOAK_IDENTITY_SECRET:-}"
operator_secret="${KEYCLOAK_OPERATOR_SECRET:-}"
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

# The client that owns the platform's role names: a client role of
# dxos-runtime is a role assignment, so a user's token carries it (ADR 0016).
# It is never used to obtain a token, so every flow stays off. role_member is
# the default role of the realm: it carries no permission.
runtime_client() {
    local id client
    id="$(kc get clients -r "$realm" -q "clientId=dxos-runtime" --fields id --format csv --noquotes)"
    client='{"clientId":"dxos-runtime","enabled":true,"publicClient":false,"bearerOnly":true,
    "standardFlowEnabled":false,"implicitFlowEnabled":false,"directAccessGrantsEnabled":false,
    "serviceAccountsEnabled":false}'
    if [ -z "$id" ]; then
        printf '%s' "$client" | kc create clients -r "$realm" -f - >/dev/null
        echo "[keycloak] dxos-runtime owns the platform role names"
        id="$(kc get clients -r "$realm" -q "clientId=dxos-runtime" --fields id --format csv --noquotes)"
    else
        printf '%s' "$client" | kc update "clients/$id" -r "$realm" -f -
    fi

    local member='{"name":"role_member","description":"Every signed-in person; grants nothing","clientRole":true}'
    if kc get "clients/$id/roles/role_member" -r "$realm" --fields name >/dev/null 2>&1; then
        printf '%s' "$member" | kc update "clients/$id/roles/role_member" -r "$realm" -f - >/dev/null
    else
        printf '%s' "$member" | kc create "clients/$id/roles" -r "$realm" -f - >/dev/null
        echo "[keycloak] dxos-runtime has role_member"
    fi
    kc add-roles -r "$realm" --rname default-roles-dxos --cclientid dxos-runtime --rolename role_member
}

provision dxos-directory "$directory_secret" KEYCLOAK_DIRECTORY_SECRET view-users
provision dxos-identity-admin "$identity_secret" KEYCLOAK_IDENTITY_SECRET \
    "view-users manage-users query-clients view-clients"
runtime_client
provision dxos-operator-keycloak "$operator_secret" KEYCLOAK_OPERATOR_SECRET \
    "manage-clients query-clients view-clients"
