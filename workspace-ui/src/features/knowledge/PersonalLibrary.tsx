// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
import {useEffect,useRef,useState} from 'react';
import {KnowledgeClient,DocumentSummary,SearchHit,indexingStatus,uncertainRetryWarning} from './client';
interface Props {userID:string;token:string;appID:string;role:string;contextKey:string}
interface View {key:string;docs:DocumentSummary[];nextCursor?:string;hits:SearchHit[];query:string;message:string;citation?:SearchHit;busy:boolean}
interface Active {key:string;client:KnowledgeClient;abort:AbortController;pages:number;listSequence:number;evidenceSequence:number;docs:DocumentSummary[]}
const empty=(key:string):View=>({key,docs:[],hits:[],query:'',message:'Đang tải tài liệu…',busy:false});
export function PersonalLibrary(props:Props) {
 const key=JSON.stringify([props.userID,props.token,props.appID,props.role,props.contextKey]);
 const current=useRef(key);current.current=key;
 const active=useRef<Active>();
 const [state,setState]=useState<View>(()=>empty(key));
 const view=state.key===key?state:empty(key);
 const visible=useRef(view);visible.current=view;
 function checkOffPage(context:Active,hits:SearchHit[],docs:Map<string,DocumentSummary>) {
  return Promise.all(hits.map(async hit=>{
   const doc=docs.get(hit.document_id);
   if(doc)return doc.active_version_available ?? doc.active_version_status==='READY';
   try{await context.client.citation(hit);return true}catch{return false}
  }));
 }
 const update=(fn:(v:View)=>View)=>{if(current.current===key)setState(old=>fn(old.key===key?old:empty(key)))};
 // Refresh exactly the number of pages the user has requested, preserving their
 // loaded range. Each server request remains bounded to one page. A later list
 // request wins over a slower poll or upload refresh in the same context.
 async function refresh(context:Active,more=false) {
  const sequence=++context.listSequence;
  const desiredPages=context.pages+(more?1:0);
  let cursor='',count=0;
  const docs=new Map<string,DocumentSummary>();
  do {
   const page=await context.client.list(cursor);
   for(const doc of page.documents)docs.set(doc.document_id,doc);
   cursor=page.next_cursor??'';
   count++;
  } while(cursor&&count<desiredPages&&!context.abort.signal.aborted);
  if(current.current!==context.key||context.abort.signal.aborted||sequence!==context.listSequence)return;
  const evidence=new Map(visible.current.hits.map(hit=>[hit.chunk_id,hit]));
  const citation=visible.current.citation;
  if(citation)evidence.set(citation.chunk_id,citation);
  const evidenceAvailable=await checkOffPage(context,[...evidence.values()],docs);
  if(current.current===context.key&&!context.abort.signal.aborted&&sequence===context.listSequence) {
   context.pages=count;
   const invalidated=evidenceAvailable.includes(false)||context.docs.some(before=>{
    const after=docs.get(before.document_id);
    return !after || ((before.active_version_available ?? before.active_version_status==='READY')
     && !(after.active_version_available ?? after.active_version_status==='READY'));
   });
   if(invalidated)context.evidenceSequence++;
   context.docs=[...docs.values()];
   setState(old=>({...old,docs:context.docs,nextCursor:cursor||undefined,
    ...(invalidated?{hits:[],citation:undefined}:{}),
    message:old.message==='Đang tải tài liệu…'?'':old.message}));
  }
 }
 useEffect(()=>{
  const abort=new AbortController();
  const context:Active={key,client:new KnowledgeClient({token:props.token,role:props.role,appID:props.appID,signal:abort.signal}),abort,pages:1,listSequence:0,evidenceSequence:0,docs:[]};
  active.current=context;
  setState(empty(key));
  const poll=async()=>{
   const sequence=context.listSequence+1;
   try{await refresh(context)}catch(e){
    if(!abort.signal.aborted&&current.current===key&&sequence===context.listSequence){
     context.evidenceSequence++;
     setState(old=>({...old,docs:[],nextCursor:undefined,hits:[],citation:undefined,
      message:e instanceof Error?e.message:'Thư viện tạm thời không khả dụng.'}));
    }
   }
  };
  void poll();const timer=setInterval(()=>void poll(),2500);
  return()=>{abort.abort();clearInterval(timer)};
 },[key,props.token,props.role,props.appID]);
 const run=async(action:(context:Active)=>Promise<void>)=>{
  const context=active.current;if(context?.key!==key)return;
  update(v=>({...v,busy:true,message:''}));
  try{await action(context)}catch(e){if(!context.abort.signal.aborted)update(v=>({...v,docs:[],nextCursor:undefined,hits:[],citation:undefined,message:e instanceof Error?e.message:'Yêu cầu thất bại. Hãy thử lại.'}))}
  finally{if(!context.abort.signal.aborted)update(v=>({...v,busy:false}))}
 };
 const upload=(file:File)=>run(async context=>{
  update(v=>({...v,message:'Đang tải lên…'}));
  const f=await context.client.uploadPrivate(file);
  update(v=>({...v,message:'Đang quét…'}));
  await context.client.waitClean(f.file_id);
  const result=await context.client.register(f.file_id);
  update(v=>({...v,message:result.status}));
  await refresh(context);
 });
 const search=()=>run(async context=>{
  const sequence=context.evidenceSequence;
  const result=await context.client.search(view.query);
  const docs=new Map(context.docs.map(doc=>[doc.document_id,doc]));
  const available=await checkOffPage(context,result.results,docs);
  if(sequence===context.evidenceSequence&&!context.abort.signal.aborted)update(v=>({...v,
   hits:result.results.filter((_,i)=>available[i]),citation:undefined,message:result.warnings.join(', '),
  }));
 });
 const retry=(doc:DocumentSummary)=>{
  const uncertain=doc.error_code==='MODEL_CALL_UNCERTAIN';
  if(uncertain&&!window.confirm(uncertainRetryWarning))return;
  void run(async context=>{await context.client.retry(doc.document_id,doc.revision,uncertain);await refresh(context)});
 };
 return <section aria-label="Thư viện cá nhân">
  <h1>Thư viện cá nhân</h1><p>Tìm trong PDF văn bản và Markdown của bạn. Ảnh quét cần OCR cục bộ được hỗ trợ.</p>
  <label>Tải tài liệu lên <input aria-label="Tải tài liệu lên" type="file" accept=".pdf,.md" disabled={view.busy} onChange={event=>{const file=event.target.files?.[0];if(file)void upload(file);event.target.value=''}}/></label>
  <p role="status">{view.message}</p>
  <form onSubmit={event=>{event.preventDefault();void search()}}>
   <label>Tìm trong tài liệu của bạn <input aria-label="Tìm trong tài liệu của bạn" maxLength={2000} value={view.query} onChange={e=>update(v=>({...v,query:e.target.value}))}/></label>
   <button disabled={view.busy||!view.query.trim()}>Tìm</button>
  </form>
  <h2>Tài liệu của bạn</h2>
  {view.docs.length===0?<p>Chưa có tài liệu nào. Hãy tải lên tài liệu đầu tiên.</p>:<ul>{view.docs.map(doc=><li key={doc.document_id}>
   <strong>{doc.title}</strong> — {indexingStatus(doc.desired_version_status??doc.active_version_status,doc.error_code)}
   {doc.total_chunks!=null&&<p>{doc.embedded_chunks??0} / {doc.total_chunks} đoạn đã có vector</p>}
   {doc.warnings?.filter(w=>w!==doc.error_code||doc.desired_version_status==='READY').map(w=><span key={w}> {w==='OCR_UNAVAILABLE'?'OCR cục bộ không khả dụng.':w==='MODEL_CALL_UNCERTAIN'?'Chưa xác nhận được kết quả mô tả ảnh.':w}</span>)}
   {doc.can_retry&&<button disabled={view.busy} onClick={()=>retry(doc)}>Thử lại {doc.title}</button>}
   <button disabled={view.busy} onClick={()=>void run(async context=>{await context.client.remove(doc);await refresh(context);update(v=>({...v,hits:[],citation:undefined}))})}>Xoá {doc.title}</button>
   <button disabled={view.busy} onClick={()=>void run(async context=>{
    const blob=await context.client.original(doc);if(current.current!==key)return;
    const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=doc.title;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
   })}>Tải {doc.title}</button>
  </li>)}</ul>}
  {view.nextCursor&&<button disabled={view.busy} onClick={()=>void run(context=>refresh(context,true))}>Tải thêm tài liệu</button>}
  <h2>Kết quả tìm kiếm</h2><ul>{view.hits.map(hit=><li key={hit.chunk_id}>
   <h3>{hit.title}</h3><p>{hit.snippet}</p><small>{hit.section_path?.join(' / ')} {hit.positions?.filter(p=>p.page_no).map(p=>'trang '+p.page_no).join(', ')}</small>
   <button onClick={()=>void run(async context=>{const sequence=context.evidenceSequence;const citation=await context.client.citation(hit);if(sequence===context.evidenceSequence)update(v=>({...v,citation}))})}>Xem trích dẫn</button>
  </li>)}</ul>
  {view.citation&&<div role="dialog" aria-label="Trích dẫn được bảo vệ"><h2>{view.citation.title}</h2><blockquote>{view.citation.snippet}</blockquote><p>{view.citation.section_path?.join(' / ')}</p><button onClick={()=>update(v=>({...v,citation:undefined}))}>Đóng trích dẫn</button></div>}
 </section>;
}
