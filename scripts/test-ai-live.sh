#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
#
# Live retry check: drive the real Model Gateway toward a real model server.
#
# Unlike `test-ai.sh`, nothing here fakes the provider. A disposable PostgreSQL
# carries the real operation ledger, LiteLLM's real HTTP client posts to a local
# fault-injecting proxy, and that proxy forwards to a real OpenAI-compatible
# server started by this script (Ollama, serving one small chat model). The proxy
# injects 500/503 responses, timeouts, and connection resets so the retry policy
# is exercised end to end and every POST that leaves the process is counted.
#
# Usage: scripts/test-ai-live.sh
# Requires: docker (with Compose), uv, and network access to pull the model once.
set -euo pipefail
cd "$(dirname "$0")/.."

project="dxos-ai-live-$$"
model="${AI_LIVE_MODEL:-smollm2:135m}"
ollama_port="${AI_LIVE_OLLAMA_PORT:-11434}"

compose() {
    docker compose -p "$project" -f compose.yaml -f compose.rag.yaml "$@"
}

# The fixture requires a database whose name ends in _test; the ai-migrate
# service creates the AI roles and schema, so PostgreSQL alone is not enough.
export POSTGRES_DB=dxos_ai_live_test POSTGRES_PORT=0 BIND_ADDRESS=127.0.0.1
export POSTGRES_USER=dxos_admin POSTGRES_PASSWORD=local-ai-live
export AI_DATABASE_PASSWORD=local-api-live AI_WORKER_DATABASE_PASSWORD=local-worker-live
export AI_BROKER_DATABASE_PASSWORD=local-broker-live
export RAG_WORKER_SERVICE_SUBJECT=33333333-3333-4333-8333-000000000001
export RAG_FILE_SERVICE_SUBJECT=33333333-3333-4333-8333-000000000002
export ENABLED_CAPABILITIES=cap-process,cap-hr,cap-work,cap-data,cap-ai

cleanup() {
    docker rm -f "$project-ollama" >/dev/null 2>&1 || true
    compose down --volumes >/dev/null 2>&1 || true
    docker image rm "$project-postgres:dev" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "[test-ai-live] starting PostgreSQL"
# Only the postgres image is built: the AI overlay's init scripts create the
# runtime roles, and alembic runs from the host like test-ai.sh, so the heavy
# AI image (Docling, torch) is never built here.
compose up -d --build --wait postgres
db_address="$(compose port postgres 5432)"
export AI_MIGRATION_DATABASE_URL="postgres://$POSTGRES_USER:$POSTGRES_PASSWORD@$db_address/$POSTGRES_DB"
export DATABASE_URL="postgres://dxos_ai_api:$AI_DATABASE_PASSWORD@$db_address/$POSTGRES_DB"
export AI_TEST_WORKER_DATABASE_URL="postgres://dxos_ai_worker:$AI_WORKER_DATABASE_PASSWORD@$db_address/$POSTGRES_DB"
export AI_TEST_BROKER_URL="pgmq://dxos_ai_broker:$AI_BROKER_DATABASE_PASSWORD@$db_address/$POSTGRES_DB"

echo "[test-ai-live] starting Ollama with $model"
# The gateway reaches the model over loopback, which LOCAL allows; the container
# publishes on 127.0.0.1 so nothing is exposed beyond this runner.
docker run -d --name "$project-ollama" \
    -p "127.0.0.1:${ollama_port}:11434" \
    -e OLLAMA_NO_CLOUD=1 \
    "ollama/ollama:latest"
for _ in $(seq 1 60); do
    if curl -fsS "http://127.0.0.1:${ollama_port}/api/tags" >/dev/null 2>&1; then break; fi
    sleep 2
done
docker exec "$project-ollama" ollama pull "$model"

export AI_LIVE_MODEL_ENDPOINT="http://127.0.0.1:${ollama_port}/v1"
export AI_LIVE_MODEL_NAME="$model"
# The suite asserts the ledger states and the wire counts, not a wall clock.
export AI_MODEL_TIMEOUT_SECONDS="${AI_MODEL_TIMEOUT_SECONDS:-18}"

cd capabilities/ai
uv sync --locked
uv run alembic upgrade head
uv run pytest tests/test_gateway_live_retry.py -v -p no:cacheprovider