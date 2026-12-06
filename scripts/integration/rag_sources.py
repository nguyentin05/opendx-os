#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
"""Direct real-service source qualification. Never logs credentials or responses."""
import base64
import json
import os
import subprocess
import sys
import time
import uuid
from urllib.parse import urlsplit, unquote, parse_qs, quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def request(url, body=None, headers=None, method=None):
    req = Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urlopen(req, timeout=15) as r:
            return r.status, r.read(22 << 20)
    except HTTPError as e:
        return e.code, e.read(1 << 20)


def db(sql):
    u = urlsplit(os.environ['TEST_DATABASE_URL'])
    require(u.scheme in ('postgres', 'postgresql') and 'test' in u.path,
            'NOT_RUN: disposable PostgreSQL test database required')
    env = dict(os.environ, PGHOST=u.hostname or '', PGPORT=str(u.port or 5432),
               PGDATABASE=unquote(u.path[1:]), PGUSER=unquote(u.username or ''),
               PGPASSWORD=unquote(u.password or ''), PGCONNECT_TIMEOUT='5')
    env['PGSSLMODE'] = parse_qs(u.query).get('sslmode', ['prefer'])[0]
    result = subprocess.run(['psql', '-X', '-Atq', '-v', 'ON_ERROR_STOP=1'],
                            input=sql, env=env, capture_output=True, text=True)
    require(result.returncode == 0, 'database fixture operation failed')
    return result.stdout.strip()


def headers(who, role):
    return {'Authorization': 'Bearer ' + os.environ['RAG_TEST_OIDC_TOKEN_' + who],
            'X-Hasura-Role': role}


def keycloak_admin():
    """Master-realm administrator token when bootstrap credentials are supplied.

    The RAG probe runs in a container with the disposable stack's bootstrap
    environment, so it can map a role in Keycloak as a seeder does (ADR 0016).
    Without credentials the probe still writes the SQL mirror only, as before.
    """
    base = os.environ.get('RAG_TEST_KEYCLOAK_URL', '').rstrip('/')
    password = os.environ.get('RAG_TEST_KEYCLOAK_ADMIN_PASSWORD', '')
    if not base or not password:
        return None, None
    status, raw = request(base + '/realms/master/protocol/openid-connect/token',
                          ('grant_type=password&client_id=admin-cli&username=' +
                           quote(os.environ.get('RAG_TEST_KEYCLOAK_ADMIN', 'admin')) +
                           '&password=' + quote(password)).encode(),
                          {'Content-Type': 'application/x-www-form-urlencoded'})
    require(status == 200, 'Keycloak administrator sign-in failed')
    admin = json.loads(raw)['access_token']
    status, raw = request(base + '/admin/realms/dxos/clients?clientId=dxos-runtime', headers={'Authorization': 'Bearer ' + admin})
    require(status == 200, 'Keycloak client lookup failed')
    for client in json.loads(raw):
        if client.get('clientId') == 'dxos-runtime':
            return base, (admin, client['id'])
    raise RuntimeError('Keycloak has no client dxos-runtime')


def map_role(actor, role, grant=True):
    """Maps (grant) or unmaps (revoke) role for actor in Keycloak, then writes
    the SQL mirror row. A fixture-only account the identity provider does not
    know keeps its SQL row only. Without administrator credentials the mirror
    write still happens, so webhook-shadow qualification is unchanged; jwt
    mode needs the mapping for a real account."""
    base, admin = KC_BASE, KC_ADMIN
    if admin is not None:
        admin_token, client_id = admin
        status, _ = request(base + '/admin/realms/dxos/users/' + actor,
                            headers={'Authorization': 'Bearer ' + admin_token})
        if status == 200:
            status, raw = request(base + '/admin/realms/dxos/clients/' + client_id + '/roles/' + quote(role),
                                  headers={'Authorization': 'Bearer ' + admin_token})
            require(status == 200, 'role is not yet a client role of dxos-runtime: ' + role)
            representation = json.loads(raw)
            method = 'POST' if grant else 'DELETE'
            request(base + '/admin/realms/dxos/users/' + actor + '/role-mappings/clients/' + client_id,
                    json.dumps([representation]).encode(),
                    {'Authorization': 'Bearer ' + admin_token, 'Content-Type': 'application/json'}, method)
    if grant:
        db(f"INSERT INTO core.user_roles(user_id,role_name) VALUES ('{actor}','{role}') ON CONFLICT DO NOTHING;")
    else:
        db(f"DELETE FROM core.user_roles WHERE user_id='{actor}' AND role_name='{role}'")


KC_BASE, KC_ADMIN = None, None


def gql(query, who, role):
    h = headers(who, role)
    h['Content-Type'] = 'application/json'
    status, raw = request(os.environ['RAG_TEST_HASURA_URL'].rstrip('/') + '/v1/graphql',
                          json.dumps({'query': query}).encode(), h)
    require(status == 200, 'Hasura request failed')
    result = json.loads(raw)
    require(not result.get('errors'), 'Hasura query rejected: qualification incomplete')
    return result['data']


def assert_revoked_metadata(status, raw):
    if status in (401, 403):
        return
    require(status == 200, 'revoked metadata probe unavailable')
    result = json.loads(raw)
    if result.get('errors'):
        require(not result.get('data') and all(
            e.get('extensions', {}).get('code') in ('access-denied', 'invalid-headers', 'invalid-jwt', 'permission-denied')
            for e in result['errors']), 'unexpected revoked-session error')
        return
    require(result.get('data', {}).get('core_files_by_pk', 'missing') is None,
            'stale session retained metadata')


def upload(who, app, role, content, *, knowledge=False, expected=200):
    boundary = 'rag' + uuid.uuid4().hex
    filename = 'source.md' if knowledge else 'source.pdf'
    mime = 'text/markdown' if knowledge else 'application/pdf'
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="app_id"\r\n\r\n{app}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f'Content-Type: {mime}\r\n\r\n').encode() + content + f'\r\n--{boundary}--\r\n'.encode()
    h = headers(who, role)
    h['Content-Type'] = 'multipart/form-data; boundary=' + boundary
    policy = 'knowledge' if knowledge else 'private'
    url = os.environ['RAG_TEST_FILE_API_URL'].rstrip('/') + f'/api/cap/process/files/{policy}/upload'
    status, raw = request(url, body, h)
    require(status == expected, f'{policy} upload returned HTTP {status}, expected {expected}')
    return str(uuid.UUID(json.loads(raw)['file_id'])) if expected == 200 else None


def probe_app_knowledge(actors, private_file):
    ai_base = os.environ.get('RAG_TEST_AI_API_URL')
    require(ai_base, 'NOT_RUN: RAG_TEST_AI_API_URL is required for the application knowledge gate')
    ai_base = ai_base.rstrip('/') + '/api/cap/ai'
    files = os.environ['RAG_TEST_FILE_API_URL'].rstrip('/') + '/api/cap/process/files'
    app = 'procurement'
    reader, manager = 'role_procurement_requester', 'role_procurement_manager'
    policy = db("""
        SELECT concat_ws('|', spec#>>'{knowledge,application,allowedRoles,0}',
                              spec#>>'{knowledge,application,manageRoles,0}')
        FROM core.apps WHERE app_id='procurement' AND status='Ready'
    """)
    require(policy == f'{reader}|{manager}',
            'NOT_RUN: install the procurement knowledge policy from the application knowledge guide')

    def grant_role(who, role):
        map_role(actors[who], role)

    for who, selected in [('A', manager), ('A', reader), ('B', reader), ('ADMIN', 'role_operator')]:
        grant_role(who, selected)
    # Grants written in SQL only skip the authz cache flush; wait out ROLE_CACHE_TTL (default 5 s).
    time.sleep(6)

    def ai(who, role, path, *, payload=None, method='GET', revision=None, expected=200):
        h = headers(who, role)
        h['Content-Type'] = 'application/json'
        if revision is not None:
            h['If-Match'] = f'"{revision}"'
        body = None if payload is None else json.dumps(payload).encode()
        status, raw = request(ai_base + path, body, h, method)
        require(status == expected, f'{method} {path.split("?")[0]} returned HTTP {status}, expected {expected}')
        return json.loads(raw) if raw and expected < 400 else None

    content = b'# Runtime source gate\n\nApplication document fixture.\n'
    upload('B', app, reader, content, knowledge=True, expected=403)
    file = upload('A', app, manager, content, knowledge=True)
    original = f'{files}/{file}'
    scan_url = f'{files}/knowledge/{file}/status'
    for _ in range(80):
        status, raw = request(scan_url, headers=headers('A', manager))
        require(status == 200, 'current manager could not poll their app upload')
        result = json.loads(raw)
        require(set(result) == {'file_id', 'scan_status'} and result['file_id'] == file,
                'application scan status exposed extra metadata or changed file identity')
        if result['scan_status'] == 'CLEAN':
            break
        require(result['scan_status'] == 'QUARANTINED', 'clean application fixture got rejected')
        time.sleep(0.5)
    else:
        raise RuntimeError('scanner did not qualify the application fixture')
    require(request(scan_url, headers=headers('A', reader))[0] == 404,
            'uploader without selected MANAGE could poll the app file')

    query = f'{{core_files_by_pk(id:"{file}"){{id file_name}}}}'
    for who, role in [('A', manager), ('A', reader), ('B', reader)]:
        require(gql(query, who, role)['core_files_by_pk'] is None, 'app file exposed in Hasura')
        require(request(original, headers=headers(who, role))[0] == 404,
                'unregistered file bypassed document READ')

    mutation = ('mutation { insert_domain_procurement_requests_one(object:{'
                'vendor_name:"Source gate",item_description:"Attachment guard",quoted_amount:123,'
                f'quote_file_id:"{file}"'
                '}){id}}')
    h = headers('A', reader) | {'Content-Type': 'application/json'}
    status, raw = request(os.environ['RAG_TEST_HASURA_URL'].rstrip('/') + '/v1/graphql',
                          json.dumps({'query': mutation}).encode(), h)
    denied = json.loads(raw)
    require(status == 200 and any(
        'only a file you uploaded to this application can be attached' in error.get('message', '')
        for error in denied.get('errors', [])
    ), 'ordinary attachment write did not reach the application file guard')

    access = {'mode': 'RESTRICTED', 'allowedRoles': [reader]}
    ai('A', manager, '/documents', method='POST',
       payload={'file_id': private_file, 'access': access}, expected=404)
    registered = ai('A', manager, '/documents', method='POST',
                    payload={'file_id': file, 'access': access}, expected=201)
    doc = str(uuid.UUID(registered['document_id']))
    route = f'/documents/{doc}'
    rev = int(registered['revision'])
    page = ai('A', manager, f'/app-knowledge?app_id={app}')
    row = next((row for row in page['sources'] if row['document_id'] == doc), {})
    require(row.get('manageable') and not row.get('readable') and row.get('title') is None
            and row.get('error_code') is None and not row.get('can_retry'), 'MANAGE view revealed READ metadata')
    require(request(original, headers=headers('A', manager))[0] == 404, 'MANAGE granted content READ')
    require(request(original, headers=headers('ADMIN', 'role_operator'))[0] == 404,
            'platform admin bypassed document READ')
    ai('A', manager, route + '/grants', method='POST',
       payload={'user_id': actors['B']}, revision=rev, expected=204)
    rev += 1
    require(request(original, headers=headers('B', reader)) == (200, content),
            'named reader could not fetch the exact verified original')
    map_role(actors['A'], manager, grant=False)
    try:
        require(request(scan_url, headers=headers('A', manager))[0] in (401, 403, 404),
                'revoked uploader could still poll')
        require(request(original, headers=headers('B', reader)) == (200, content),
                'registered application source depended on uploader membership')
    finally:
        grant_role('A', manager)
    ai('A', manager, route + '/grants/' + actors['B'], method='DELETE',
       revision=rev, expected=204)
    rev += 1
    require(request(original, headers=headers('B', reader))[0] == 404,
            'same-token read retained a revoked named grant')
    ai('A', manager, route + '/grants', method='POST',
       payload={'user_id': actors['B']}, revision=rev, expected=204)
    rev += 1
    db("UPDATE core.apps SET status='Removed' WHERE app_id='procurement'")
    try:
        require(request(original, headers=headers('B', reader))[0] in (403, 404),
                'withdrawn app retained source access')
    finally:
        db("UPDATE core.apps SET status='Ready' WHERE app_id='procurement'")
    ai('A', manager, route, method='DELETE', revision=rev, expected=204)
    require(request(original, headers=headers('B', reader))[0] == 404,
            'deleted application source retained bytes')


def infected_pdf():
    # A PDF prefix followed by EICAR is not an EICAR file: real ClamAV returns
    # CLEAN for that malformed input. Embed the harmless standard test file in
    # a valid PDF attachment so the real PDF scanner extracts and detects it.
    signature = b'X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*'
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R /Names << /EmbeddedFiles << /Names [(eicar.com) 3 0 R] >> >> >>',
        b'<< /Type /Pages /Count 0 /Kids [] >>',
        b'<< /Type /Filespec /F (eicar.com) /EF << /F 4 0 R >> >>',
        b'<< /Type /EmbeddedFile /Length ' + str(len(signature)).encode() + b' >>\nstream\n' + signature + b'\nendstream',
    ]
    pdf = b'%PDF-1.7\n'
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += str(i).encode() + b' 0 obj\n' + obj + b'\nendobj\n'
    xref = len(pdf)
    pdf += b'xref\n0 5\n0000000000 65535 f \n'
    pdf += b''.join(f'{offset:010d} 00000 n \n'.encode() for offset in offsets)
    return pdf + f'trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()


def main():
    try:
        import websocket
    except ImportError:
        raise RuntimeError('NOT_RUN: websocket-client required')
    require(int(db('SHOW server_version_num;')) // 10000 == 17, 'PostgreSQL 17 required')
    # Real metadata endpoint must be reachable with deployment-owned authority.
    status, _ = request(os.environ['RAG_TEST_HASURA_URL'].rstrip('/') + '/v1/metadata',
                        b'{"type":"export_metadata","args":{}}',
                        {'Content-Type': 'application/json', 'X-Hasura-Admin-Secret': os.environ['RAG_TEST_HASURA_ADMIN_SECRET']})
    require(status == 200, 'Hasura metadata prerequisite unavailable')
    app_raw = db("SELECT app_id,spec#>>'{knowledge,personalLibrary,allowedRoles,0}' FROM core.apps WHERE status='Ready' AND spec#>>'{knowledge,personalLibrary,enabled}'='true';")
    require(len(app_raw.splitlines()) == 1 and '|' in app_raw, 'NOT_RUN: exactly one registered library required')
    app, role = app_raw.split('|')
    require(all(c.isalnum() or c == '_' for c in app + role), 'invalid library identifiers')
    actors = {}
    for who in ('A', 'B', 'ADMIN'):
        # Decoding is fixture identity selection only; the real services verify JWTs.
        token = os.environ['RAG_TEST_OIDC_TOKEN_' + who]
        claims = json.loads(base64.urlsafe_b64decode(token.split('.')[1] + '==='))
        actors[who] = str(uuid.UUID(claims['sub']))
    require(len(set(actors.values())) == 3, 'NOT_RUN: three distinct fixture users required')
    global KC_BASE, KC_ADMIN
    KC_BASE, KC_ADMIN = keycloak_admin()
    for who, actor in actors.items():
        # UUID-derived fixture email avoids interpolation of untrusted token strings.
        db(f"INSERT INTO core.users(id,email,display_name) VALUES('{actor}','{actor}@rag-test.invalid','RAG fixture') ON CONFLICT(id) DO NOTHING;")
        map_role(actor, role)
    content = b'%PDF-1.7\nNative source isolation fixture\n'
    a = upload('A', app, role, content)
    b = upload('B', app, role, content)
    require(a != b, 'same-byte owners shared a source identity')
    require(db(f"SELECT count(*) FROM core.files WHERE id IN ('{a}','{b}') AND read_policy='OWNER_ONLY'") == '2', 'private policy not stamped')
    for _ in range(60):
        if db(f"SELECT count(*) FROM core.files WHERE id IN ('{a}','{b}') AND scan_status='CLEAN'") == '2':
            break
        time.sleep(0.5)
    else:
        raise RuntimeError('scanner did not qualify clean fixtures')
    endpoint = os.environ['RAG_TEST_FILE_API_URL'].rstrip('/') + '/api/cap/process/files/' + a
    status, body = request(endpoint, headers=headers('A', role))
    require(status == 200 and body == content, 'owner could not read clean original')
    query = f'{{core_files_by_pk(id:"{a}"){{id file_name scanned_at}}}}'
    for who in ('B', 'ADMIN'):
        status, _ = request(endpoint, headers=headers(who, role))
        require(status == 404, 'other owner/admin source was not hidden')
        require(gql(query, who, role)['core_files_by_pk'] is None, 'private metadata disclosed')
    require(gql(query, 'A', role)['core_files_by_pk'] is not None, 'owner metadata unavailable')
    key = db(f"SELECT object_key FROM core.files WHERE id='{a}'")
    object_url = os.environ['RAG_TEST_S3_ENDPOINT'].rstrip('/') + '/' + quote(os.environ['RAG_TEST_S3_BUCKET']) + '/' + quote(key, safe='/')
    status, _ = request(object_url)
    require(status in (401, 403, 404), 'anonymous object read permitted')
    ws_url = os.environ['RAG_TEST_HASURA_URL'].rstrip('/').replace('https://', 'wss://').replace('http://', 'ws://') + '/v1/graphql'
    ws = websocket.create_connection(ws_url, subprotocols=['graphql-ws'], timeout=10)
    try:
        ws.send(json.dumps({'type': 'connection_init', 'payload': {'headers': headers('A', role)}}))
        while json.loads(ws.recv()).get('type') != 'connection_ack':
            pass
        ws.send(json.dumps({'id': 'private', 'type': 'start', 'payload': {'query': 'subscription ' + query}}))
        def next_data():
            for _ in range(20):
                msg = json.loads(ws.recv())
                if msg.get('type') == 'data':
                    require(not msg.get('payload', {}).get('errors'), 'subscription query rejected')
                    return msg['payload']['data']['core_files_by_pk']
            raise RuntimeError('subscription produced no data')
        require(next_data() is not None, 'initial owner subscription missing')
        map_role(actors['A'], role, grant=False)
        db(f"UPDATE core.files SET scanned_at=now() WHERE id='{a}';")
        require(next_data() is None, 'stale subscription disclosed revoked metadata')
        status, _ = request(endpoint, headers=headers('A', role))
        require(status in (401, 403, 404), 'stale JWT retained original access')
        revoked_headers = headers('A', role)
        revoked_headers['Content-Type'] = 'application/json'
        status, raw = request(os.environ['RAG_TEST_HASURA_URL'].rstrip('/') + '/v1/graphql',
                              json.dumps({'query': query}).encode(), revoked_headers)
        assert_revoked_metadata(status, raw)
    finally:
        ws.close()
        map_role(actors['A'], role)
    infected = upload('A', app, role, infected_pdf())
    for _ in range(60):
        state = db(f"SELECT scan_status FROM core.files WHERE id='{infected}'")
        require(state != 'CLEAN', 'infected source blessed CLEAN')
        if state == 'INFECTED':
            break
        time.sleep(0.5)
    else:
        raise RuntimeError('scanner did not detect infected fixture')
    status, _ = request(os.environ['RAG_TEST_FILE_API_URL'].rstrip('/') + '/api/cap/process/files/' + infected, headers=headers('A', role))
    require(status == 422, 'infected original accessible')
    probe_app_knowledge(actors, a)
    print('PASS: live personal and application source, attachment, grant and scanner isolation')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Exceptions from network libraries can contain credentials/response data.
        if isinstance(exc, RuntimeError):
            print(str(exc), file=sys.stderr)
        else:
            print('FAIL: source qualification prerequisite or probe failed', file=sys.stderr)
        sys.exit(2)
