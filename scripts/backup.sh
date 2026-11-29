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
    echo "ERROR: DATABASE_URL and OBJECTS_DIR are required for coordinated backup" >&2
    exit 1
fi

# pg_dump refuses a server newer than itself; say which client to use instead.
server_major=$(( $(psql -X -At "$DATABASE_URL" -c 'SHOW server_version_num') / 10000 ))
client_major=$(pg_dump --version | awk '{print $3}' | cut -d. -f1)
if [ "$client_major" -lt "$server_major" ]; then
    echo "ERROR: pg_dump ${client_major} cannot dump PostgreSQL ${server_major}; install the PostgreSQL ${server_major} client or run this script in a postgres:${server_major} container" >&2
    exit 1
fi

BACKUP_DIR="$1"
mkdir -p "${BACKUP_DIR}/objects"

# Owners and grants stay in the dump: the runtime roles exist on every
# installation (06_runtime_roles.sql), and the services need their grants back.
pg_dump --clean --if-exists "$DATABASE_URL" > "${BACKUP_DIR}/database.sql"
cp -R "${OBJECTS_DIR}/." "${BACKUP_DIR}/objects/"
(cd "${BACKUP_DIR}" && find objects -type f -exec sha256sum {} + | sort > objects.sha256)
(cd "${BACKUP_DIR}" && sha256sum database.sql > database.sql.sha256)

echo "[backup] Coordinated database and object store backup saved to ${BACKUP_DIR}"
