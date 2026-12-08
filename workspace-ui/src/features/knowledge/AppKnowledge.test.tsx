// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
// @vitest-environment jsdom
import {afterEach,expect,it,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {StrictMode} from 'react';
import {AppKnowledge} from './AppKnowledge';
const props={userID:'An',token:'token-an',appID:'hr',role:'role_hr',contextKey:'hr'};
const json=(value:unknown)=>new Response(JSON.stringify(value),{headers:{'Content-Type':'application/json'}});
afterEach(()=>{cleanup();vi.useRealTimers();vi.unstubAllGlobals()});
it('shows indexing and failed candidate independently of app readiness',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>json({sources:[{title:'policy',document_id:'d',revision:4,status:'INDEXING',readable:true,manageable:false,active_version_available:true},{title:'scan',document_id:'f',revision:1,status:'FAILED',readable:true,manageable:false,active_version_available:false}]})));
 render(<AppKnowledge {...props}/>);await screen.findByText('Đang đánh chỉ mục');expect(screen.getByText('Đánh chỉ mục thất bại')).toBeTruthy();expect(screen.getByText(/phiên bản đã duyệt trước đó/i)).toBeTruthy();expect(screen.queryByText('Knowledge Sẵn sàng')).toBeNull();
});
it('manager can grant without receiving READ excerpts',async()=>{
 let granted=false;
 vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL,init?:RequestInit)=>{
  const url=String(input);if(url.endsWith('/grants')&&init?.method==='POST'){granted=true;expect(init.headers).toMatchObject({'If-Match':'"4"'});return new Response(null,{status:204})}
  if(url.includes('/grant-management'))return json({document_id:'d',revision:4,authorization_generation:2,ceiling:{mode:'RESTRICTED',allowedRoles:['role_hr']},grants:[]});
  return json({sources:[{title:'payroll',document_id:'d',revision:4,access:{mode:'RESTRICTED',allowedRoles:['role_hr']},status:'READY',readable:false,manageable:true,active_version_available:false}]});
 }));
 render(<AppKnowledge {...props} role="role_hr_manager"/>);fireEvent.click(await screen.findByRole('button',{name:'Quản lý quyền đọc Tài liệu hạn chế 1'}));fireEvent.change(await screen.findByLabelText('Mã người dùng'),{target:{value:'binh-id'}});fireEvent.click(screen.getByRole('button',{name:'Cấp quyền đọc'}));await waitFor(()=>expect(granted).toBe(true));expect(screen.queryByText('payroll')).toBeNull();expect(screen.queryByText(/Tài liệu d\b/)).toBeNull();expect(screen.queryByText('restricted payroll excerpt')).toBeNull();expect(screen.queryByRole('button',{name:'Xem trích dẫn'})).toBeNull();
});
it('role switch discards stale search and grant state',async()=>{
 let finish:((response:Response)=>void)|undefined;
 vi.stubGlobal('fetch',vi.fn((input:RequestInfo|URL)=>String(input).endsWith('/search')?new Promise<Response>(resolve=>{finish=resolve}):Promise.resolve(json({sources:[]}))));
 const view=render(<AppKnowledge {...props}/>);fireEvent.change(screen.getByLabelText('Tìm trong tài liệu của ứng dụng'),{target:{value:'payroll'}});await clickReady('Tìm trong ứng dụng');await waitFor(()=>expect(finish).toBeDefined());view.rerender(<AppKnowledge {...props} role="role_other" contextKey="other"/>);finish!(json({status:'LEXICAL',results:[{snippet:'restricted payroll excerpt'}],warnings:[]}));await new Promise(r=>setTimeout(r,0));expect(screen.queryByText('restricted payroll excerpt')).toBeNull();expect(screen.queryByLabelText('Mã người dùng')).toBeNull();
});
it('shows a grounded answer and protected citations, then clears it on role change',async()=>{
 vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL)=>String(input).endsWith('/answers')?json({status:'ANSWERED',answer:'Director approval is required.',results:[],citations:[{document_id:'d',version_id:'v',chunk_id:'c',title:'Policy',snippet:'Director approval',positions:[],section_path:[],element_ids:[],warnings:[],url:'/protected'}]}):json({sources:[]})));
 const view=render(<AppKnowledge {...props}/>);fireEvent.change(screen.getByLabelText('Tìm trong tài liệu của ứng dụng'),{target:{value:'Who approves?'}});await clickReady('Hỏi ứng dụng');await screen.findByText('Director approval is required.');expect(screen.getByRole('button',{name:'Xem trích dẫn 1'})).toBeTruthy();view.rerender(<AppKnowledge {...props} role="role_other" contextKey="other"/>);await waitFor(()=>expect(screen.queryByText('Director approval is required.')).toBeNull());
});
it('explains search-only answers without inventing generated text',async()=>{
 vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL)=>String(input).endsWith('/answers')?json({status:'SEARCH_ONLY',answer:null,reason:'POLICY_BLOCKED',results:[],citations:[]}):json({sources:[]})));
 render(<AppKnowledge {...props}/>);fireEvent.change(screen.getByLabelText('Tìm trong tài liệu của ứng dụng'),{target:{value:'Who approves?'}});await clickReady('Hỏi ứng dụng');await screen.findByText(/Chỉ tìm được nguồn.*không khả dụng/i);
});

it('keeps authorized results when the model call outcome is unconfirmed',async()=>{
 vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL)=>String(input).endsWith('/answers')?json({status:'SEARCH_ONLY',answer:null,reason:'MODEL_CALL_UNCERTAIN',results:[evidence],citations:[]}):json({sources:[source]})));
 render(<AppKnowledge {...props}/>);fireEvent.change(screen.getByLabelText('Tìm trong tài liệu của ứng dụng'),{target:{value:'Who approves?'}});await clickReady('Hỏi ứng dụng');
 await screen.findByText(/chưa xác nhận được kết quả gọi mô hình/i);
 expect(screen.getByText('Restricted excerpt')).toBeTruthy();
 expect(screen.queryByText('Protected answer')).toBeNull();
});
it('shows the unconfirmed model call for a 503 uncertainty error',async()=>{
 let requests=0;
 vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL)=>{
  if(String(input).endsWith('/answers')){requests++;return new Response(JSON.stringify({error:{code:'MODEL_CALL_UNCERTAIN',message:'Service Unavailable'}}),{status:503,headers:{'Content-Type':'application/json'}})}
  return json({sources:[source]});
 }));
 render(<AppKnowledge {...props}/>);fireEvent.change(screen.getByLabelText('Tìm trong tài liệu của ứng dụng'),{target:{value:'Who approves?'}});await clickReady('Hỏi ứng dụng');
 await screen.findByText(/chưa xác nhận được kết quả gọi mô hình/i);
 expect(requests).toBe(1);
});

it('loads sources and permits searching after Strict Mode replays effect setup', async () => {
 vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  if (init?.signal?.aborted) throw new DOMException('Context changed', 'AbortError');
  if (String(input).endsWith('/search')) {
   return json({status: 'LEXICAL', results: [], warnings: []});
  }
  return json({sources: [{title: 'policy', document_id:'d', revision:4, status: 'READY', readable: true,
   manageable: false, active_version_available: true}]});
 }));
 render(<StrictMode><AppKnowledge {...props} /></StrictMode>);
 await screen.findByText('policy');
 fireEvent.change(screen.getByLabelText('Tìm trong tài liệu của ứng dụng'), {target: {value: 'holiday'}});
 fireEvent.click(screen.getByRole('button', {name: 'Tìm trong ứng dụng'}));
 await screen.findByText('Không tìm thấy nguồn nào bạn được xem.');
});

async function clickReady(name: string) {
 const button = screen.getByRole('button', {name}) as HTMLButtonElement;
 await waitFor(() => expect(button.disabled).toBe(false));
 fireEvent.click(button);
}

const source = {
 title: 'policy', document_id: 'd', revision:4, access:{mode:'RESTRICTED',allowedRoles:['role_hr']}, status: 'READY', readable: true,
 manageable: true, active_version_available: true,
};
const evidence = {
 document_id: 'd', version_id: 'v', chunk_id: 'c', title: 'Protected evidence',
 snippet: 'Restricted excerpt', positions: [], section_path: [], element_ids: [], warnings: [],
 url: '/protected',
};
const answer = {status: 'ANSWERED', answer: 'Protected answer', results: [evidence], citations: [evidence]};
const grants = {
 document_id: 'd', revision: 4, authorization_generation: 2,
 ceiling: {mode: 'RESTRICTED', allowedRoles: ['role_hr']},
 grants: [{user_id: 'private-user', status: 'ACTIVE'}],
};

async function showProtectedKnowledge() {
 await act(async () => {});
 fireEvent.change(screen.getByLabelText('Tìm trong tài liệu của ứng dụng'), {target: {value: 'Who approves?'}});
 await act(async () => {
  fireEvent.click(screen.getByRole('button', {name: 'Hỏi ứng dụng'}));
  fireEvent.click(screen.getByRole('button', {name: 'Quản lý quyền đọc policy'}));
 });
 expect(screen.getByText('Protected answer')).toBeTruthy();
 expect(screen.getByText('Protected evidence')).toBeTruthy();
 expect(screen.getByText(/private-user: Đang hiệu lực/)).toBeTruthy();
}

function expectProtectedKnowledgeCleared() {
 expect(screen.queryByText('Protected answer')).toBeNull();
 expect(screen.queryByText('Protected evidence')).toBeNull();
 expect(screen.queryByRole('button', {name: 'Xem trích dẫn 1'})).toBeNull();
 expect(screen.queryByRole('dialog', {name: 'Trích dẫn được bảo vệ'})).toBeNull();
 expect(screen.queryByText(/private-user: Đang hiệu lực/)).toBeNull();
}

it.each([401, 403, 404, 409])('clears protected knowledge and aborts a pending citation after poll denial (%s)', async status => {
 vi.useFakeTimers();
 let denied = false;
 let finishCitation: (response: Response) => void = () => {};
 let citationSignal: AbortSignal | null | undefined;
 const unrelatedAction = vi.fn();
 vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
  const url = String(input);
  if (url.endsWith('/answers')) return Promise.resolve(json(answer));
  if (url.endsWith('/grant-management')) return Promise.resolve(json(grants));
  if (url.includes('/citations/')) {
   citationSignal = init?.signal;
   return new Promise<Response>(resolve => { finishCitation = resolve; });
  }
  return Promise.resolve(denied ? new Response(null, {status}) : json({sources: [source]}));
 });
 render(<><AppKnowledge {...props}/><button onClick={unrelatedAction}>Open Assistant</button></>);
 await showProtectedKnowledge();
 fireEvent.click(screen.getByRole('button', {name: 'Xem trích dẫn 1'}));
 expect(citationSignal?.aborted).toBe(false);

 denied = true;
 await act(async () => vi.advanceTimersByTimeAsync(2000));
 expectProtectedKnowledgeCleared();
 expect(citationSignal?.aborted).toBe(true);
 expect((screen.getByRole('button', {name: 'Hỏi ứng dụng'}) as HTMLButtonElement).disabled).toBe(true);
 expect(screen.queryByRole('button', {name: 'Quản lý quyền đọc policy'})).toBeNull();
 fireEvent.click(screen.getByRole('button', {name: 'Open Assistant'}));
 expect(unrelatedAction).toHaveBeenCalledOnce();

 denied = false;
 await act(async () => vi.advanceTimersByTimeAsync(2000));
 expect((screen.getByRole('button', {name: 'Hỏi ứng dụng'}) as HTMLButtonElement).disabled).toBe(false);
 await act(async () => finishCitation(json(evidence)));
 expectProtectedKnowledgeCleared();
 await act(async () => fireEvent.click(screen.getByRole('button', {name: 'Hỏi ứng dụng'})));
 expect(screen.getByText('Protected answer')).toBeTruthy();
});

it.each([
 ['readable', {...source, readable: false}],
 ['manageable', {...source, manageable: false}],
 ['removed', null],
 ['readiness', {...source, status: 'PENDING', active_version_available: false}],
])('reconciles prior protected content when a successful poll reports %s authority loss', async (_change, nextSource) => {
 vi.useFakeTimers();
 let downgraded = false;
 vi.stubGlobal('fetch', async (input: RequestInfo | URL) => {
  const url = String(input);
  if (url.endsWith('/answers')) return json(answer);
  if (url.endsWith('/grant-management')) return json(grants);
  if (url.includes('/citations/')) return json({...evidence, title: 'Protected preview'});
  return json({sources: downgraded ? (nextSource ? [nextSource] : []) : [source]});
 });
 render(<AppKnowledge {...props}/>);
 await showProtectedKnowledge();
 await act(async () => fireEvent.click(screen.getByRole('button', {name: 'Xem trích dẫn 1'})));
 expect(screen.getByRole('dialog', {name: 'Trích dẫn được bảo vệ'})).toBeTruthy();

 downgraded = true;
 await act(async () => vi.advanceTimersByTimeAsync(2000));

 expectProtectedKnowledgeCleared();
 expect((screen.getByRole('button', {name: 'Hỏi ứng dụng'}) as HTMLButtonElement).disabled).toBe(false);
 expect(Boolean(screen.queryByRole('button', {name: /^Quản lý quyền đọc/}))).toBe(Boolean(nextSource?.manageable));
});

it('keeps protected app actions disabled until the first source poll succeeds', async () => {
 vi.useFakeTimers();
 let healthy = false;
 vi.stubGlobal('fetch', async () => healthy ? json({sources: [source]}) : new Response(null, {status: 503}));
 render(<AppKnowledge {...props}/>);
 fireEvent.change(screen.getByLabelText('Tìm trong tài liệu của ứng dụng'), {target: {value: 'Who approves?'}});
 await act(async () => {});

 expect((screen.getByRole('button', {name: 'Hỏi ứng dụng'}) as HTMLButtonElement).disabled).toBe(true);
 healthy = true;
 await act(async () => vi.advanceTimersByTimeAsync(2000));
 expect((screen.getByRole('button', {name: 'Hỏi ứng dụng'}) as HTMLButtonElement).disabled).toBe(false);
});

it('shows a model wait and hides retry when it is unauthorized', async () => {
 vi.stubGlobal('fetch', vi.fn(async () => json({sources: [{
  ...source, status: 'PENDING', active_version_available: false, can_retry: false,
  error_code: 'MODEL_UNAVAILABLE', total_chunks: null, embedded_chunks: 0,
 }]})));
 render(<AppKnowledge {...props}/>);
 await screen.findByText('Đang chờ mô hình embedding');
 expect(screen.queryByText('Sẵn sàng')).toBeNull();
 expect(screen.queryByRole('button', {name: /Thử lại/})).toBeNull();
 expect(screen.queryByText(/đoạn đã có vector/)).toBeNull();
});

it('uploads a clean document into an empty application library with an explicit ACL', async () => {
 const requests: string[] = [];
 vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  const path = String(input);
  if (path.includes('/app-knowledge')) {
   return json({sources: [], can_upload: true, allowed_roles: ['role_hr']});
  }
  requests.push(path);
  if (path.endsWith('/knowledge/upload')) {
   expect((init?.body as FormData).get('app_id')).toBe('hr');
   expect(((init?.body as FormData).get('file') as File).name).toBe('policy.md');
   return json({file_id: 'f', scan_status: 'QUARANTINED'});
  }
  if (path.endsWith('/knowledge/f/status')) return json({file_id: 'f', scan_status: 'CLEAN'});
  expect(JSON.parse(String(init?.body))).toEqual({
   file_id: 'f', parser_profile: 'standard-text-v1',
   access: {mode: 'RESTRICTED', allowedRoles: ['role_hr']},
  });
  return json({document_id: 'd', version_id: 'v', job_id: 'j', status: 'PENDING', revision: 1});
 }));
 render(<AppKnowledge {...props} />);
 fireEvent.change(await screen.findByLabelText('Tệp tài liệu'), {
  target: {files: [new File(['# Policy'], 'policy.md')]},
 });
 fireEvent.change(screen.getByLabelText('Chế độ đọc'), {target: {value: 'RESTRICTED'}});
 fireEvent.click(screen.getByRole('checkbox', {name: 'role_hr'}));
 fireEvent.click(screen.getByRole('button', {name: 'Tải tài liệu lên'}));
 await screen.findByText('Đã đưa tài liệu vào hàng chờ.');
 expect(requests).toEqual([
  '/api/cap/process/files/knowledge/upload',
  '/api/cap/process/files/knowledge/f/status',
  '/api/cap/ai/documents',
 ]);
});

it('stops an infected upload before registration', async () => {
 const fetch = vi.fn(async (input: RequestInfo | URL) => {
  const path = String(input);
  if (path.includes('/app-knowledge')) {
   return json({sources: [], can_upload: true, allowed_roles: ['role_hr']});
  }
  if (path.endsWith('/knowledge/upload')) return json({file_id: 'f', scan_status: 'QUARANTINED'});
  return json({file_id: 'f', scan_status: 'INFECTED'});
 });
 vi.stubGlobal('fetch', fetch);
 render(<AppKnowledge {...props} />);
 fireEvent.change(await screen.findByLabelText('Tệp tài liệu'), {
  target: {files: [new File(['# Policy'], 'policy.md')]},
 });
 fireEvent.click(screen.getByRole('checkbox', {name: 'role_hr'}));
 fireEvent.click(screen.getByRole('button', {name: 'Tải tài liệu lên'}));
 await screen.findByText(/phát hiện mã độc/);
 expect(fetch.mock.calls.some(([url]) => String(url).endsWith('/documents'))).toBe(false);
});

it('requires a new decision after a stale ACL revision', async () => {
 const updates: unknown[] = [];
 vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  if (String(input).endsWith('/access')) {
   updates.push(init?.headers);
   return new Response(null, {status: 409});
  }
  return json({sources: [source], allowed_roles: ['role_hr'], can_upload: false});
 }));
 render(<AppKnowledge {...props} />);
 expect(screen.queryByLabelText('Tệp tài liệu')).toBeNull();
 fireEvent.click(await screen.findByRole('button', {name: 'Sửa quyền đọc policy'}));
 fireEvent.change(screen.getByLabelText('Chế độ đọc'), {target: {value: 'ROLE'}});
 fireEvent.click(screen.getByRole('button', {name: 'Lưu quyền đọc'}));
 await screen.findByText(/Tài liệu vừa thay đổi/);
 expect(screen.queryByRole('dialog', {name: 'Sửa quyền đọc policy'})).toBeNull();
 expect(updates).toEqual([expect.objectContaining({'If-Match': '"4"'})]);
});

it('clears an answer when access to evidence on a different page is revoked', async () => {
 vi.useFakeTimers();
 let revoked = false;
 vi.stubGlobal('fetch', async (input: RequestInfo | URL) => {
  const url = String(input);
  if (url.endsWith('/answers')) return json(answer);
  if (url.includes('/citations/')) return revoked ? new Response(null, {status: 404}) : json(evidence);
  return json({sources: [{...source, document_id: 'different'}],
   next_cursor: revoked ? null : 'different'});
 });
 render(<AppKnowledge {...props}/>);
 await act(async () => {});
 fireEvent.change(screen.getByLabelText('Tìm trong tài liệu của ứng dụng'), {target: {value: 'Who approves?'}});
 await act(async () => fireEvent.click(screen.getByRole('button', {name: 'Hỏi ứng dụng'})));
 expect(screen.getByText('Protected answer')).toBeTruthy();
 revoked = true;
 await act(async () => vi.advanceTimersByTimeAsync(2000));
 expectProtectedKnowledgeCleared();
});
