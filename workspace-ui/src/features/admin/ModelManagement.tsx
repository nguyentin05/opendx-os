// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent, KeyboardEvent } from 'react';
import { Icon, Modal } from './ai-center-ui';
import { ModelsTab } from './ModelsTab';
import { OverviewTab } from './OverviewTab';
import { LiveTab } from './LiveTab';
import { PoliciesTab } from './PoliciesTab';
import { KnowledgeTab } from './KnowledgeTab';
import { useLivePolling } from './useLivePolling';
import { registryRequest } from './registry-client';
import {
  formatNumber, maxContextLimit, maxInputChars, maxOutputTokens, minContextLimit,
  purposes, purposeLabel, snapshotFrom,
} from './ai-center-types';
import type {
  AssistantSettings, Model, MonitoringSnapshot, ProcessingSettings, Protocol, Provider, Purpose, Registry,
} from './ai-center-types';

const assistantSettingsPath = '/assistant-settings';

const tabs = [
  { id: 'overview', label: 'Tổng quan', icon: 'dashboard' },
  { id: 'models', label: 'Models & Providers', icon: 'cpu' },
  { id: 'live', label: 'Live Operations', icon: 'activity' },
  { id: 'policies', label: 'Chính sách', icon: 'shield' },
  { id: 'knowledge', label: 'Knowledge', icon: 'book' },
] as const;

type Tab = typeof tabs[number]['id'];

type Dialog =
  | { kind: 'provider-add' }
  | { kind: 'provider-edit'; id: string }
  | { kind: 'provider-delete'; id: string }
  | { kind: 'model-add' }
  | { kind: 'model-revision'; id: string }
  | { kind: 'model-detail'; id: string }
  | { kind: 'model-delete'; id: string };

function fields(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  const values = new FormData(event.currentTarget);
  const key = event.currentTarget.elements.namedItem('api_key');
  if (key instanceof HTMLInputElement) key.value = '';
  return values;
}

function ProviderDialog({ provider, protocols, busy, error, onClose, onSubmit }: {
  provider?: Provider;
  protocols: Protocol[];
  busy: boolean;
  error: string;
  onClose: () => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
}) {
  const editing = Boolean(provider);
  return <Modal
    open
    title={editing ? 'Chỉnh sửa provider' : 'Thêm provider'}
    subtitle="Cấu hình được ghi nhận vào registry của Model Gateway."
    onClose={onClose}
    onSubmit={onSubmit}
    busy={busy}
    footer={<>
      <button type="button" className="ai-btn" onClick={onClose} disabled={busy}>Hủy</button>
      <button type="submit" className="ai-btn ai-btn-primary" disabled={busy}>
        {editing ? 'Lưu thay đổi' : 'Thêm provider'}
      </button>
    </>}
  >
    {error && <p className="ai-inline-message error" role="alert">{error}</p>}
    <label className="ai-form-field">Tên
      <input name="name" defaultValue={provider?.name ?? ''} required maxLength={120} data-autofocus />
    </label>
    {editing
      ? <div className="ai-readonly">
        <div><span>Endpoint</span><strong>{provider!.endpoint}</strong></div>
        <div><span>Giao thức</span><strong>{provider!.protocol}</strong></div>
        <div><span>Nơi xử lý</span><strong>{provider!.execution === 'HOSTED' ? 'Hosted' : 'Local'}</strong></div>
      </div>
      : <>
        <label className="ai-form-field">Endpoint
          <input type="url" name="endpoint" required maxLength={512} placeholder="https://api.example.com/v1" />
        </label>
        <label className="ai-form-field">Nơi xử lý
          <select name="execution" defaultValue="HOSTED">
            <option value="HOSTED">Bên ngoài (Hosted)</option>
            <option value="LOCAL">Nội bộ (Local)</option>
          </select>
        </label>
        <label className="ai-form-field">Giao thức
          <select name="protocol" defaultValue="openai">
            {protocols.map(protocol => (
              <option key={protocol.name} value={protocol.name}>{protocol.name}</option>
            ))}
          </select>
        </label>
      </>}
    {editing && <label className="ai-check">
      <input type="checkbox" name="enabled" defaultChecked={provider!.enabled} /> Đang bật
    </label>}
    <label className="ai-form-field">
      {editing ? 'Thay API key (tùy chọn)' : 'API key (tùy chọn)'}
      <input type="password" name="api_key" autoComplete="new-password" maxLength={4096} />
      <span className="ai-hint">Không hiển thị hoặc điền sẵn khóa đã lưu.</span>
    </label>
    {editing && provider!.has_api_key && <label className="ai-check">
      <input type="checkbox" name="clear_key" /> Xóa khóa đã lưu
    </label>}
  </Modal>;
}

function ModelDialog({ model, providers, protocols, busy, error, onClose, onSubmit }: {
  model?: Model;
  providers: Provider[];
  protocols: Protocol[];
  busy: boolean;
  error: string;
  onClose: () => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
}) {
  const [providerID, setProviderID] = useState(model?.provider_id ?? providers[0]?.id ?? '');
  const [purpose, setPurpose] = useState<Purpose>(model?.purpose ?? 'LLM');
  const protocolName = providers.find(provider => provider.id === providerID)?.protocol;
  const protocol = protocols.find(item => item.name === protocolName);
  const purposeServed = !protocol || protocol.purposes.includes(purpose);
  return <Modal
    open
    title={model ? 'Tạo revision mới' : 'Đăng ký model'}
    subtitle={model
      ? 'Revision mới chưa được gán vào slot; hãy chọn model sau khi đăng ký.'
      : 'Mỗi cấu hình là một revision bất biến.'}
    onClose={onClose}
    onSubmit={onSubmit}
    busy={busy}
    footer={<>
      <button type="button" className="ai-btn" onClick={onClose} disabled={busy}>Hủy</button>
      <button type="submit" className="ai-btn ai-btn-primary" disabled={busy}>Đăng ký revision</button>
    </>}
  >
    {error && <p className="ai-inline-message error" role="alert">{error}</p>}
    <label className="ai-form-field">Provider
      <select name="provider_id" value={providerID} required
        onChange={event => setProviderID(event.target.value)}>
        {providers.map(provider => <option key={provider.id} value={provider.id}>{provider.name}</option>)}
      </select>
    </label>
    <label className="ai-form-field">Tên model
      <input name="name" defaultValue={model?.name ?? ''} required maxLength={200}
        pattern="[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,199}" data-autofocus />
    </label>
    <label className="ai-form-field">Mục đích
      <select name="purpose" value={purpose} onChange={event => setPurpose(event.target.value as Purpose)}>
        {purposes.map(value => <option key={value} value={value}>{purposeLabel(value)}</option>)}
      </select>
    </label>
    {!purposeServed && <p className="ai-hint" role="status">
      Giao thức {protocol!.name} không phục vụ mục đích {purposeLabel(purpose)}. Chọn provider hoặc mục đích khác.
    </p>}
    <label className="ai-form-field">Input characters
      <input type="number" name="input_chars" min={1} max={maxInputChars} step={1}
        defaultValue={model?.input_chars ?? 24000} required />
    </label>
    <label className="ai-form-field">Output tokens
      <input type="number" name="output_tokens" min={1} max={maxOutputTokens} step={1}
        defaultValue={model?.output_tokens ?? 1024} required />
    </label>
    {purpose === 'EMBEDDING' && <label className="ai-form-field">Dimension
      <input type="number" name="dimension" min={1} max={4096} step={1}
        defaultValue={model?.dimension ?? 768} required />
    </label>}
  </Modal>;
}

function DetailDialog({ model, provider, bound, onClose, onCreateRevision }: {
  model: Model;
  provider?: Provider;
  bound: boolean;
  onClose: () => void;
  onCreateRevision: () => void;
}) {
  return <Modal
    open
    title="Chi tiết model"
    subtitle="Model revisions không chỉnh sửa trực tiếp."
    onClose={onClose}
    footer={<>
      <button type="button" className="ai-btn" onClick={onClose}>Đóng</button>
      <button type="button" className="ai-btn ai-btn-primary" onClick={onCreateRevision}>Tạo revision mới</button>
    </>}
  >
    <div>
      <h3>{model.name}</h3>
      <p className="ai-revision">{model.revision}</p>
    </div>
    <div className="ai-detail-grid ai-detail-fields">
      <div><p className="ai-small ai-muted">Provider</p><strong>{provider?.name ?? '—'}</strong></div>
      <div><p className="ai-small ai-muted">Mục đích</p><strong>{purposeLabel(model.purpose)}</strong></div>
      <div><p className="ai-small ai-muted">Input chars</p><strong>{formatNumber(model.input_chars)}</strong></div>
      <div><p className="ai-small ai-muted">Output tokens</p><strong>{formatNumber(model.output_tokens)}</strong></div>
      <div><p className="ai-small ai-muted">Dimension</p><strong>{formatNumber(model.dimension)}</strong></div>
      <div><p className="ai-small ai-muted">Slot</p><strong>{bound ? 'Đã gán' : 'Chưa gán'}</strong></div>
    </div>
    <p className="ai-small ai-muted">
      Đăng ký revision mới khi cần đổi cấu hình; revision hiện tại vẫn giữ nguyên.
    </p>
  </Modal>;
}

function DeleteDialog({ title, message, busy, error, onClose, onSubmit }: {
  title: string;
  message: string;
  busy: boolean;
  error: string;
  onClose: () => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
}) {
  return <Modal
    open
    title={title}
    subtitle="Thao tác này không thể hoàn tác."
    onClose={onClose}
    onSubmit={onSubmit}
    busy={busy}
    footer={<>
      <button type="button" className="ai-btn" onClick={onClose} disabled={busy}>Hủy</button>
      <button type="submit" className="ai-btn ai-btn-danger" disabled={busy}>Xóa</button>
    </>}
  >
    {error && <p className="ai-inline-message error" role="alert">{error}</p>}
    <p>{message}</p>
  </Modal>;
}

export function ModelManagement({ token }: { token: string }) {
  const [registry, setRegistry] = useState<Registry>();
  const [monitoring, setMonitoring] = useState<MonitoringSnapshot>();
  const [tab, setTab] = useState<Tab>('overview');
  const [contextLimitDraft, setContextLimitDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [stale, setStale] = useState(false);
  const [probeRevision, setProbeRevision] = useState<string>();
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [livePaused, setLivePaused] = useState(false);
  const [visible, setVisible] = useState(() => !document.hidden);
  const active = useRef<AbortController | null>(null);
  const tabRefs = useRef<Partial<Record<Tab, HTMLButtonElement | null>>>({});
  const previousTab = useRef<Tab>('overview');

  const reload = useCallback((signal: AbortSignal) => registryRequest<Registry>(token, signal, '/registry')
    .then(value => {
      if (signal.aborted) return;
      setRegistry(value);
      setStale(false);
      setMonitoring(snapshotFrom(value));
    }), [token]);

  useEffect(() => {
    const controller = new AbortController();
    active.current = controller;
    setRegistry(undefined);
    setMonitoring(undefined);
    setContextLimitDraft(null);
    setStale(false);
    setBusy(false);
    setStatus('');
    setError('');
    void reload(controller.signal).catch(reason => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : 'Chưa tải được cấu hình AI.');
    });
    return () => controller.abort();
  }, [reload]);

  useEffect(() => {
    const update = () => setVisible(!document.hidden);
    document.addEventListener('visibilitychange', update);
    return () => document.removeEventListener('visibilitychange', update);
  }, []);

  const acceptSnapshot = useCallback((snapshot: MonitoringSnapshot) => setMonitoring(snapshot), []);
  const authLost = useCallback((message: string) => {
    setMonitoring(undefined);
    setError(current => current || message);
  }, []);
  const live = useLivePolling({
    token,
    enabled: tab === 'live' && visible,
    paused: livePaused,
    onSnapshot: acceptSnapshot,
    onAuthLost: authLost,
  });

  useEffect(() => {
    const previous = previousTab.current;
    previousTab.current = tab;
    if (tab === 'overview' && previous !== 'overview' && registry) live.refresh();
  }, [tab, registry, live.refresh]);

  function reloadConfig() {
    const signal = active.current?.signal;
    if (busy || !signal || signal.aborted) return;
    setBusy(true);
    setError('');
    void reload(signal).then(() => {
      if (!signal.aborted) live.markFresh();
    }).catch(reason => {
      if (!signal.aborted) setError(reason instanceof Error ? reason.message : 'Chưa đọc lại được cấu hình.');
    }).finally(() => {
      if (!signal.aborted) setBusy(false);
    });
  }

  function refreshPage() {
    if (tab === 'live') live.refresh();
    else reloadConfig();
  }

  async function change(path: string, method: string, body?: object, probe = false) {
    const signal = active.current?.signal;
    if (busy || stale || !signal || signal.aborted) return false;
    setBusy(true);
    setError('');
    setStatus('');
    let written = false;
    try {
      const result = await registryRequest<Partial<AssistantSettings & { state: string }> | undefined>(
        token, signal, path, method, body,
      );
      if (signal.aborted) return false;
      written = true;
      const limit = result?.working_context_limit;
      if (path === assistantSettingsPath && limit !== undefined) {
        setRegistry(current => current && { ...current, assistant_settings: { working_context_limit: limit } });
      }
      await reload(signal);
      if (!signal.aborted) {
        live.markFresh();
        setStatus(probe ? 'Kết quả kiểm tra: ' + (result?.state ?? 'không xác định') : 'Đã lưu thay đổi.');
      }
      return !signal.aborted;
    } catch (reason) {
      if (!signal.aborted) {
        if (written) {
          setStale(true);
          setError('Đã lưu nhưng chưa đọc lại được cấu hình. Hãy đọc lại trước khi thay đổi tiếp.');
        } else {
          setError(reason instanceof Error ? reason.message : 'Không lưu được thay đổi.');
        }
      }
      return false;
    } finally {
      if (!signal.aborted) {
        if (path === assistantSettingsPath) setContextLimitDraft(null);
        setProbeRevision(undefined);
        setBusy(false);
      }
    }
  }

  function toggleSetting(field: keyof ProcessingSettings, value: boolean) {
    void change('/processing-settings', 'PATCH', { [field]: value });
  }

  function saveContext() {
    const limit = Number(contextLimitDraft ?? registry?.assistant_settings.working_context_limit);
    if (!registry || !Number.isInteger(limit) || limit < minContextLimit || limit > maxContextLimit) return;
    void change(assistantSettingsPath, 'PATCH', { working_context_limit: limit });
  }

  function probe(model: Model) {
    if (busy || stale) return;
    setProbeRevision(model.revision);
    void change(
      '/models/' + encodeURIComponent(model.purpose) + '/' + encodeURIComponent(model.revision) + '/probe',
      'POST', undefined, true,
    );
  }

  function openDialog(next: Dialog) {
    setError('');
    setStatus('');
    setDialog(next);
  }

  function submitProvider(event: FormEvent<HTMLFormElement>) {
    if (!dialog || (dialog.kind !== 'provider-add' && dialog.kind !== 'provider-edit')) return;
    const form = fields(event);
    const name = String(form.get('name') ?? '').trim();
    if (!name) return;
    const key = form.get('api_key');
    const apiKey = typeof key === 'string' && key ? key : undefined;
    if (dialog.kind === 'provider-add') {
      const endpoint = String(form.get('endpoint') ?? '').trim();
      if (!endpoint) return;
      void change('/providers', 'POST', {
        name, endpoint,
        execution: String(form.get('execution') ?? 'HOSTED'),
        protocol: String(form.get('protocol') ?? 'openai'),
        ...(apiKey ? { api_key: apiKey } : {}),
      }).then(ok => { if (ok) setDialog(null); });
      return;
    }
    const provider = registry?.providers.find(item => item.id === dialog.id);
    if (!provider) return;
    void change('/providers/' + provider.id, 'PATCH', {
      name,
      enabled: form.has('enabled'),
      ...(apiKey ? { api_key: apiKey } : form.has('clear_key') ? { api_key: null } : {}),
    }).then(ok => { if (ok) setDialog(null); });
  }

  function submitModel(event: FormEvent<HTMLFormElement>) {
    if (!dialog || (dialog.kind !== 'model-add' && dialog.kind !== 'model-revision')) return;
    const form = fields(event);
    const providerID = String(form.get('provider_id') ?? '');
    const name = String(form.get('name') ?? '').trim();
    const purpose = String(form.get('purpose') ?? '') as Purpose;
    const inputChars = Number(form.get('input_chars'));
    const outputTokens = Number(form.get('output_tokens'));
    const dimension = purpose === 'EMBEDDING' ? Number(form.get('dimension')) : null;
    if (!providerID || !name || !purposes.includes(purpose)) return;
    if (!/^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,199}$/.test(name)) return;
    if (!Number.isInteger(inputChars) || inputChars < 1 || inputChars > maxInputChars) return;
    if (!Number.isInteger(outputTokens) || outputTokens < 1 || outputTokens > maxOutputTokens) return;
    if (purpose === 'EMBEDDING' && (!Number.isInteger(dimension) || dimension! < 1 || dimension! > 4096)) return;
    void change('/models', 'POST', {
      provider_id: providerID, name, purpose, dimension, input_chars: inputChars, output_tokens: outputTokens,
    }).then(ok => { if (ok) setDialog(null); });
  }

  function submitDelete(event: FormEvent<HTMLFormElement>) {
    if (!dialog || (dialog.kind !== 'provider-delete' && dialog.kind !== 'model-delete')) return;
    event.preventDefault();
    const path = dialog.kind === 'provider-delete'
      ? '/providers/' + dialog.id
      : '/models/' + dialog.id;
    void change(path, 'DELETE').then(ok => { if (ok) setDialog(null); });
  }

  function onTabKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    const index = tabs.findIndex(item => item.id === tab);
    const next = event.key === 'Home' ? 0
      : event.key === 'End' ? tabs.length - 1
        : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    event.preventDefault();
    setTab(tabs[next].id);
    tabRefs.current[tabs[next].id]?.focus();
  }

  const dialogProvider = dialog && (dialog.kind === 'provider-edit' || dialog.kind === 'provider-delete')
    ? registry?.providers.find(provider => provider.id === dialog.id)
    : undefined;
  const dialogModel = dialog && (dialog.kind === 'model-revision' || dialog.kind === 'model-detail' || dialog.kind === 'model-delete')
    ? registry?.models.find(model => model.revision === dialog.id)
    : undefined;
  const dialogModelProvider = dialogModel
    ? registry?.providers.find(provider => provider.id === dialogModel.provider_id)
    : undefined;
  const dialogModelBound = Boolean(dialogModel && registry?.slots.some(slot => slot.revision === dialogModel.revision));

  return <section className="ai-control-center" aria-labelledby="ai-management">
    <header className="ai-page-header">
      <div>
        <div className="ai-eyebrow">OPENDX-OS / QUẢN TRỊ AI</div>
        <h1 id="ai-management">AI Control Center</h1>
        <p>Quản lý mô hình, chính sách dữ liệu và theo dõi hoạt động AI.</p>
      </div>
      <div className="ai-header-actions">
        <button type="button" className="ai-btn" onClick={refreshPage}
          disabled={busy || (!registry && !error) || (tab === 'live' && live.refreshing)}>
          <Icon name="refresh" />Làm mới
        </button>
      </div>
    </header>

    <nav className="ai-tabs" role="tablist" aria-label="Quản trị AI" onKeyDown={onTabKeyDown}>
      {tabs.map(item => <button
        key={item.id}
        ref={element => { tabRefs.current[item.id] = element; }}
        type="button"
        role="tab"
        id={'ai-tab-' + item.id}
        aria-controls={'ai-panel-' + item.id}
        aria-selected={tab === item.id}
        tabIndex={tab === item.id ? 0 : -1}
        onClick={() => setTab(item.id)}
      >
        <Icon name={item.icon} />{item.label}
      </button>)}
    </nav>

    {error && <p className="ai-page-error" role="alert">{error}</p>}
    {stale && <div className="ai-stale" role="status">
      <span>Cấu hình có thể đã cũ. Hãy đọc lại trước khi thay đổi tiếp.</span>
      <button type="button" className="ai-btn ai-btn-small" disabled={busy} onClick={reloadConfig}>
        Đọc lại cấu hình
      </button>
    </div>}
    {status && <p className="ai-page-status" role="status">{status}</p>}
    {!registry && !error && <p className="ai-page-status" role="status">Đang tải cấu hình…</p>}

    {registry && <>
      <div id="ai-panel-overview" role="tabpanel" aria-labelledby="ai-tab-overview" hidden={tab !== 'overview'}>
        <OverviewTab registry={registry} snapshot={monitoring}
          stale={live.state === 'stale'} lastUpdated={monitoring?.refreshedAt}
          onManageModels={() => setTab('models')} onOpenLive={() => setTab('live')} />
      </div>
      <div id="ai-panel-models" role="tabpanel" aria-labelledby="ai-tab-models" hidden={tab !== 'models'}>
        <ModelsTab
          registry={registry}
          busy={busy}
          stale={stale}
          probeRevision={probeRevision}
          onAddProvider={() => openDialog({ kind: 'provider-add' })}
          onEditProvider={provider => openDialog({ kind: 'provider-edit', id: provider.id })}
          onDeleteProvider={provider => openDialog({ kind: 'provider-delete', id: provider.id })}
          onAddModel={() => openDialog({ kind: 'model-add' })}
          onProbe={probe}
          onDetail={model => openDialog({ kind: 'model-detail', id: model.revision })}
          onDeleteModel={model => openDialog({ kind: 'model-delete', id: model.revision })}
          onSlotChange={(purpose, revision) => void change('/slots/' + purpose, 'PUT', { revision: revision || null })}
        />
      </div>
      <div id="ai-panel-live" role="tabpanel" aria-labelledby="ai-tab-live" hidden={tab !== 'live'}>
        <LiveTab
          snapshot={monitoring}
          polling={live.state}
          error={live.error}
          refreshing={live.refreshing}
          paused={livePaused}
          lastUpdated={monitoring?.refreshedAt}
          onTogglePause={() => setLivePaused(current => !current)}
          onRefresh={live.refresh}
        />
      </div>
      <div id="ai-panel-policies" role="tabpanel" aria-labelledby="ai-tab-policies" hidden={tab !== 'policies'}>
        <PoliciesTab
          registry={registry}
          locked={busy || stale}
          contextLimitDraft={contextLimitDraft}
          onContextDraft={setContextLimitDraft}
          onSaveContext={saveContext}
          onToggle={toggleSetting}
        />
      </div>
      <div id="ai-panel-knowledge" role="tabpanel" aria-labelledby="ai-tab-knowledge" hidden={tab !== 'knowledge'}>
        <KnowledgeTab token={token} />
      </div>
    </>}

    <footer className="ai-page-footer">
      OpenDX-OS <span>·</span> AI Administration <span>·</span> Model Gateway snapshot
    </footer>

    {(dialog?.kind === 'provider-add' || (dialog?.kind === 'provider-edit' && dialogProvider)) && <ProviderDialog
      provider={dialog?.kind === 'provider-edit' ? dialogProvider : undefined}
      protocols={registry?.protocols ?? []}
      busy={busy}
      error={error}
      onClose={() => setDialog(null)}
      onSubmit={submitProvider}
    />}
    {(dialog?.kind === 'model-add' || (dialog?.kind === 'model-revision' && dialogModel)) && <ModelDialog
      model={dialog?.kind === 'model-revision' ? dialogModel : undefined}
      providers={registry?.providers ?? []}
      protocols={registry?.protocols ?? []}
      busy={busy}
      error={error}
      onClose={() => setDialog(null)}
      onSubmit={submitModel}
    />}
    {dialog?.kind === 'model-detail' && dialogModel && <DetailDialog
      model={dialogModel}
      provider={dialogModelProvider}
      bound={dialogModelBound}
      onClose={() => setDialog(null)}
      onCreateRevision={() => setDialog({ kind: 'model-revision', id: dialogModel.revision })}
    />}
    {dialog?.kind === 'provider-delete' && dialogProvider && <DeleteDialog
      title="Xác nhận xóa provider"
      message={`Bạn có muốn xóa provider ${dialogProvider.name}? Provider đang được tham chiếu sẽ không thể xóa.`}
      busy={busy}
      error={error}
      onClose={() => setDialog(null)}
      onSubmit={submitDelete}
    />}
    {dialog?.kind === 'model-delete' && dialogModel && <DeleteDialog
      title="Xác nhận xóa model"
      message={`Bạn có muốn xóa model ${dialogModel.name} (${dialogModel.revision.slice(0, 8)})? Revision đang được tham chiếu sẽ không thể xóa.`}
      busy={busy}
      error={error}
      onClose={() => setDialog(null)}
      onSubmit={submitDelete}
    />}
  </section>;
}
