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
#
#
# Writes SeaweedFS's S3 identity file from S3_ACCESS_KEY_ID and
# S3_SECRET_ACCESS_KEY, filling the template /opt/dxos/s3.json
# (platform/seaweedfs/s3.json), then starts SeaweedFS with the given arguments.
# deploy/k8s/apply.sh fills the same template into a Secret on Kubernetes.
set -eu

for name in S3_ACCESS_KEY_ID S3_SECRET_ACCESS_KEY; do
    eval "value=\${$name:-}"
    # Letters, digits, '.', '_' and '-' only: the values go into JSON and sed.
    case "$value" in
        '' | *[!A-Za-z0-9._-]*)
            echo "[seaweedfs] $name must be letters, digits, '.', '_' or '-'" >&2
            exit 1
            ;;
    esac
done

umask 077
sed -e "s|\${S3_ACCESS_KEY_ID}|$S3_ACCESS_KEY_ID|" \
    -e "s|\${S3_SECRET_ACCESS_KEY}|$S3_SECRET_ACCESS_KEY|" \
    /opt/dxos/s3.json >/tmp/s3.json
unset S3_ACCESS_KEY_ID S3_SECRET_ACCESS_KEY

exec /entrypoint.sh "$@"
