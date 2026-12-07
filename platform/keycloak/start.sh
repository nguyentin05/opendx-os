#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
#
# Refuses to start Keycloak without the service client secrets. The realm
# declares dxos-identity-admin, dxos-operator-keycloak, dxos-rag-worker and
# dxos-file-service with their secrets as ${...} placeholders that the import
# resolves from this environment; an empty value would import a client that
# accepts an empty secret. scripts/init-env.sh generates all four.
# The check runs here, not as ${VAR:?} in compose.yaml, so Compose commands that
# do not start Keycloak (config, ps, down) keep working without a .env.
set -euo pipefail

for variable in KEYCLOAK_IDENTITY_SECRET KEYCLOAK_OPERATOR_SECRET RAG_WORKER_CLIENT_SECRET RAG_FILE_CLIENT_SECRET; do
    if [ -z "${!variable:-}" ]; then
        echo "[keycloak] FAIL: $variable must be set and non-empty before Keycloak starts" >&2
        exit 1
    fi
done

exec /opt/keycloak/bin/kc.sh "$@"
