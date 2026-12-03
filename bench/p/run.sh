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
#
# P: permission overhead on 10,000, 100,000 and 1,000,000 requests (BENCH_P_SIZES),
# 3 repetitions of 200 timed requests per scope.
set -euo pipefail
. "$(dirname "$0")/../lib/stack.sh"
trap 'stack_down' EXIT
raise_limits
export BENCH_P_OVERRIDES="$LIMITS_NOTE"
stack_up
for rows in ${BENCH_P_SIZES:-10000 100000 1000000}; do
    python3 "$BENCH_DIR/p/p.py" "$rows" "${BENCH_P_REQUESTS:-200}" "${BENCH_P_REPS:-3}"
done
