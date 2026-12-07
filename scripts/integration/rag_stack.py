#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
"""Runs rag_sources.py against the running Compose stack of this directory.

The stack runs the AI runtime on a database whose name contains "test", and
has the demo accounts of `scripts/seed-demo.py seed`.
Three of them sign in through seed-demo's temporary client. The probe runs in a
container on the stack network, because S3 is not published; that container
adds Python and websocket-client with apk.
"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('seed_demo', ROOT / 'scripts' / 'seed-demo.py')
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)

# Two owners and the platform operator, who must not see the owners' sources either.
USERS = {'A': 'an.nguyen', 'B': 'binh.tran', 'ADMIN': 'quan.tri'}


def main():
    if 'test' not in demo.ENV.get('POSTGRES_DB', 'dxos_db'):
        sys.exit('NOT_RUN: the stack database name must contain "test"; set POSTGRES_DB before the first start')
    tokens = demo.with_demo_client(lambda: {who: demo.sign_in(name) for who, name in USERS.items()})
    # Secrets reach the container through the environment, never the command line.
    secrets = {'RAG_TEST_OIDC_TOKEN_' + who: token for who, token in tokens.items()}
    secrets['RAG_TEST_HASURA_ADMIN_SECRET'] = demo.ENV.get('HASURA_ADMIN_SECRET', 'dxos_admin_secret')
    # The demo users are real Keycloak accounts: map their roles there, as a
    # seeder does (ADR 0017), so their tokens carry the roles.
    if demo.ENV.get('KEYCLOAK_ADMIN_PASSWORD'):
        secrets['RAG_TEST_KEYCLOAK_URL'] = 'http://keycloak:8085'
        secrets['RAG_TEST_KEYCLOAK_ADMIN'] = demo.ENV.get('KEYCLOAK_ADMIN', 'admin')
        secrets['RAG_TEST_KEYCLOAK_ADMIN_PASSWORD'] = demo.ENV['KEYCLOAK_ADMIN_PASSWORD']
    settings = {'RAG_TEST_HASURA_URL': 'http://hasura:8080',
                'RAG_TEST_FILE_API_URL': 'http://cap-process:8081',
                'RAG_TEST_AI_API_URL': 'http://cap-ai:8084',
                'RAG_TEST_S3_ENDPOINT': 'http://seaweedfs:8333',
                'RAG_TEST_S3_BUCKET': demo.ENV.get('S3_BUCKET', 'dxos-attachments')}
    command = ['docker', 'compose', '-f', 'deploy/compose/compose.yaml', 'run', '--rm', '--no-deps', '-T', '-u', 'root',
               '-v', f'{ROOT / "scripts" / "integration"}:/probe:ro']
    for key, value in settings.items():
        command += ['-e', f'{key}={value}']
    for key in secrets:
        command += ['-e', key]
    command += ['--entrypoint', 'sh', 'postgres', '-c',
                'apk add -q --no-cache python3 py3-websocket-client >/dev/null && '
                'TEST_DATABASE_URL="postgres://$POSTGRES_USER:$POSTGRES_PASSWORD@postgres:5432/$POSTGRES_DB" '
                'exec python3 /probe/rag_sources.py']
    return subprocess.run(command, cwd=ROOT, env={**os.environ, **secrets}, check=False).returncode


if __name__ == '__main__':
    sys.exit(main())
