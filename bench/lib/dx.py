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
"""Helpers for a disposable benchmark stack: PKCE sign-in with the UI client, calls through the UI origin.

Ported from the 2026-11-30 regression harness. The stack is the Compose project
BENCH_PROJECT (default dxos-bench) started from BENCH_STACK_DIR (default: this
repository), whose .env gives the ports. Secrets from .env stay in memory.
"""
import base64, hashlib, html, http.cookiejar, json, os, pathlib, re, secrets, subprocess, time, urllib.error, urllib.parse, urllib.request, uuid

ROOT = pathlib.Path(os.environ.get("BENCH_STACK_DIR") or pathlib.Path(__file__).resolve().parents[2])
PROJECT = os.environ.get("BENCH_PROJECT", "dxos-bench")
ENV = {}
for line in (ROOT / ".env").read_text().splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        ENV[k] = v
KC = f"http://localhost:{ENV['KEYCLOAK_PORT']}"
UI = ENV.get("DXOS_APP_URL") or f"http://localhost:{ENV['WORKSPACE_UI_PORT']}"  # same-origin proxy to APISIX
GW = f"http://localhost:{ENV['APISIX_GATEWAY_PORT']}"
BASE = os.environ.get("DX_BASE", UI)
PW = ENV.get("DEMO_PASSWORD", "Demo@2026")
REQ, MGR, FIN = "role_procurement_requester", "role_procurement_manager", "role_procurement_finance"
LIB, OP = "role_library_user", "role_operator"
STATS = {"429": 0, "502": 0, "5xx": 0, "calls": 0}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def http(url, data=None, token=None, form=False, method=None, headers=None, raw=None, timeout=60):
    h = {"Origin": UI} if url.startswith(UI) or url.startswith(GW) else {}
    h.update(headers or {})
    if token:
        h["Authorization"] = "Bearer " + token
    body = raw
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode(); h["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode(); h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    STATS["calls"] += 1
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            b = r.read()
            try:
                return r.status, json.loads(b) if b else None
            except ValueError:
                return r.status, b
    except urllib.error.HTTPError as e:
        b = e.read()
        if e.code == 429: STATS["429"] += 1
        if e.code == 502: STATS["502"] += 1
        if e.code >= 500: STATS["5xx"] += 1
        try:
            return e.code, json.loads(b)
        except ValueError:
            return e.code, b.decode(errors="replace")


def pkce_login(user, password=PW):
    """The Workspace UI sign-in: authorization code + PKCE S256 with client dxos-portal, redirect to the UI origin."""
    jar = __import__("http.cookiejar").cookiejar.CookieJar()  # module name is shadowed by http() above
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), NoRedirect)
    disc = json.loads(urllib.request.urlopen(f"{KC}/realms/dxos/.well-known/openid-configuration", timeout=10).read())
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    redirect = UI + "/"
    q = urllib.parse.urlencode({"client_id": "dxos-portal", "redirect_uri": redirect, "response_type": "code",
                                "scope": "openid profile email", "state": state, "code_challenge": challenge,
                                "code_challenge_method": "S256"})
    page = op.open(disc["authorization_endpoint"] + "?" + q, timeout=15).read().decode()
    for c in jar:
        c.secure = False  # browsers send Secure cookies to http://localhost (a secure context); urllib does not
    action = html.unescape(re.search(r'<form[^>]*id="kc-form-login"[^>]*action="([^"]+)"', page).group(1))
    try:
        op.open(urllib.request.Request(action, urllib.parse.urlencode({"username": user, "password": password, "credentialId": ""}).encode()), timeout=15)
        raise AssertionError("login did not redirect")
    except urllib.error.HTTPError as e:
        assert e.code in (302, 303), (user, e.code)
        loc = e.headers["Location"]
    assert loc.startswith(redirect), loc
    qs = urllib.parse.parse_qs(urllib.parse.urlsplit(loc).query)
    assert qs["state"][0] == state
    s, b = http(disc["token_endpoint"], {"grant_type": "authorization_code", "code": qs["code"][0], "redirect_uri": redirect,
                                         "client_id": "dxos-portal", "code_verifier": verifier}, form=True, headers={"Origin": UI})
    assert s == 200, (s, b)
    return b


_tok = {}
def tok(user):
    t = _tok.get(user)
    if t and t["exp"] > time.time() + 30:
        return t["access_token"]
    if t and t.get("refresh_token"):
        s, b = http(f"{KC}/realms/dxos/protocol/openid-connect/token", {"grant_type": "refresh_token", "client_id": "dxos-portal",
                    "refresh_token": t["refresh_token"]}, form=True, headers={"Origin": UI})
        if s != 200:
            b = pkce_login(user)
    else:
        b = pkce_login(user)
    b["exp"] = time.time() + b["expires_in"]
    _tok[user] = b
    return b["access_token"]


BENCH_CLIENT = "dxos-bench-direct"


def direct_tokens(users):
    """Access tokens from a temporary public client with direct grants (as seed-demo.py with_demo_client), deleted afterwards."""
    def admin():
        s, b = http(f"{KC}/realms/master/protocol/openid-connect/token", {"grant_type": "password", "client_id": "admin-cli",
                    "username": ENV.get("KEYCLOAK_ADMIN", "admin"), "password": ENV.get("KEYCLOAK_ADMIN_PASSWORD", "admin")}, form=True)
        assert s == 200, f"Keycloak admin sign-in failed ({s})"
        return b["access_token"]
    clients = f"{KC}/admin/realms/dxos/clients"
    s, _ = http(clients, {"clientId": BENCH_CLIENT, "publicClient": True, "directAccessGrantsEnabled": True, "standardFlowEnabled": False,
                          # tokens outlive a ramp or fault run (realm default: 300 s); only this temporary client's tokens
                          "attributes": {"access.token.lifespan": "3600"},
                          "protocolMappers": [{"name": "dxos-runtime-audience", "protocol": "openid-connect", "protocolMapper": "oidc-audience-mapper",
                                               "config": {"included.custom.audience": "dxos-runtime", "access.token.claim": "true"}}]}, admin())
    assert s in (201, 409), f"temporary client not created ({s})"
    try:
        out = {}
        for u in users:
            s, b = http(f"{KC}/realms/dxos/protocol/openid-connect/token", {"grant_type": "password", "client_id": BENCH_CLIENT,
                        "username": u, "password": PW, "scope": "openid"}, form=True)
            assert s == 200, f"direct grant for {u} failed ({s})"
            out[u] = b["access_token"]
        return out
    finally:
        _, found = http(f"{clients}?clientId={BENCH_CLIENT}", token=admin())
        for c in found or []:
            http(f"{clients}/{c['id']}", token=admin(), method="DELETE")


def gql(user, role, query, variables=None):
    s, b = http(f"{BASE}/v1/graphql", {"query": query, "variables": variables or {}}, tok(user), headers={"X-Hasura-Role": role})
    return b


def cmd(user, role, app, name, entity_id, version, payload=None):
    return http(f"{BASE}/api/cap/process/commands/{app}/{name}", {"entity_id": entity_id, "expected_version": version,
                "payload": payload or {}}, tok(user), headers={"X-Hasura-Role": role, "Idempotency-Key": str(uuid.uuid4())})


def upload(user, role, app, filename, content, ctype="application/pdf", path="files/upload"):
    bnd = uuid.uuid4().hex
    body = (f"--{bnd}\r\nContent-Disposition: form-data; name=\"app_id\"\r\n\r\n{app}\r\n"
            f"--{bnd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\nContent-Type: {ctype}\r\n\r\n").encode() \
        + content + f"\r\n--{bnd}--\r\n".encode()
    return http(f"{BASE}/api/cap/process/{path}", raw=body, token=tok(user),
                headers={"X-Hasura-Role": role, "Content-Type": "multipart/form-data; boundary=" + bnd}, timeout=60)


def wait_clean(user, role, fid, secs=180):
    end = time.time() + secs
    while time.time() < end:
        d = gql(user, role, "query($id: uuid!){ core_files(where:{id:{_eq:$id}}){ scan_status } }", {"id": fid})
        r = ((d or {}).get("data") or {}).get("core_files") or [{}]
        st = r[0].get("scan_status") if r else None
        if st in ("CLEAN", "INFECTED", "FAILED"):
            return st
        time.sleep(1)
    return st


def pdf(text):
    t = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = "BT /F1 11 Tf 50 780 Td 14 TL " + " ".join(f"({l}) '" for l in t.split("\n")) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = b"%PDF-1.4\n"; offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    x = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()
    return out


def ai(user, role, method, path, body=None, headers=None, timeout=240):
    h = {"X-Hasura-Role": role} if role else {}
    h.update(headers or {})
    return http(f"{BASE}/api/cap/ai{path}", body, tok(user), method=method, headers=h, timeout=timeout)


def library_doc(user, filename, content, ctype="application/pdf"):
    s, b = upload(user, LIB, "personal_library", filename, content, ctype=ctype, path="files/private/upload")
    if s != 200:
        return ("upload", s, b)
    fid = b["file_id"]
    st = wait_clean(user, LIB, fid)
    if st != "CLEAN":
        return ("scan", st, fid)
    s, b = ai(user, LIB, "POST", "/documents", {"file_id": fid})
    return ("register", s, b, fid)


def container(service):
    return f"{PROJECT}-{service}-1"


def psql(sql, db=None):
    """Run SQL as the database owner in the stack's PostgreSQL container; rows as 'a|b' lines."""
    target = '"$POSTGRES_DB"' if db is None else db
    r = subprocess.run(["docker", "exec", "-i", container("postgres"), "sh", "-c",
                        f'psql -U "$POSTGRES_USER" -d {target} -v ON_ERROR_STOP=1 -qtAF"|"'],
                       input=sql, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"psql failed: {r.stderr.strip()[-500:]}")
    return r.stdout.strip()


def ops(n=10):
    return psql(f"SELECT purpose,state,to_char(created_at,'HH24:MI:SS'),round(extract(epoch from finished_at-created_at)::numeric,1) "
                f"FROM cap_ai.model_operations ORDER BY created_at DESC LIMIT {n}")


def scan_status(user, role, fid):
    d = gql(user, role, "query($id: uuid!){ core_files(where:{id:{_eq:$id}}){ scan_status } }", {"id": fid})
    r = ((d or {}).get("data") or {}).get("core_files") or []
    return r[0].get("scan_status") if r else None
