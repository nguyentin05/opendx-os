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

set -euo pipefail

if [ $# -lt 1 ] || [ -z "${1:-}" ]; then
    echo "Usage: $0 <backup_dir>" >&2
    exit 1
fi

if [ -z "${DATABASE_URL:-}" ] || [ -z "${OBJECTS_DIR:-}" ]; then
    echo "ERROR: DATABASE_URL and OBJECTS_DIR are required for coordinated restore" >&2
    exit 1
fi

BACKUP_DIR="$1"
if [ ! -f "${BACKUP_DIR}/database.sql" ] || [ ! -f "${BACKUP_DIR}/database.sql.sha256" ] \
    || [ ! -d "${BACKUP_DIR}/objects" ] || [ ! -f "${BACKUP_DIR}/objects.sha256" ]; then
    echo "ERROR: incomplete backup archive in ${BACKUP_DIR}" >&2
    exit 1
fi
# A store in the backup must have a target, so a restore is never silently partial.
if [ -f "${BACKUP_DIR}/kestra.sql" ] && [ -z "${KESTRA_DATABASE_URL:-}" ]; then
    echo "ERROR: the backup holds the Kestra database; set KESTRA_DATABASE_URL" >&2
    exit 1
fi
if [ -f "${BACKUP_DIR}/keycloak.sql" ] && [ -z "${KEYCLOAK_DATABASE_URL:-}" ]; then
    echo "ERROR: the backup holds the Keycloak database; set KEYCLOAK_DATABASE_URL" >&2
    exit 1
fi
if [ -d "${BACKUP_DIR}/keycloak" ] && [ -z "${KEYCLOAK_DATA_DIR:-}" ]; then
    echo "ERROR: the backup holds the Keycloak store; set KEYCLOAK_DATA_DIR" >&2
    exit 1
fi

# An installation without files has an empty objects.sha256, which sha256sum -c rejects.
if [ -s "${BACKUP_DIR}/objects.sha256" ]; then
    (cd "${BACKUP_DIR}" && sha256sum -c objects.sha256 >/dev/null)
fi
(cd "${BACKUP_DIR}" && sha256sum -c database.sql.sha256 >/dev/null)
if [ -d "${BACKUP_DIR}/keycloak" ]; then
    (cd "${BACKUP_DIR}" && sha256sum -c keycloak.sha256 >/dev/null)
fi

server_major=$(( $(psql -X -At "$DATABASE_URL" -c 'SHOW server_version_num') / 10000 ))
client_major=$(psql --version | awk '{print $3}' | cut -d. -f1)
if [ "$client_major" -lt "$server_major" ]; then
    echo "ERROR: psql ${client_major} is older than PostgreSQL ${server_major}; install the PostgreSQL ${server_major} client or run this script in a postgres:${server_major} container" >&2
    exit 1
fi

# One transaction per database: a failed replay leaves the target unchanged.
psql -X -q -v ON_ERROR_STOP=1 --single-transaction "$DATABASE_URL" -f "${BACKUP_DIR}/database.sql" >/dev/null
if [ -f "${BACKUP_DIR}/kestra.sql" ]; then
    psql -X -q -v ON_ERROR_STOP=1 --single-transaction "$KESTRA_DATABASE_URL" -f "${BACKUP_DIR}/kestra.sql" >/dev/null
fi
if [ -f "${BACKUP_DIR}/keycloak.sql" ]; then
    psql -X -q -v ON_ERROR_STOP=1 --single-transaction "$KEYCLOAK_DATABASE_URL" -f "${BACKUP_DIR}/keycloak.sql" >/dev/null
fi

mkdir -p "${OBJECTS_DIR}"
rm -rf "${OBJECTS_DIR:?}"/*
cp -R "${BACKUP_DIR}/objects/." "${OBJECTS_DIR}/"
if [ -d "${BACKUP_DIR}/keycloak" ]; then
    mkdir -p "${KEYCLOAK_DATA_DIR}"
    rm -rf "${KEYCLOAK_DATA_DIR:?}"/*
    cp -R "${BACKUP_DIR}/keycloak/." "${KEYCLOAK_DATA_DIR}/"
fi

# Verify every core.file_objects row has matching object bytes and SHA-256 digest on disk
psql -v ON_ERROR_STOP=1 -At "$DATABASE_URL" -c "SELECT object_key || '|' || sha256_hash FROM core.files" | while IFS='|' read -r obj_key expected_hash; do
    [ -z "$obj_key" ] && continue
    target_file="${OBJECTS_DIR}/${obj_key}"
    if [ ! -f "$target_file" ]; then
        echo "ERROR: restored database references missing object: ${obj_key}" >&2
        exit 1
    fi
    actual_hash="$(sha256sum "$target_file" | awk '{print $1}')"
    if [ "$actual_hash" != "$expected_hash" ]; then
        echo "ERROR: digest mismatch for ${obj_key}: expected ${expected_hash}, got ${actual_hash}" >&2
        exit 1
    fi
done

# Each runtime role must still read what its service needs first.
checks=(
    "dxos_authz|SELECT 1 FROM core.users, core.user_roles, core.roles, core.apps, core.capabilities LIMIT 1"
    "dxos_process|SELECT 1 FROM core.apps, core.files, core.outbox_events LIMIT 1"
    "dxos_hr|SELECT 1 FROM core.users, core.user_roles, core.roles, core.apps LIMIT 1"
)
has() { [ "$(psql -X -At "$DATABASE_URL" -c "SELECT to_regclass('$1') IS NOT NULL")" = t ]; }
if has hdb_catalog.hdb_metadata; then
    checks+=("dxos_hasura|SELECT 1 FROM hdb_catalog.hdb_metadata LIMIT 1")
fi
if has cap_hr.staff; then
    checks+=("dxos_hr|SELECT 1 FROM cap_hr.org_units, cap_hr.staff LIMIT 1")
fi
if has cap_work.work_items; then
    checks+=("dxos_process|SELECT 1 FROM cap_work.work_items LIMIT 1")
fi
if has cap_ai.alembic_version; then
    checks+=(
        "dxos_ai_api|SELECT 1 FROM cap_ai.alembic_version, cap_ai.documents LIMIT 1"
        "dxos_ai_worker|SELECT 1 FROM cap_ai.alembic_version, cap_ai.document_chunks LIMIT 1"
    )
fi
for check in "${checks[@]}"; do
    role="${check%%|*}"
    statement="${check#*|}"
    if ! psql -X -q -v ON_ERROR_STOP=1 "$DATABASE_URL" -c "SET ROLE ${role}" -c "$statement" >/dev/null; then
        echo "ERROR: restored database refuses ${role}: ${statement}" >&2
        exit 1
    fi
done
if [ -f "${BACKUP_DIR}/kestra.sql" ] \
    && ! psql -X -q -v ON_ERROR_STOP=1 "$KESTRA_DATABASE_URL" -c "SET ROLE dxos_kestra" -c "SELECT 1 FROM flows, queues LIMIT 1" >/dev/null; then
    echo "ERROR: restored Kestra database refuses dxos_kestra: SELECT 1 FROM flows, queues LIMIT 1" >&2
    exit 1
fi

if [ -f "${BACKUP_DIR}/keycloak.sql" ] \
    && ! psql -X -q -v ON_ERROR_STOP=1 "$KEYCLOAK_DATABASE_URL" -c "SELECT 1 FROM realm, user_entity LIMIT 1" >/dev/null; then
    echo "ERROR: restored Keycloak database has no realm or user tables" >&2
    exit 1
fi

echo "[restore] Coordinated database and object store restore verified."
