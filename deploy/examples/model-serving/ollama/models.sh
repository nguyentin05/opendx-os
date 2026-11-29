#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: models.sh <command>

  init-env                     Create .env from .env.example if needed.
  run <llm> <embedding> [vlm]  Start Ollama and pull the selected models.
  up                           Start serving models from the saved volume.
  list                         List installed models while Ollama is running.
  down                         Remove the Compose container and keep model weights.
  help                         Show this help.

Configure the bind address and port in .env beside this script. See .env.example.
Ollama loads each model into memory when it receives a request for it.

Example:
  ./models.sh run qwen3:1.7b qwen3-embedding:0.6b granite3.2-vision:2b
EOF
}

usage_error() {
    usage >&2
    exit 2
}

if [[ ${1:-} == run ]]; then
    [[ $# -ge 3 && $# -le 4 && -n $2 && -n $3 ]] || usage_error
    [[ $# == 3 || -n $4 ]] || usage_error
else
    [[ $# -le 1 ]] || usage_error
fi

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
compose=(docker compose -f compose.yaml)
ollama=("${compose[@]}" exec -T ollama ollama)

wait_for_ollama() {
    local attempt
    for ((attempt = 0; attempt < 30; attempt++)); do
        if "${ollama[@]}" list >/dev/null 2>&1; then
            return 0
        fi
        sleep 1
    done
    printf 'Ollama did not become ready. Check docker compose logs ollama.\n' >&2
    return 1
}

case "${1:-help}" in
    init-env)
        [[ -f .env ]] || (umask 077; cp -nT -- .env.example .env)
        [[ -f .env ]] || { printf 'Expected .env to be a file.\n' >&2; exit 1; }
        ;;
    run)
        shift
        "${compose[@]}" up -d
        wait_for_ollama
        for model in "$@"; do
            "${ollama[@]}" pull -- "$model"
        done
        ;;
    up) "${compose[@]}" up -d ;;
    list) "${ollama[@]}" list ;;
    down) "${compose[@]}" down ;;
    help|-h|--help) usage ;;
    *) usage_error ;;
esac
