#!/bin/sh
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

# Probes S3 (AccessDenied), the Kestra API (401) and ClamAV (PONG). With
# S3_ENDPOINT, CLAMAV_ADDRESS and KESTRA_URL set, it probes those from here.
# Without them it probes the running Compose stack of this directory from a
# container on its network, since S3 and ClamAV are not published; that
# container adds Python with apk, so it needs the Alpine package mirror.

set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [ -n "${S3_ENDPOINT:-}${CLAMAV_ADDRESS:-}${KESTRA_URL:-}" ]; then
    exec python3 "$ROOT/scripts/supporting_services.py"
fi

cd "$ROOT"
if [ -z "$(docker compose -f deploy/compose/compose.yaml ps -q seaweedfs clamav kestra 2>/dev/null)" ]; then
    echo "[test-supporting-services] NOT_RUN: start the Compose stack, or set S3_ENDPOINT, CLAMAV_ADDRESS and KESTRA_URL" >&2
    exit 1
fi
exec docker compose -f deploy/compose/compose.yaml run --rm --no-deps -T -u root \
    -v "$ROOT/scripts/supporting_services.py:/probe.py:ro" \
    -e S3_ENDPOINT=http://seaweedfs:8333 -e CLAMAV_ADDRESS=clamav:3310 \
    -e KESTRA_URL=http://kestra:8080/api/v1/configs \
    --entrypoint sh postgres -c 'apk add -q --no-cache python3 >/dev/null && exec python3 /probe.py'
