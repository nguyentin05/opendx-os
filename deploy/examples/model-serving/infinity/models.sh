#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: models.sh <command>

  init-env         Create .env from .env.example if needed.
  run <model-id>   Save the selected reranker in .env and start Infinity.
  up               Start Infinity with the configured reranker.
  list             List models served after Infinity finishes loading.
  down             Remove the Compose container and keep cached weights.
  help             Show this help.

Configure the bind address and port in .env beside this script. See .env.example.
Infinity may fetch the selected model at startup. Follow progress with
docker compose logs -f infinity from the project directory.

Example:
  ./models.sh run mixedbread-ai/mxbai-rerank-xsmall-v1
EOF
}

usage_error() {
    usage >&2
    exit 2
}

if [[ ${1:-} == run ]]; then
    [[ $# == 2 && $2 =~ ^[[:alnum:]_./][[:alnum:]_.:/-]*$ ]] || usage_error
else
    [[ $# -le 1 ]] || usage_error
fi

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
compose=(docker compose -f compose.yaml)

init_env() {
    [[ -f .env ]] || (umask 077; cp -nT -- .env.example .env)
    [[ -f .env ]] || { printf 'Expected .env to be a file.\n' >&2; return 1; }
}

save_model() {
    init_env
    local assignment='^[[:blank:]]*(export[[:blank:]]+)?INFINITY_MODEL_ID[[:blank:]]*[:=]'
    if grep -Eq "$assignment" .env; then
        sed -Ei --follow-symlinks "s|$assignment.*|INFINITY_MODEL_ID=$1|" .env
    else
        printf '\nINFINITY_MODEL_ID=%s\n' "$1" >> .env
    fi
}

case "${1:-help}" in
    init-env) init_env ;;
    run)
        save_model "$2"
        INFINITY_MODEL_ID="$2" "${compose[@]}" up -d
        ;;
    up) "${compose[@]}" up -d ;;
    list)
        "${compose[@]}" exec -T infinity python -c \
            "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:7997/models', timeout=5).read().decode())"
        ;;
    down) "${compose[@]}" down ;;
    help|-h|--help) usage ;;
    *) usage_error ;;
esac
