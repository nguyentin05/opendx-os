// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { bearer } from '../../auth';
import { uncertainRetryWarning } from '../knowledge/client';
import { listAppIndexingFailures, retryAppIndexing } from './client';
import type { AppIndexingFailure, AppIndexingFailures } from './client';

const purposes = ['LLM', 'EMBEDDING', 'VLM', 'RERANKER'] as const;
type Purpose = typeof purposes[number];
type Provider = { id: string; name: string; endpoint: string; enabled: boolean; has_api_key: boolean; execution: 'HOSTED' | 'LOCAL' };
type Model = { revision: string; name: string; provider_id: string; purpose: Purpose };
type ProcessingSettings = { allow_hosted_personal: boolean; allow_hosted_application: boolean };
type AssistantSettings = { working_context_limit: number };
const assistantSettingsPath = '/assistant-settings';
const minContextLimit = 4096;
const maxContextLimit = 131072;
type Registry = {
  providers: Provider[];
  models: Model[];
  slots: Array<{ purpose: Purpose; revision: string | null }>;
  processing_settings: ProcessingSettings;
  assistant_settings: AssistantSettings;
  operations: Array<{ created_at: string; purpose: Purpose; state: string; input_tokens: number | null; output_tokens: number | null }>;
};

async function request<T>(token: string, signal: AbortSignal, path: string, method = 'GET', body?: object) {
  const response = await fetch('/api/cap/ai/admin' + path, {
    method, signal, cache: 'no-store',
    headers: {
      Authorization: bearer(token), 'X-Hasura-Role': 'role_operator',
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new Error(
    response.status === 403 ? 'Quyền quản trị AI không còn hiệu lực.'
      : response.status === 409 ? 'Mục này đang được sử dụng hoặc đã tồn tại.'
        : response.status === 422 ? 'Cấu hình không hợp lệ hoặc điểm kết nối không an toàn.'
          : 'Dịch vụ quản trị AI tạm thời không khả dụng.',
  );
  return (response.status === 204 ? undefined : await response.json()) as T;
}

function activeBinding(registry: Registry, purpose: Purpose) {
  const revision = registry.slots.find(row => row.purpose === purpose)?.revision;
  if (!revision) return null;
  const model = registry.models.find(row => row.revision === revision && row.purpose === purpose);
  if (!model) return null;
  const provider = registry.providers.find(row => row.id === model.provider_id);
  if (!provider?.enabled) return null;
  return { model, provider };
}

function KnowledgeSettings({ registry, locked, onToggle }: {
  registry: Registry; locked: boolean;
  onToggle: (field: keyof ProcessingSettings, value: boolean) => void;
}) {
  const settings = registry.processing_settings;
  const embedding = activeBinding(registry, 'EMBEDDING');
  const hostedEmbedding = embedding?.provider.execution === 'HOSTED';
  const warnings = [
    ...(!settings.allow_hosted_personal && hostedEmbedding
      ? ['Tài liệu cá nhân đang chờ: bật Tri thức cá nhân để gửi tài liệu cá nhân tới mô hình bên ngoài.']
      : []),
    ...(!settings.allow_hosted_application && hostedEmbedding
      ? ['Tài liệu ứng dụng đang chờ: bật Tri thức ứng dụng để gửi tài liệu ứng dụng tới mô hình bên ngoài.']
      : []),
  ];
  return <section aria-label="Chính sách tri thức">
    <div className="workspace-ai-item">
      <label>
        <input
          type="checkbox"
          aria-label="Tri thức cá nhân"
          checked={settings.allow_hosted_personal}
          disabled={locked}
          onChange={() => onToggle('allow_hosted_personal', !settings.allow_hosted_personal)}
        />{' '}Tri thức cá nhân
      </label>
      <small>Thư viện cá nhân gửi tới mô hình bên ngoài đã chọn.</small>
    </div>
    <div className="workspace-ai-item">
      <label>
        <input
          type="checkbox"
          aria-label="Tri thức ứng dụng"
          checked={settings.allow_hosted_application}
          disabled={locked}
          onChange={() => onToggle('allow_hosted_application', !settings.allow_hosted_application)}
        />{' '}Tri thức ứng dụng
      </label>
      <small>Tài liệu ứng dụng gửi tới mô hình bên ngoài đã chọn.</small>
    </div>
    <p>Câu hỏi không cần phê duyệt riêng khi đã chọn mô hình bên ngoài. Mô hình nội bộ không cần
      cấu hình tri thức này. Mỗi lựa chọn áp dụng cho mọi mục đích và mọi ứng dụng.</p>
    {warnings.length > 0 && <ul>{warnings.map(text => <li key={text}>{text}</li>)}</ul>}
  </section>;
}

function HostedNotice({ registry }: { registry: Registry }) {
  const hosted = purposes
    .map(purpose => activeBinding(registry, purpose))
    .filter(binding => binding?.provider.execution === 'HOSTED');
  return <section aria-label="Thông báo mô hình bên ngoài">
    {hosted.length === 0
      ? <p>Mô hình nội bộ không cần phê duyệt gửi dữ liệu.</p>
      : <p>Prompt và tài liệu được bật sẽ được gửi tới {[...new Set(hosted.map(b => b!.provider.name))].join(', ')}.
        Chính sách tri thức áp dụng cho chính mô hình bên ngoài đang hoạt động này.</p>}
  </section>;
}

function ModelWarnings({ registry }: { registry: Registry }) {
  const absent = (['LLM', 'EMBEDDING'] as Purpose[])
    .filter(purpose => !activeBinding(registry, purpose))
    .map(purpose => `Chưa có mô hình ${purpose} đang hoạt động; tính năng liên quan tạm không dùng được.`);
  return <section aria-label="Cảnh báo mô hình">
    {absent.length > 0 ? <ul>{absent.map(text => <li key={text}>{text}</li>)}</ul> : null}
  </section>;
}

function fields(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  const values = new FormData(event.currentTarget);
  const key = event.currentTarget.elements.namedItem('api_key');
  if (key instanceof HTMLInputElement) key.value = '';
  return values;
}

function AppIndexingPanel({ token }: { token: string }) {
  const active = useRef<AbortController>();
  const [page, setPage] = useState<AppIndexingFailures>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');

  async function load(signal: AbortSignal, cursor = '') {
    const result = await listAppIndexingFailures(token, signal, cursor);
    if (!Array.isArray(result.failures)) throw new Error("Invalid indexing response");
    if (!signal.aborted) setPage(result);
  }

  useEffect(() => {
    const controller = new AbortController();
    active.current = controller;
    void load(controller.signal).catch(() => {
      if (!controller.signal.aborted) setMessage('Chưa tải được lỗi đánh chỉ mục.');
    });
    return () => controller.abort();
  }, [token]);

  async function change(cursor?: string | null, row?: AppIndexingFailure) {
    const signal = active.current?.signal;
    if (busy || !signal || signal.aborted) return;
    const uncertain = row?.error_code === 'MODEL_CALL_UNCERTAIN';
    if (uncertain && !window.confirm(uncertainRetryWarning)) return;
    setBusy(true);
    setMessage('');
    try {
      if (row) {
        await retryAppIndexing(token, signal, row, uncertain);
        if (!signal.aborted) setPage(undefined);
      }
      await load(signal, cursor ?? '');
      if (row && !signal.aborted) setMessage('Đã đưa tài liệu vào hàng chờ.');
    } catch {
      if (!signal.aborted) {
        setPage(undefined);
        setMessage('Chưa cập nhật được danh sách. Hãy tải lại.');
      }
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }

  return <section aria-label="Lỗi đánh chỉ mục ứng dụng">
    <h2>Lỗi đánh chỉ mục ứng dụng</h2>
    {message && <p role="status">{message}</p>}
    <button disabled={busy} onClick={() => void change()}>Tải lại lỗi đánh chỉ mục</button>
    {page?.failures.length === 0 && <p>Không có tài liệu ứng dụng cần thử lại.</p>}
    {page?.failures.length ? <ul>{page.failures.map(row =>
      <li key={row.document_id}>
        {row.app_id} / {row.document_id} {row.error_code && <small>{row.error_code}</small>}
        <button disabled={busy} onClick={() => void change(null, row)}>Thử lại {row.app_id} / {row.document_id}</button>
      </li>
    )}</ul> : null}
    {page?.next_cursor && <button disabled={busy} onClick={() => void change(page.next_cursor)}>Trang tiếp theo</button>}
  </section>;
}

export function ModelManagement({ token }: { token: string }) {
  const [registry, setRegistry] = useState<Registry>();
  const [contextLimitDraft, setContextLimitDraft] = useState<string | null>(null);
  const [purpose, setPurpose] = useState<Purpose>('LLM');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [stale, setStale] = useState(false);
  const active = useRef<AbortController | null>(null);

  function reload(signal: AbortSignal) {
    return request<Registry>(token, signal, '/registry').then(value => {
      if (!signal.aborted) {
        setRegistry(value);
        setStale(false);
      }
    });
  }

  useEffect(() => {
    const controller = new AbortController();
    active.current = controller;
    setRegistry(undefined);
    setContextLimitDraft(null);
    setStale(false);
    setBusy(false);
    setStatus('');
    setError('');
    void reload(controller.signal).catch(reason => {
      if (!controller.signal.aborted) setError(reason.message);
    });
    return () => controller.abort();
  }, [token]);

  async function change(path: string, method: string, body?: object, probe = false) {
    const signal = active.current?.signal;
    if (busy || stale || !signal || signal.aborted) return;
    setBusy(true);
    setError('');
    setStatus('');
    let written = false;
    try {
      const result = await request<Partial<AssistantSettings & { state: string }> | undefined>(token, signal, path, method, body);
      if (signal.aborted) return;
      written = true;
      const limit = result?.working_context_limit;
      if (path === assistantSettingsPath && limit !== undefined) {
        setRegistry(current => current && { ...current, assistant_settings: { working_context_limit: limit } });
      }
      await reload(signal);
      if (!signal.aborted) setStatus(probe ? 'Kết quả kiểm tra: ' + result?.state : 'Đã lưu thay đổi.');
    } catch (reason) {
      if (!signal.aborted) {
        if (written) {
          setStale(true);
          setError('Đã lưu nhưng chưa đọc lại được cấu hình. Hãy đọc lại trước khi thay đổi tiếp.');
        } else {
          setError(reason instanceof Error ? reason.message : 'Không lưu được thay đổi.');
        }
      }
    } finally {
      if (!signal.aborted) {
        if (path === assistantSettingsPath) setContextLimitDraft(null);
        setBusy(false);
      }
    }
  }

  function toggleSetting(field: keyof ProcessingSettings, value: boolean) {
    void change('/processing-settings', 'PATCH', { [field]: value });
  }

  function modelOptions(value: Purpose) {
    return registry?.models.filter(row => row.purpose === value).map(row =>
      <option key={row.revision} value={row.revision}>
        {registry.providers.find(item => item.id === row.provider_id)?.name} · {row.name}
      </option>);
  }

  return <section aria-labelledby="ai-management">
    <h1 id="ai-management">Quản trị AI</h1>
    <AppIndexingPanel key={token} token={token} />
    {error && <p role="alert">{error}</p>}
    {stale && <button type="button" disabled={busy} onClick={() => {
      const signal = active.current?.signal;
      if (!signal || signal.aborted) return;
      setBusy(true);
      setError('');
      void reload(signal).catch(reason => {
        if (!signal.aborted) setError(reason.message);
      }).finally(() => {
        if (!signal.aborted) setBusy(false);
      });
    }}>Đọc lại cấu hình</button>}
    {status && <p role="status">{status}</p>}
    {!registry && !error && <p role="status">Đang tải cấu hình…</p>}
    {registry && <div className="workspace-ai-management">
      <fieldset disabled={busy}>
        <legend>Nhà cung cấp</legend>
        <form onSubmit={event => {
          const form = fields(event);
          const key = form.get('api_key');
          void change('/providers', 'POST', {
            name: form.get('name'), endpoint: form.get('endpoint'), execution: form.get('execution'),
            protocol: form.get('protocol'), ...(key ? { api_key: key } : {}),
          });
        }}>
          <label>Tên <input name="name" required maxLength={120} /></label>
          <label>Điểm kết nối <input type="url" name="endpoint" required /></label>
          <label>Nơi xử lý <select name="execution"><option value="LOCAL">Nội bộ</option><option value="HOSTED">Bên ngoài</option></select></label>
          <label>Giao thức <select name="protocol"><option>openai</option><option>cohere</option><option>infinity</option></select></label>
          <label>Khóa API <input type="password" name="api_key" autoComplete="new-password" maxLength={4096} /></label>
          <button type="submit">Thêm nhà cung cấp</button>
        </form>
        {registry.providers.map(provider => <details key={provider.id}>
          <summary>{provider.name} · {provider.endpoint}</summary>
          <form onSubmit={event => {
            const form = fields(event);
            const key = form.get('api_key');
            void change('/providers/' + provider.id, 'PATCH', {
              name: form.get('name'), enabled: form.has('enabled'),
              ...(key ? { api_key: key } : form.has('clear_key') ? { api_key: null } : {}),
            });
          }}>
            <label>Tên <input name="name" defaultValue={provider.name} required maxLength={120} /></label>
            <label><input name="enabled" type="checkbox" defaultChecked={provider.enabled} /> Đang bật</label>
            <label>Thay khóa API <input type="password" name="api_key" autoComplete="new-password" maxLength={4096} /></label>
            {provider.has_api_key && <label><input type="checkbox" name="clear_key" /> Xóa khóa đã lưu</label>}
            <button type="submit">Lưu nhà cung cấp</button>
            <button type="button" onClick={() => void change('/providers/' + provider.id, 'DELETE')}>Xóa</button>
          </form>
        </details>)}
      </fieldset>

      <fieldset disabled={busy || !registry.providers.length}>
        <legend>Mô hình</legend>
        <form onSubmit={event => {
          const form = fields(event);
          void change('/models', 'POST', {
            name: form.get('name'), provider_id: form.get('provider'), purpose,
            dimension: purpose === 'EMBEDDING' ? Number(form.get('dimension')) : null,
            input_chars: Number(form.get('input_chars')), output_tokens: Number(form.get('output_tokens')),
          });
        }}>
          <label>Nhà cung cấp <select name="provider" required>
            {registry.providers.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
          </select></label>
          <label>Tên mô hình ở nhà cung cấp <input name="name" required maxLength={200} /></label>
          <label>Mục đích <select value={purpose} onChange={event => setPurpose(event.target.value as Purpose)}>
            {purposes.map(value => <option key={value}>{value}</option>)}
          </select></label>
          {purpose === 'EMBEDDING' && <label>Số chiều <input name="dimension" type="number" min={1} max={4096} required /></label>}
          <label>Ký tự đầu vào tối đa <input name="input_chars" type="number" min={1} max={128000} defaultValue={24000} required /></label>
          <label>Token đầu ra tối đa <input name="output_tokens" type="number" min={1} max={4096} defaultValue={1024} required /></label>
          <button type="submit">Đăng ký mô hình</button>
        </form>
        {registry.models.map(model => <div key={model.revision} className="workspace-ai-item">
          <span>{model.purpose} · {model.name}</span>
          <button type="button" onClick={() => void change('/models/' + model.purpose + '/' + model.revision + '/probe', 'POST', undefined, true)}>Kiểm tra bằng dữ liệu mẫu</button>
          <button type="button" onClick={() => void change('/models/' + model.revision, 'DELETE')}>Xóa</button>
        </div>)}
      </fieldset>

      <fieldset disabled={busy}>
        <legend>Mô hình đang hoạt động</legend>
        {purposes.map(value => <label key={value}>{value} <select
          value={registry.slots.find(row => row.purpose === value)?.revision ?? ''}
          onChange={event => void change('/slots/' + value, 'PUT', { revision: event.target.value || null })}
        >
          <option value="">Tắt</option>{modelOptions(value)}
        </select></label>)}
      </fieldset>

      <HostedNotice registry={registry} />

      <fieldset disabled={busy || stale}>
        <legend>Chính sách xử lý dữ liệu</legend>
        <KnowledgeSettings registry={registry} locked={busy || stale} onToggle={toggleSetting} />
        <ModelWarnings registry={registry} />
      </fieldset>

      <fieldset disabled={busy || stale}>
        <legend>Cấu hình trợ lý</legend>
        <form onSubmit={event => {
          event.preventDefault();
          const limit = Number(contextLimitDraft ?? registry.assistant_settings.working_context_limit);
          if (!Number.isInteger(limit) || limit < minContextLimit || limit > maxContextLimit) return;
          void change(assistantSettingsPath, 'PATCH', { working_context_limit: limit });
        }}>
          <label>Giới hạn ngữ cảnh làm việc (token) <input
            type="number"
            min={minContextLimit}
            max={maxContextLimit}
            step={1}
            required
            value={contextLimitDraft ?? registry.assistant_settings.working_context_limit}
            onChange={event => setContextLimitDraft(event.target.value)}
          /></label>
          <button type="submit">Lưu giới hạn ngữ cảnh</button>
        </form>
      </fieldset>

      <section aria-labelledby="ai-operations">
        <h2 id="ai-operations">Lượt gọi mô hình gần đây</h2>
        {registry.operations.length === 0 ? <p>Chưa có lượt gọi.</p> : <ul>
          {registry.operations.slice(0, 20).map((operation, index) =>
            <li key={operation.created_at + index}>{new Date(operation.created_at).toLocaleString()} · {operation.purpose} · {operation.state}
              {operation.input_tokens != null && <> · {operation.input_tokens} token vào / {operation.output_tokens ?? 0} token ra</>}
            </li>)}
        </ul>}
      </section>
    </div>}
  </section>;
}
