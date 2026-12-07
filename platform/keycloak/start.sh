#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
#
# Refuses to start Keycloak without the knowledge service client secrets. The
# realm declares dxos-rag-worker and dxos-file-service enabled, resolving their
# secrets from ${RAG_WORKER_CLIENT_SECRET} and ${RAG_FILE_CLIENT_SECRET} at
# import; an empty value would import a client that accepts an empty secret.
# The check runs here, not as ${VAR:?} in compose.yaml, so Compose commands that
# do not start Keycloak (config, ps, down) keep working without a .env.
set -euo pipefail

for variable in RAG_WORKER_CLIENT_SECRET RAG_FILE_CLIENT_SECRET; do
    if [ -z "${!variable:-}" ]; then
        echo "[keycloak] FAIL: $variable must be set and non-empty before Keycloak starts" >&2
        exit 1
    fi
done

exec /opt/keycloak/bin/kc.sh "$@"
