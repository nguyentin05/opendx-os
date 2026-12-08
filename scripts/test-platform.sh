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

# Loads the platform schema into an empty database and runs the SQL contract
# assertions. TEST_DATABASE_URL names that database (a disposable PostgreSQL
# 17); without it, the script creates a scratch database in the running Compose
# stack of this directory and drops it at exit.

set -eu

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"

if [ -n "${TEST_DATABASE_URL:-}" ]; then
    run_sql() { psql -v ON_ERROR_STOP=1 "$TEST_DATABASE_URL" -f "$ROOT_DIR/$1"; }
else
    cd "$ROOT_DIR"
    scratch="contract_test_$$"
    # stack_psql <database> [psql arguments], as the stack's administrator.
    stack_psql() {
        docker compose -f deploy/compose/compose.yaml exec -T postgres sh -c \
            'db="$1"; shift; exec psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$db" "$@"' sh "$@"
    }
    if ! stack_psql postgres -qc "CREATE DATABASE $scratch" </dev/null; then
        echo "[test-platform] NOT_RUN: set TEST_DATABASE_URL to a disposable PostgreSQL 17 database, or start the Compose stack" >&2
        exit 1
    fi
    trap 'stack_psql postgres -qc "DROP DATABASE IF EXISTS $scratch WITH (FORCE)" </dev/null' EXIT
    run_sql() { stack_psql "$scratch" -f - <"$ROOT_DIR/$1"; }
fi

for file in \
    platform/postgres/init/01_core_schema.sql \
    platform/postgres/init/02_capability_registry.sql \
    platform/postgres/init/03_app_registry.sql \
    platform/postgres/init/05_operator_deployments.sql \
    platform/postgres/init/07_app_definitions.sql \
    platform/postgres/capabilities/cap_process.sql \
    platform/postgres/migrations/core/0009_app_knowledge_policy.sql \
    platform/postgres/tests/core_contract.sql \
    platform/postgres/capabilities/cap_hr.sql \
    platform/postgres/capabilities/cap_work.sql \
    platform/postgres/tests/capabilities_contract.sql
do
    run_sql "$file"
done

echo "[test-platform] PASS: core, cap-hr and cap-work behavioral SQL assertions verified."
