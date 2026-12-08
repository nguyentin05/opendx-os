// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
import { FormEvent, useEffect, useRef, useState } from 'react';
import { AnswerResponse, AppSource, DocumentAccess, KnowledgeClient, KnowledgeRequestError, SearchHit, indexingStatus, uncertainRetryWarning } from './client';
import { GrantManagement } from './GrantManagement';

interface Props {
 userID: string;
 token: string;
 appID: string;
 role: string;
 contextKey: string;
}

export function AppKnowledge(props: Props) {
 const key = JSON.stringify([props.userID, props.token, props.appID, props.role, props.contextKey]);
 return <ScopedAppKnowledge key={key} token={props.token} appID={props.appID} role={props.role} />;
}

function sourceAuthorityChanged(previous: AppSource[], next: AppSource[]): boolean {
 const sources = new Map(next.map(source => [source.document_id, source]));
 return previous.some(before => {
  const after = sources.get(before.document_id);
  return (before.readable || before.manageable) && (
   !after
   || (before.readable && !after.readable) || (before.manageable && !after.manageable)
   || (before.active_version_available && (
    !after.active_version_available || before.revision !== after.revision
   ))
  );
 });
}

const defaultAccess: DocumentAccess = {mode: 'ROLE', allowedRoles: []};

function labelFor(source: AppSource, sources: AppSource[]) {
 if (source.readable && source.title) return source.title;
 // A manager without read access gets no title; the row's position names it, not its ID.
 return `Tài liệu hạn chế ${sources.findIndex(item => item.document_id === source.document_id) + 1}`;
}

function AccessFields({value, roles, change, disabled}: {
 value: DocumentAccess; roles: string[]; change: (value: DocumentAccess) => void; disabled: boolean;
}) {
 return <fieldset disabled={disabled}>
  <legend>Quyền đọc tài liệu</legend>
  <label>Chế độ đọc <select value={value.mode}
   onChange={event => change({...value, mode: event.target.value as DocumentAccess['mode']})}>
   <option value="ROLE">Theo vai trò</option>
   <option value="RESTRICTED">Cấp quyền cho từng người</option>
  </select></label>
  {roles.map(role => <label key={role}><input type="checkbox" checked={value.allowedRoles.includes(role)}
   onChange={event => change({...value, allowedRoles: event.target.checked
    ? [...value.allowedRoles, role] : value.allowedRoles.filter(allowed => allowed !== role)})} />{role}</label>)}
 </fieldset>;
}

function ScopedAppKnowledge({token, appID, role}: Pick<Props, 'token' | 'appID' | 'role'>) {
 const [client, setClient] = useState<KnowledgeClient>();
 const [answer, setAnswer] = useState<AnswerResponse | null>(null);
 const [sources, setSources] = useState<AppSource[]>([]);
 const [query, setQuery] = useState('');
 const [hits, setHits] = useState<SearchHit[]>([]);
 const [citation, setCitation] = useState<SearchHit | null>(null);
 const [manage, setManage] = useState<AppSource | null>(null);
 const [message, setMessage] = useState('');
 const [pollMessage, setPollMessage] = useState('Đang tải tri thức của ứng dụng…');
 const [busy, setBusy] = useState(false);
 const [uploadAllowed, setUploadAllowed] = useState(false);
 const [roles, setRoles] = useState<string[]>([]);
 const [file, setFile] = useState<File | null>(null);
 const [fileInputKey, setFileInputKey] = useState(0);
 const [access, setAccess] = useState<DocumentAccess>(defaultAccess);
 const [edit, setEdit] = useState<{source: AppSource; access: DocumentAccess} | null>(null);
 const [cursors, setCursors] = useState(['']);
 const [nextCursor, setNextCursor] = useState<string | null>(null);
 const cursor = cursors[cursors.length - 1];
 const displayedEvidence = useRef<SearchHit[]>([]);

 useEffect(() => {
  const controller = new AbortController();
  const context = { token, appID, role };
  const pollClient = new KnowledgeClient({ ...context, signal: controller.signal });
  let interactions: AbortController | undefined;
  let verifiedSources: AppSource[] = [];
  let previouslyAllowed = false;
  let previouslyPaged = false;
  let timer: ReturnType<typeof setTimeout>;

  function clearInteractions() {
   interactions?.abort();
   interactions = undefined;
   setClient(undefined);
   displayedEvidence.current = [];
   setAnswer(null);
   setHits([]);
   setCitation(null);
   setManage(null);
   setEdit(null);
   setBusy(false);
   setMessage('');
  }

  async function load() {
   try {
    const page = await pollClient.appSources(cursor);
    if (controller.signal.aborted) return;
    // An answer can combine several sources. Discard the old app interaction
    // when any source loses authority and use a fresh client for new requests.
    if (previouslyAllowed && !page.can_upload) {
     setFile(null);
     setAccess(defaultAccess);
     clearInteractions();
    } else if (sourceAuthorityChanged(verifiedSources, page.sources)) {
     clearInteractions();
    } else if (cursor || page.next_cursor || previouslyPaged) {
     // Search covers the app. Recheck any displayed evidence outside this page.
     const pageIDs = new Set(page.sources.map(source => source.document_id));
     const outside = new Map(displayedEvidence.current.filter(hit => !pageIDs.has(hit.document_id))
      .map(hit => [hit.document_id + ':' + hit.version_id, hit]));
     if (outside.size) {
      const verified = await Promise.allSettled([...outside.values()].map(hit => pollClient.citation(hit)));
      if (controller.signal.aborted) return;
      if (verified.some(result => result.status === 'rejected')) clearInteractions();
     }
    }
    previouslyAllowed = Boolean(page.can_upload);
    previouslyPaged = Boolean(page.next_cursor);
    setUploadAllowed(previouslyAllowed);
    setRoles(page.allowed_roles ?? []);
    setNextCursor(page.next_cursor ?? null);
    verifiedSources = page.sources;
    setSources(verifiedSources);
    setPollMessage('');
    if (!interactions) {
     interactions = new AbortController();
     setClient(new KnowledgeClient({ ...context, signal: interactions.signal }));
    }
   } catch (error) {
    if (controller.signal.aborted) return;
    clearInteractions();
    verifiedSources = [];
    previouslyAllowed = false;
    previouslyPaged = false;
    setUploadAllowed(false);
    setFile(null);
    setAccess(defaultAccess);
    setSources([]);
    setNextCursor(null);
    if (error instanceof KnowledgeRequestError && [401, 403, 404, 409].includes(error.status)) {
     setPollMessage('Không kiểm tra được quyền truy cập tri thức của ứng dụng. Hãy làm mới quyền.');
    } else {
     setPollMessage('Tri thức của ứng dụng tạm thời không khả dụng. Hãy thử lại sau ít phút.');
    }
   } finally {
    if (!controller.signal.aborted) timer = setTimeout(() => void load(), 2000);
   }
  }

  void load();
  return () => {
   controller.abort();
   interactions?.abort();
   clearTimeout(timer);
  };
 }, [token, appID, role, cursor]);

 async function search() {
  if (!client || client.context.signal.aborted) return;
  const { signal } = client.context;
  displayedEvidence.current = [];
  setAnswer(null);
  setBusy(true);
  setHits([]);
  setCitation(null);
  setMessage('');
  try {
   const result = await client.searchApp(query);
   if (!signal.aborted) {
    displayedEvidence.current = result.results;
    setHits(result.results);
    if (!result.results.length) setMessage('Không tìm thấy nguồn nào bạn được xem.');
   }
  } catch (error) {
   if (!signal.aborted) setMessage(error instanceof Error ? error.message : 'Tìm kiếm tạm thời không khả dụng.');
  } finally {
   if (!signal.aborted) setBusy(false);
  }
 }

 async function ask() {
  if (!client || client.context.signal.aborted) return;
  const { signal } = client.context;
  setBusy(true);
  displayedEvidence.current = [];
  setAnswer(null);
  setHits([]);
  setCitation(null);
  setMessage('');
  try {
   const reply = await client.answerApp(query);
   if (!signal.aborted) {
    displayedEvidence.current = [...reply.results, ...reply.citations];
    setAnswer(reply);
    setHits(reply.results);
   }
  } catch (error) {
   if (!signal.aborted) setMessage(error instanceof Error ? error.message : 'Chưa tạo được câu trả lời. Hãy thử lại.');
  } finally {
   if (!signal.aborted) setBusy(false);
  }
 }

 async function showCitation(hit: SearchHit) {
  if (!client || client.context.signal.aborted) return;
  const { signal } = client.context;
  setCitation(null);
  try {
   const result = await client.citation(hit);
   if (!signal.aborted) setCitation(result);
  } catch {
   if (!signal.aborted) setMessage('Quyền xem trích dẫn đã thay đổi hoặc không khả dụng.');
  }
 }

 async function retry(source: AppSource) {
  if (!client || client.context.signal.aborted || !source.document_id || source.revision == null) return;
  const uncertain = source.error_code === 'MODEL_CALL_UNCERTAIN';
  if (uncertain && !window.confirm(uncertainRetryWarning)) return;
  const { signal } = client.context;
  setBusy(true);
  setMessage('');
  try {
   await client.retry(source.document_id, source.revision, uncertain);
   if (!signal.aborted) {
    setSources(rows => rows.map(row => row === source ? {...row, can_retry: false} : row));
    setMessage('Đã đưa tài liệu vào hàng chờ.');
   }
  } catch (error) {
   if (!signal.aborted) setMessage(error instanceof Error ? error.message : 'Chưa thể thử lại.');
  } finally {
   if (!signal.aborted) setBusy(false);
  }
 }

 function changePage(next: string[]) {
  displayedEvidence.current = [];
  setSources([]);
  setClient(undefined);
  setManage(null);
  setEdit(null);
  setUploadAllowed(false);
  setAnswer(null);
  setHits([]);
  setCitation(null);
  setMessage('');
  setPollMessage('Đang tải tri thức của ứng dụng…');
  setBusy(false);
  setCursors(next);
 }

 async function run(action: (client: KnowledgeClient) => Promise<void>) {
  if (!client || client.context.signal.aborted) return;
  const {signal} = client.context;
  setBusy(true);
  setMessage('');
  try {
   await action(client);
  } catch (error) {
   if (!signal.aborted) {
    if (error instanceof KnowledgeRequestError && error.status === 409) setEdit(null);
    setMessage(error instanceof Error ? error.message : 'Yêu cầu tài liệu thất bại.');
   }
  } finally {
   if (!signal.aborted) setBusy(false);
  }
 }

 async function upload(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  if (!file || !uploadAllowed || busy) return;
  const allowedRoles = access.allowedRoles.filter(role => roles.includes(role));
  if (!allowedRoles.length) return;
  await run(async scoped => {
   const {file_id} = await scoped.uploadKnowledge(file);
   setMessage('Đang quét tệp tài liệu…');
   await scoped.waitKnowledgeClean(file_id);
   await scoped.register(file_id, {...access, allowedRoles});
   if (!scoped.context.signal.aborted) {
    setFile(null);
    setFileInputKey(key => key + 1);
    setMessage('Đã đưa tài liệu vào hàng chờ.');
   }
  });
 }

 function saveAccess() {
  if (!edit) return;
  const allowedRoles = edit.access.allowedRoles.filter(role => roles.includes(role));
  if (!allowedRoles.length) return;
  void run(async scoped => {
   await scoped.updateAccess(edit.source, {...edit.access, allowedRoles});
   if (!scoped.context.signal.aborted) {
    setEdit(null);
    setMessage('Đã cập nhật quyền đọc.');
   }
  });
 }

 function remove(source: AppSource) {
  if (!window.confirm(`Xóa ${labelFor(source, sources)}?`)) return;
  void run(async scoped => {
   await scoped.remove(source);
   if (!scoped.context.signal.aborted) {
    displayedEvidence.current = [];
    setSources(rows => rows.filter(row => row.document_id !== source.document_id));
    setManage(null);
    setEdit(null);
    setAnswer(null);
    setHits([]);
    setCitation(null);
    setMessage('Đã xóa tài liệu.');
   }
  });
 }

 function download(source: AppSource) {
  void run(async scoped => {
   const blob = await scoped.original(source);
   scoped.context.signal.throwIfAborted();
   const url = URL.createObjectURL(blob);
   const link = document.createElement('a');
   link.href = url;
   link.download = source.title || source.document_id;
   link.click();
   setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
 }

 return <section className="application-knowledge" aria-label="Tri thức của ứng dụng">
  <h2>Tri thức của ứng dụng</h2>
  {pollMessage&&<p role="status">{pollMessage}</p>}
  {message&&<p role="status">{message}</p>}
  {uploadAllowed && <form className="knowledge-upload" onSubmit={event => void upload(event)}>
   <h3>Tải tài liệu lên</h3>
   <p>PDF hoặc Markdown, tối đa 20 MiB.</p>
   <label>Tệp tài liệu <input key={fileInputKey} type="file" accept=".pdf,.md" disabled={busy}
    onChange={event => setFile(event.target.files?.[0] ?? null)} /></label>
   <AccessFields value={access} roles={roles} disabled={busy} change={setAccess} />
   <button disabled={!client || busy || !file || !access.allowedRoles.some(role => roles.includes(role))}>
    Tải tài liệu lên
   </button>
  </form>}
  <h3>Danh sách tài liệu</h3>
  {!pollMessage && !sources.length && <p>Chưa có tài liệu nào bạn được xem hoặc quản lý.</p>}
  {sources.length > 0 && (
   <div className="knowledge-table-container">
    <table className="knowledge-table">
     <thead><tr>
      <th scope="col">Tài liệu</th>
      <th scope="col">Trạng thái</th>
      <th scope="col">Quyền đọc</th>
      <th scope="col">Thao tác</th>
     </tr></thead>
     <tbody>
      {sources.map(source => <tr key={source.document_id}>
       <td>
        <strong>{labelFor(source, sources)}</strong>
        {source.readable && source.total_chunks != null && (
         <small>{source.embedded_chunks ?? 0} / {source.total_chunks} đoạn đã có vector</small>
        )}
        {source.readable && source.active_version_available && source.status !== 'READY' && (
         <small>Đang hiển thị phiên bản đã duyệt trước đó trong khi tài liệu được đánh chỉ mục lại.</small>
        )}
       </td>
       <td><span className="knowledge-status" data-status={source.status}>
        {indexingStatus(source.status, source.readable ? source.error_code : null)}
       </span></td>
       <td>{source.access ? (source.access.mode === 'ROLE' ? 'Theo vai trò' : 'Hạn chế') : '—'}</td>
       <td><div className="knowledge-actions">
        {source.readable && (
         <button disabled={!client || busy} onClick={() => download(source)}
          aria-label={'Tải tệp gốc ' + labelFor(source, sources)}>Tải tệp gốc</button>
        )}
        {source.readable && source.manageable && source.can_retry && (
         <button disabled={!client || busy} onClick={() => void retry(source)}
          aria-label={'Thử lại ' + labelFor(source, sources)}>Thử lại</button>
        )}
        {source.manageable && source.access && <>
         <button disabled={!client || busy} onClick={() => setEdit({source, access: source.access!})}
          aria-label={'Sửa quyền đọc ' + labelFor(source, sources)}>Sửa quyền đọc</button>
         {source.access.mode === 'RESTRICTED' && (
          <button disabled={!client || busy} onClick={() => setManage(source)}
           aria-label={'Quản lý quyền đọc ' + labelFor(source, sources)}>Quản lý quyền đọc</button>
         )}
         <button className="knowledge-danger" disabled={!client || busy} onClick={() => remove(source)}
          aria-label={'Xóa ' + labelFor(source, sources)}>Xóa</button>
        </>}
       </div></td>
      </tr>)}
     </tbody>
    </table>
   </div>
  )}
  {cursors.length > 1 && <button disabled={busy} onClick={() => changePage(cursors.slice(0, -1))}>Trang trước</button>}
  {nextCursor && <button disabled={busy} onClick={() => changePage([...cursors, nextCursor])}>Trang tiếp theo</button>}
  {edit && <div role="dialog" aria-label={'Sửa quyền đọc ' + labelFor(edit.source, sources)}>
   <AccessFields value={edit.access} roles={roles} disabled={busy}
    change={updated => setEdit({...edit, access: updated})} />
   <button disabled={busy || !edit.access.allowedRoles.some(role => roles.includes(role))} onClick={saveAccess}>Lưu quyền đọc</button>
   <button disabled={busy} onClick={() => setEdit(null)}>Đóng sửa quyền</button>
  </div>}
  <label>Tìm trong tài liệu của ứng dụng <input value={query} onChange={event=>setQuery(event.target.value)}/></label>
  <button disabled={!client||busy||!query.trim()} onClick={()=>void search()}>Tìm trong ứng dụng</button>
  <button disabled={!client||busy||!query.trim()} onClick={()=>void ask()}>Hỏi ứng dụng</button>
  {answer&&<div aria-label="Câu trả lời của ứng dụng">
   {answer.status==='ANSWERED'&&answer.answer&&<p>{answer.answer}</p>}
   {answer.status==='SEARCH_ONLY'&&<p>Chỉ tìm được nguồn: {answer.reason==='AUTHORIZATION_CHANGED'?'quyền truy cập đã thay đổi; hãy hỏi lại.':answer.reason==='UNSUPPORTED_ANSWER'?'câu trả lời chưa được nguồn chứng minh.':answer.reason==='MODEL_CALL_UNCERTAIN'?'chưa xác nhận được kết quả gọi mô hình; các nguồn đã tìm vẫn được giữ.':'tính năng tạo câu trả lời không khả dụng cho yêu cầu này.'}</p>}
   {answer.status==='NO_EVIDENCE'&&<p>Không tìm thấy nguồn nào bạn được xem.</p>}
   {answer.citations.map((hit,index)=><button key={hit.chunk_id} onClick={()=>void showCitation(hit)}>Xem trích dẫn {index+1}</button>)}
  </div>}
  <ul>{hits.map(hit=><li key={hit.chunk_id}><h3>{hit.title}</h3><p>{hit.snippet}</p><button onClick={()=>void showCitation(hit)}>Xem trích dẫn</button></li>)}</ul>
  {citation&&<div role="dialog" aria-label="Trích dẫn được bảo vệ"><h3>{citation.title}</h3><p>{citation.snippet}</p><p>{citation.section_path.join(' / ')}</p>{citation.positions.map((position,index)=><p key={index}>{position.page_no?'Trang '+position.page_no:''} {position.provenance}</p>)}<button onClick={()=>setCitation(null)}>Đóng trích dẫn</button></div>}
  {client&&manage?.document_id&&<GrantManagement key={manage.document_id} client={client} documentID={manage.document_id} sourceLabel={labelFor(manage, sources)} onClose={()=>setManage(null)}/>}
 </section>
}
