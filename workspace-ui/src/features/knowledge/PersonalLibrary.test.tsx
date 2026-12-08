// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { PersonalLibrary } from './PersonalLibrary';
import { KnowledgeClient } from './client';
const props={userID:'A',token:'token-A',appID:'library',role:'role_library_user',contextKey:'app-A'};
afterEach(()=>{cleanup();vi.useRealTimers();vi.unstubAllGlobals()});
const json=(value:unknown,status=200)=>new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});
describe('PersonalLibrary',()=>{
 it('owner flow needs CLEAN, queues and searches without a model setup',async()=>{let clean=false;const calls:string[]=[];vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL,init?:RequestInit)=>{const url=String(input);calls.push(url);if(url.includes('private/upload'))return json({file_id:'file-A'});if(url==='/v1/graphql'){clean=true;return json({data:{core_files_by_pk:{scan_status:'CLEAN'}}})}if(url.includes('/citations/'))return json({document_id:'d',version_id:'v',chunk_id:'c',title:'Protected policy',snippet:'Verified Director citation',section_path:['Policy'],positions:[],warnings:[]});if(url.endsWith('/search'))return json({status:'LEXICAL',results:[{document_id:'d',version_id:'v',chunk_id:'c',title:'Policy',snippet:'Director approval',element_ids:['e'],positions:[],section_path:['Policy'],warnings:[],url:'/api/cap/ai/documents/d/citations/c?version_id=v'}],warnings:[]});if(url.endsWith('/documents')&&init?.method==='POST'){expect(clean).toBe(true);return json({document_id:'d',version_id:'v',job_id:'j',revision:1,status:'QUEUED'},202)}return json({documents:[]})}));render(<PersonalLibrary {...props}/>);fireEvent.change(screen.getByLabelText('Tải tài liệu lên'),{target:{files:[new File(['# policy'],'policy.md',{type:'text/markdown'})]}});await screen.findByText(/QUEUED/);fireEvent.change(screen.getByLabelText('Tìm trong tài liệu của bạn'),{target:{value:'Director'}});fireEvent.click(screen.getByRole('button',{name:'Tìm'}));await screen.findByText('Director approval');fireEvent.click(screen.getByRole('button',{name:'Xem trích dẫn'}));await screen.findByRole('dialog',{name:'Trích dẫn được bảo vệ'});expect(screen.getByText('Verified Director citation')).toBeTruthy();expect(screen.queryByLabelText(/API key/i)).toBeNull();expect(calls.some(x=>/embed|generate|provider/.test(x))).toBe(false)});
 it('context switch discards stale A result even when transport ignores cancellation',async()=>{let finish:((r:Response)=>void)|undefined;vi.stubGlobal('fetch',vi.fn((input:RequestInfo|URL)=>String(input).endsWith('/search')?new Promise<Response>(r=>{finish=r}):Promise.resolve(json({documents:[]}))));const view=render(<PersonalLibrary {...props}/>);fireEvent.change(screen.getByLabelText('Tìm trong tài liệu của bạn'),{target:{value:'private'}});fireEvent.click(screen.getByRole('button',{name:'Tìm'}));await waitFor(()=>expect(finish).toBeDefined());view.rerender(<PersonalLibrary {...props} userID="B" token="token-B" contextKey="app-B"/>);finish!(json({status:'LEXICAL',results:[{snippet:'A private excerpt'}],warnings:[]}));await new Promise(r=>setTimeout(r,0));expect(screen.queryByText('A private excerpt')).toBeNull()});
 it('dirty source cannot register',async()=>{let registered=false;vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL,init?:RequestInit)=>{const u=String(input);if(u.includes('private/upload'))return json({file_id:'dirty'});if(u==='/v1/graphql')return json({data:{core_files_by_pk:{scan_status:'INFECTED'}}});if(init?.method==='POST'&&u.endsWith('/documents'))registered=true;return json({documents:[]})}));const client=new KnowledgeClient({token:'token',role:'role_library_user',appID:'library',signal:new AbortController().signal});await expect(client.waitClean('dirty')).rejects.toThrow();expect(registered).toBe(false)});
});

it('keeps all 21 documents manageable across pagination, refresh and context reset',async()=>{
 const docs=Array.from({length:21},(_,i)=>({document_id:'d'+i,title:'Document '+i,revision:1,warnings:[],active_version_status:'READY'}));
 let secondPageCalls=0;
 vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL)=>{const next=String(input).includes('cursor=page2');if(next)secondPageCalls++;return json(next?{documents:docs.slice(20)}:{documents:docs.slice(0,20),next_cursor:'page2'})}));
 const view=render(<PersonalLibrary {...props}/>);
 await screen.findByText('Document 0');
 expect(screen.queryByText('Document 20')).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Tải thêm tài liệu'}));
 await screen.findByText('Document 20');
 expect(screen.getByRole('button',{name:'Xoá Document 20'})).toBeTruthy();
 await waitFor(()=>expect(secondPageCalls).toBeGreaterThan(1),{timeout:4000});
 expect(screen.getByText('Document 20')).toBeTruthy();
 view.rerender(<PersonalLibrary {...props} userID="B" token="token-B" contextKey="app-B"/>);
 expect(screen.queryByText('Document 20')).toBeNull();
});

it('shows compatible progress and confirms an uncertain retry', async () => {
 const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
 const writes = vi.fn();
 vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  if (String(input).endsWith('/retry')) {
   writes(init);
   return new Response(null, {status: 204});
  }
  return json({documents: [{
   document_id: 'd', title: 'Safety', revision: 7, desired_version_status: 'FAILED',
   active_version_available: false, error_code: 'MODEL_CALL_UNCERTAIN',
   total_chunks: 9, embedded_chunks: 8, can_retry: true, warnings: [],
  }]});
 }));
 try {
  render(<PersonalLibrary {...props}/>);
  await screen.findByRole('button', {name: 'Thử lại Safety'});
  expect(screen.queryByText(/vector/)).toBeNull();
  const button = screen.getByRole('button', {name: 'Thử lại Safety'});
  fireEvent.click(button);
  expect(writes).not.toHaveBeenCalled();
  fireEvent.click(button);
  await waitFor(() => expect(writes).toHaveBeenCalledWith(expect.objectContaining({
   method: 'POST', headers: expect.objectContaining({'If-Match': '"7"'}),
   body: JSON.stringify({accept_uncertain: true}),
  })));
  expect(confirm).toHaveBeenCalledWith(expect.stringMatching(/chi phí/));
 } finally {
  confirm.mockRestore();
 }
});

it('clears off-page search evidence when its citation loses readiness', async () => {
 vi.useFakeTimers();
 let ready = true;
 const hit = {
  document_id: 'off-page', version_id: 'v', chunk_id: 'c', title: 'Safety',
  snippet: 'Outside loaded pages', warnings: [], section_path: [], positions: [],
 };
 vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
  const path = String(input);
  if (path.endsWith('/search')) return json({results: [hit], warnings: []});
  if (path.includes('/citations/')) return ready ? json(hit) : new Response(null, {status: 404});
  return json({documents: [{document_id: 'page-1', title: 'First page', revision: 1,
   active_version_available: true}], next_cursor: 'next'});
 }));
 render(<PersonalLibrary {...props}/>);
 await act(async () => {});
 fireEvent.change(screen.getByLabelText('Tìm trong tài liệu của bạn'), {target: {value: 'Safety'}});
 await act(async () => fireEvent.click(screen.getByRole('button', {name: 'Tìm'})));
 expect(screen.getByText('Outside loaded pages')).toBeTruthy();
 ready = false;
 await act(async () => vi.advanceTimersByTimeAsync(2500));
 expect(screen.queryByText('Outside loaded pages')).toBeNull();
 expect(screen.getByText('First page')).toBeTruthy();
});

it.each([
 ['upload', 415, {code: 'UNSUPPORTED_FORMAT', message: 'Refused', accepted: ['application/pdf', 'text/markdown']}, /Thư viện chỉ nhận tệp PDF và Markdown/],
 ['register', 422, {code: 'FILE_INFECTED', message: 'Refused'}, /quét virus phát hiện mã độc/],
 ['register', 422, {code: 'FILE_NOT_SCANNED', message: 'Refused'}, /chưa quét xong/],
])('shows why the library refused the %s (%i %o)', async (step, status, error, message) => {
 vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  const url = String(input);
  if (url.includes('private/upload')) return step === 'upload' ? json({error}, status) : json({file_id: 'f'});
  if (url === '/v1/graphql') return json({data: {core_files_by_pk: {scan_status: 'CLEAN'}}});
  if (url.endsWith('/documents') && init?.method === 'POST') return json({error}, status);
  return json({documents: []});
 }));
 render(<PersonalLibrary {...props}/>);
 fireEvent.change(screen.getByLabelText('Tải tài liệu lên'), {target: {files: [new File(['%PDF-'], 'report.pdf', {type: 'application/pdf'})]}});
 expect((await screen.findByText(message)).getAttribute('role')).toBe('status');
});

it('names the virus scan when the library file is infected', async () => {
 vi.stubGlobal('fetch', vi.fn(async () => json({data: {core_files_by_pk: {scan_status: 'INFECTED'}}})));
 const client = new KnowledgeClient({token: 'token', role: 'role_library_user', appID: 'library', signal: new AbortController().signal});
 await expect(client.waitClean('dirty')).rejects.toThrow(/quét virus phát hiện mã độc/);
});
