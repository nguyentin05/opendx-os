// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.
//
// L sign-in apart: password sign-ins (the Workspace UI's authorization code +
// PKCE flow, client dxos-portal) and token refreshes against Keycloak, each
// with VUS looping users (default 5, one per demo user: concurrent sign-ins of one
// account fail, see the 2026-12-02 dry-run report) for DURATION seconds (closed model: the result is the
// completed operations per second). The password is read from /work/signin.json.
import http from 'k6/http';
import crypto from 'k6/crypto';
import encoding from 'k6/encoding';
import exec from 'k6/execution';
import { Counter, Trend } from 'k6/metrics';

const KC = __ENV.KC;
const UI = __ENV.ORIGIN;
const VUS = Number(__ENV.VUS || 5);
const DURATION = Number(__ENV.DURATION || 30);
const CFG = JSON.parse(open(`${__ENV.WORK}/signin.json`));
const USERS = ['an.nguyen', 'cuong.le', 'binh.tran', 'dung.pham', 'giang.vo'];

const signins = new Counter('signins_ok');
const refreshes = new Counter('refreshes_ok');
const signinFailures = new Counter('signin_failures');
const refreshFailures = new Counter('refresh_failures');
const signinMs = new Trend('signin_ms', true);
const refreshMs = new Trend('refresh_ms', true);

export const options = {
  summaryTrendStats: ['avg', 'min', 'med', 'p(95)', 'p(99)', 'max', 'count'],
  scenarios: {
    signin: { executor: 'constant-vus', vus: VUS, duration: `${DURATION}s`, exec: 'signin' },
    refresh: { executor: 'constant-vus', vus: VUS, duration: `${DURATION}s`, exec: 'refresh', startTime: `${DURATION + 5}s` },
  },
};

const TOKEN = `${KC}/realms/dxos/protocol/openid-connect/token`;

let warned = 0; // per VU
function fail(step, res) {
  if (warned < 3) {
    warned++;
    const body = String(res.body || '');
    const why = /(?:error|feedback)[^>]*>\s*(?:<[^>]+>\s*)*([^<\s][^<]{0,160})/i.exec(body);
    console.warn(`${step}: ${res.status} ${String(res.headers.Location || '').slice(0, 120)} ${why ? why[1].trim() : body.replace(/\s+/g, ' ').slice(0, 160)}`);
  }
  return null;
}

function login(user) {
  // A fresh cookie jar per sign-in: with the previous SSO session Keycloak would skip the password form.
  const jar = new http.CookieJar();
  const verifier = encoding.b64encode(crypto.randomBytes(48), 'rawurl');
  const challenge = encoding.b64encode(crypto.sha256(verifier, 'binary'), 'rawurl');
  const redirect = `${UI}/`;
  const q = `client_id=dxos-portal&redirect_uri=${encodeURIComponent(redirect)}&response_type=code&scope=openid%20profile%20email` +
            `&state=s${exec.vu.idInTest}&code_challenge=${challenge}&code_challenge_method=S256`;
  const page = http.get(`${KC}/realms/dxos/protocol/openid-connect/auth?${q}`, { redirects: 0, jar, tags: { name: 'auth page' } });
  const m = /<form[^>]*id="kc-form-login"[^>]*action="([^"]+)"/.exec(page.body || '');
  if (!m) return fail('auth page', page);
  // Keycloak's cookies are Secure; send them back by hand over plain-HTTP localhost.
  const cookie = Object.entries(page.cookies).map(([k, v]) => `${k}=${v[0].value}`).join('; ');
  const action = m[1].replace(/&amp;/g, '&');
  const post = http.post(action, { username: user, password: CFG.password, credentialId: '' },
                         { redirects: 0, jar: new http.CookieJar(), headers: { Cookie: cookie }, tags: { name: 'auth post' } });
  const loc = post.headers.Location || '';
  const code = /[?&]code=([^&]+)/.exec(loc);
  if (!code) return fail('auth post', post);
  const tok = http.post(TOKEN, { grant_type: 'authorization_code', code: decodeURIComponent(code[1]), redirect_uri: redirect,
                                 client_id: 'dxos-portal', code_verifier: verifier }, { jar, headers: { Origin: UI }, tags: { name: 'token code' } });
  return tok.status === 200 ? tok.json() : fail('token code', tok);
}

export function signin() {
  const t = Date.now();
  const ok = login(USERS[exec.vu.idInTest % USERS.length]);
  if (ok) { signins.add(1); signinMs.add(Date.now() - t); } else { signinFailures.add(1); }
}

let rt = null;
export function refresh() {
  if (!rt) {
    const b = login(USERS[exec.vu.idInTest % USERS.length]);
    if (!b) { refreshFailures.add(1); return; }
    rt = b.refresh_token;
  }
  const t = Date.now();
  const res = http.post(TOKEN, { grant_type: 'refresh_token', client_id: 'dxos-portal', refresh_token: rt },
                        { headers: { Origin: UI }, tags: { name: 'token refresh' } });
  if (res.status === 200) { rt = res.json().refresh_token; refreshes.add(1); refreshMs.add(Date.now() - t); }
  else { refreshFailures.add(1); rt = null; }
}

export function handleSummary(data) {
  return { [`${__ENV.WORK}/signin-summary.json`]: JSON.stringify(data) };
}
