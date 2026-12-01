#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
#
#   scripts/test-rag.sh source
#
# The live File Service gate for personal and application knowledge sources. With TEST_DATABASE_URL set
# it probes the installation that the RAG_TEST_* variables name; without it, the
# running Compose stack of this directory (docs/contribute/verification.md).
set -euo pipefail
if [ "${1:-}" != source ]; then
    echo 'Use scripts/test-rag.sh source for the Core file gate or make test-ai for Python AI.' >&2
    exit 2
fi
if [ -n "${TEST_DATABASE_URL:-}" ]; then
    exec python3 "$(dirname "$0")/integration/rag_sources.py"
fi
exec python3 "$(dirname "$0")/integration/rag_stack.py"
