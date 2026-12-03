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
// L workload (benchmarks.md, L): per iteration a requester creates a request,
// the department manager lists open requests, the requester runs the next
// command (submit), reads the record history and lists their own requests.
// Two scenarios, both ramping-arrival-rate: "warmup" (ramp to RATE over
// WARMUP seconds) and "measure" (RATE for MEASURE seconds). Only "measure"
// counts. Tokens are read from /work/tokens.json (fetched before the run);
// nobody signs in inside the loop. Quote files come from a pre-seeded pool of
// CLEAN rows (see l.py): file id = <prefix>0000000-0000-4000-8000-<hex index>.
import http from 'k6/http';
import exec from 'k6/execution';
import { Counter, Trend } from 'k6/metrics';

const GW = __ENV.GW;
const ORIGIN = __ENV.ORIGIN;
const RATE = Number(__ENV.RATE);
const WARMUP = Number(__ENV.WARMUP || 60);
const MEASURE = Number(__ENV.MEASURE || 120);
const MARKER = __ENV.MARKER;
const OFFSET = 500000; // file index offset of the measure scenario
const TOKENS = JSON.parse(open(`${__ENV.WORK}/tokens.json`));
const PAIRS = [['an.nguyen', 'cuong.le', 'a'], ['binh.tran', 'dung.pham', 'b']];
const REQ = 'role_procurement_requester';
const MGR = 'role_procurement_manager';

const s502 = new Counter('status_502');
const s5xx = new Counter('status_5xx');
const failed = new Counter('failed_requests');
const okCommands = new Counter('ok_commands');
const iterTime = new Trend('iteration_ms', true);

// STAGES="4:60,8:60,..." replaces both scenarios with one "ramp" scenario that
// holds each rate for its seconds; every metric carries the tag step=<index>.
const STAGES = (__ENV.STAGES || '').split(',').filter(Boolean).map((x) => x.split(':').map(Number));
const TOP = STAGES.length ? Math.max(...STAGES.map((x) => x[0])) : RATE;
const BOUNDS = STAGES.reduce((acc, x) => acc.concat([(acc.length ? acc[acc.length - 1] : 0) + x[1]]), []);
const okAll = new Counter('ok_commands_all');

const preVUs = Math.max(10, Math.ceil(TOP * 2));
const perScenario = {
  'http_req_duration{scenario:measure}': ['p(95)<500'],
  'http_req_failed{scenario:measure}': ['rate<0.01'],
  // always true: they only make k6 report these per scenario
  'http_reqs{scenario:measure}': ['count>=0'],
  'iterations{scenario:measure}': ['count>=0'],
  'dropped_iterations{scenario:measure}': ['count>=0'],
  'status_502{scenario:measure}': ['count>=0'],
  'status_5xx{scenario:measure}': ['count>=0'],
  'failed_requests{scenario:measure}': ['count>=0'],
  'iteration_ms{scenario:measure}': ['max>=0'],
};
const perStep = {};
STAGES.forEach((_, i) => {
  for (const m of ['http_req_duration', 'http_req_failed', 'http_reqs', 'iterations', 'status_5xx']) {
    perStep[`${m}{step:${i}}`] = [m === 'http_req_failed' ? 'rate>=0' : m === 'http_req_duration' ? 'max>=0' : 'count>=0'];
  }
  // Stop the ramp well past the service level (p95 >= 500 ms or errors >= 1% fails a step), so the backlog stays small.
  perStep[`http_req_duration{step:${i}}`].push({ threshold: 'p(95)<2000', abortOnFail: true, delayAbortEval: '20s' });
  perStep[`http_req_failed{step:${i}}`].push({ threshold: 'rate<0.05', abortOnFail: true, delayAbortEval: '20s' });
});
export const options = {
  discardResponseBodies: false,
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max', 'count'],
  scenarios: STAGES.length ? {
    ramp: { executor: 'ramping-arrival-rate', startRate: STAGES[0][0], timeUnit: '1s', preAllocatedVUs: preVUs, maxVUs: preVUs * 4,
            stages: STAGES.flatMap(([r, d]) => [{ target: r, duration: '3s' }, { target: r, duration: `${d - 3}s` }]) },
  } : {
    warmup: { executor: 'ramping-arrival-rate', startRate: 1, timeUnit: '1s', preAllocatedVUs: preVUs, maxVUs: preVUs * 4,
              stages: [{ target: RATE, duration: `${Math.round(WARMUP / 2)}s` }, { target: RATE, duration: `${WARMUP - Math.round(WARMUP / 2)}s` }] },
    measure: { executor: 'ramping-arrival-rate', startRate: RATE, timeUnit: '1s', preAllocatedVUs: preVUs, maxVUs: preVUs * 4,
               startTime: `${WARMUP}s`, stages: [{ target: RATE, duration: `${MEASURE}s` }] },
  },
  thresholds: STAGES.length ? perStep : perScenario,
};

function hdr(user, role, extra) {
  return { headers: Object.assign({ Authorization: `Bearer ${TOKENS[user]}`, 'X-Hasura-Role': role,
                                    'Content-Type': 'application/json', Origin: ORIGIN }, extra || {}) };
}

let warned = 0; // per VU
function check(res, name) {
  let bad = res.status < 200 || res.status >= 300;
  if (!bad && name.startsWith('gql')) {
    try { bad = !!JSON.parse(res.body).errors; } catch (e) { bad = true; }
  }
  if (res.status === 502) s502.add(1);
  if (res.status >= 500) s5xx.add(1);
  if (bad) {
    failed.add(1, { name });
    if (warned < 5) { warned++; console.warn(`${name}: ${res.status} ${String(res.body).slice(0, 200)}`); }
  }
  return !bad;
}

function uuid4() {
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
  });
}

export default function () {
  const t0 = Date.now();
  const scen = exec.scenario;
  if (STAGES.length) {
    const t = (Date.now() - scen.startTime) / 1000;
    let i = BOUNDS.findIndex((b) => t < b);
    exec.vu.metrics.tags.step = String(i < 0 ? STAGES.length - 1 : i);
  }
  const index = scen.iterationInTest + (scen.name === 'measure' ? OFFSET : 0);
  const [requester, manager, prefix] = PAIRS[index % 2];
  const fileId = `${prefix}0000000-0000-4000-8000-${index.toString(16).padStart(12, '0')}`;
  const gql = (user, role, query, variables, name) =>
    http.post(`${GW}/v1/graphql`, JSON.stringify({ query, variables: variables || {} }), Object.assign(hdr(user, role), { tags: { name } }));

  let res = gql(requester, REQ, 'mutation($o: domain_procurement_requests_insert_input!){ insert_domain_procurement_requests_one(object:$o){ id version } }',
    { o: { vendor_name: MARKER, item_description: `L ${index}`, quoted_amount: 1000, quote_file_id: fileId } }, 'gql create');
  if (!check(res, 'gql create')) return;
  const row = JSON.parse(res.body).data.insert_domain_procurement_requests_one;

  check(gql(manager, MGR, 'query { domain_procurement_requests(where: {status: {_eq: "SUBMITTED"}}, order_by: {created_at: desc}, limit: 20) { id vendor_name status version } }',
    null, 'gql list open'), 'gql list open');

  res = http.post(`${GW}/api/cap/process/commands/procurement/submit`, JSON.stringify({ entity_id: row.id, expected_version: row.version, payload: {} }),
    Object.assign(hdr(requester, REQ, { 'Idempotency-Key': uuid4() }), { tags: { name: 'command submit' } }));
  if (check(res, 'command submit')) {
    okAll.add(1);
    if (scen.name === 'measure') okCommands.add(1);
  }

  check(http.get(`${GW}/api/cap/process/records/procurement/domain.procurement_requests/${row.id}/history`,
    Object.assign(hdr(requester, REQ), { tags: { name: 'history' } })), 'history');

  check(gql(requester, REQ, 'query { domain_procurement_requests(order_by: {created_at: desc}, limit: 20) { id status version } }',
    null, 'gql own list'), 'gql own list');
  iterTime.add(Date.now() - t0);
}

export function handleSummary(data) {
  return { [`${__ENV.WORK}/summary.json`]: JSON.stringify(data) };
}
