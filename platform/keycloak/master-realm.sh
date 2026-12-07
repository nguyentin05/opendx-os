#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
#
# Enables lockout on the master realm, which Keycloak creates itself and which
# is never imported. The dxos realm is declared in realm-export.json and imported
# only into an empty Keycloak store, so nothing here changes it. Safe to run again.
set -euo pipefail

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
