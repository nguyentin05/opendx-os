#!/usr/bin/env bash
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

# Tests the release archive: it packs the source tree again, installs it into a
# temporary directory and checks backup and restore. Run it from the extracted
# archive (or a checkout), not from the directory install.sh wrote:
#
#   /tmp/dxos-open-core-X.Y.Z/scripts/test-installation.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

if [ ! -d "${REPO_ROOT}/tests/operations" ]; then
    echo "[test-installation] NOT_RUN: ${REPO_ROOT} has no tests/; install.sh does not copy them." >&2
    echo "[test-installation] Run scripts/test-installation.sh from the extracted release archive instead." >&2
    exit 1
fi

python3 -m unittest discover -s "${REPO_ROOT}/tests/operations" -v
