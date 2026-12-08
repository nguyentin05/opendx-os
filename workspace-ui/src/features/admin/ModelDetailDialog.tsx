// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { useState } from 'react';
import { Icon, Modal, Pill } from './ai-center-ui';
import {
  deploymentStatus, formatNumber, purposeLabel, revisionDeployments,
} from './ai-center-types';
import type {
  Deployment, DeploymentChanges, DeploymentDraft, DeploymentStatus, Model, ProbeTarget,
  Provider, Registry,
} from './ai-center-types';

const statusLabels: Record<DeploymentStatus, string> = {
  ACTIVE: 'Đang bật',
  DISABLED: 'Đã tắt',
  PROVIDER_DISABLED: 'Provider đang tắt',
  PROVIDER_MISSING: 'Provider đã xóa',
};

function probeTitle(status: DeploymentStatus): string | undefined {
  if (status === 'DISABLED') return 'Bật deployment để kiểm tra.';
  if (status === 'PROVIDER_DISABLED') return 'Provider đang tắt.';
  if (status === 'PROVIDER_MISSING') return 'Provider đã xóa.';
  return undefined;
}

function protocolCompatible(provider: Provider, model: Model): boolean {
  return (provider.protocol === 'openai') !== (model.purpose === 'RERANKER');
}

function optionalLimit(value: string): number | null | undefined {
  const trimmed = value.trim();
  if (trimmed === '') return null;
  const parsed = Number(trimmed);
  if (!Number.isInteger(parsed) || parsed <= 0) return undefined;
  return parsed;
}

function DeploymentForm({
  providers, fixedName, submitting, onCancel, onSubmit,
}: {
  providers: Provider[];
  fixedName: boolean;
  submitting: boolean;
  onCancel: () => void;
  onSubmit: (draft: DeploymentDraft) => void;
}) {
  const [providerId, setProviderId] = useState(providers[0]?.id ?? '');
  const [modelName, setModelName] = useState('');
  const [weight, setWeight] = useState('1');
  const [priority, setPriority] = useState('0');
  const [rpm, setRpm] = useState('');
  const [tpm, setTpm] = useState('');
  const [invalid, setInvalid] = useState(false);

  function submit() {
    const weightValue = Number(weight);
    const priorityValue = Number(priority);
    const rpmValue = optionalLimit(rpm);
    const tpmValue = optionalLimit(tpm);
    if (
      !providerId || !Number.isInteger(weightValue) || weightValue < 1
      || !Number.isInteger(priorityValue)
      || rpmValue === undefined || tpmValue === undefined
    ) {
      setInvalid(true);
      return;
    }
    const draft: DeploymentDraft = {
      provider_id: providerId,
      weight: weightValue,
      priority: priorityValue,
      rpm: rpmValue,
      tpm: tpmValue,
    };
    const trimmedName = modelName.trim();
    if (trimmedName) draft.model_name = trimmedName;
    setInvalid(false);
    onSubmit(draft);
  }

  return <div role="group" aria-label="Thêm deployment" className="ai-deployment-form">
    <label>
      Provider
      <select
        autoFocus
        value={providerId}
        disabled={submitting}
        onChange={event => setProviderId(event.target.value)}
      >
        {providers.map(provider => <option key={provider.id} value={provider.id}>
          {provider.name}{provider.enabled ? '' : ' (đang tắt)'}
        </option>)}
      </select>
    </label>
    {!fixedName && <label>
      Model name tại provider (tùy chọn)
      <input
        value={modelName}
        maxLength={256}
        disabled={submitting}
        onChange={event => setModelName(event.target.value)}
      />
    </label>}
    <div className="ai-deployment-form-grid">
      <label>
        Weight
        <input
          type="number" min={1} step={1} value={weight}
          disabled={submitting}
          onChange={event => setWeight(event.target.value)}
        />
      </label>
      <label>
        Priority
        <input
          type="number" step={1} value={priority}
          disabled={submitting}
          onChange={event => setPriority(event.target.value)}
        />
      </label>
      <label>
        RPM (tùy chọn)
        <input
          type="number" min={1} step={1} value={rpm}
          disabled={submitting}
          onChange={event => setRpm(event.target.value)}
        />
      </label>
      <label>
        TPM (tùy chọn)
        <input
          type="number" min={1} step={1} value={tpm}
          disabled={submitting}
          onChange={event => setTpm(event.target.value)}
        />
      </label>
    </div>
    {invalid && <p className="ai-small ai-inline-message error" role="alert">
      Weight và priority phải là số nguyên; RPM/TPM phải là số nguyên dương hoặc để trống.
    </p>}
    <div className="ai-deployment-actions">
      <button type="button" className="ai-btn ai-btn-small" disabled={submitting} onClick={onCancel}>
        Hủy
      </button>
      <button type="button" className="ai-btn ai-btn-small ai-btn-primary" disabled={submitting} onClick={submit}>
        Lưu deployment
      </button>
    </div>
  </div>;
}

function EditDeploymentForm({
  deployment, fixedName, submitting, onCancel, onSubmit,
}: {
  deployment: Deployment;
  fixedName: boolean;
  submitting: boolean;
  onCancel: () => void;
  onSubmit: (changes: DeploymentChanges) => void;
}) {
  const [modelName, setModelName] = useState(deployment.model_name ?? '');
  const [weight, setWeight] = useState(String(deployment.weight));
  const [priority, setPriority] = useState(String(deployment.priority));
  const [rpm, setRpm] = useState(deployment.rpm == null ? '' : String(deployment.rpm));
  const [tpm, setTpm] = useState(deployment.tpm == null ? '' : String(deployment.tpm));
  const [invalid, setInvalid] = useState(false);

  function submit() {
    const weightValue = Number(weight);
    const priorityValue = Number(priority);
    const rpmValue = optionalLimit(rpm);
    const tpmValue = optionalLimit(tpm);
    if (
      !Number.isInteger(weightValue) || weightValue < 1 || !Number.isInteger(priorityValue)
      || rpmValue === undefined || tpmValue === undefined
    ) {
      setInvalid(true);
      return;
    }
    const changes: DeploymentChanges = {
      weight: weightValue,
      priority: priorityValue,
      // An EMBEDDING deployment keeps the revision's model; the API refuses a name.
      ...(!fixedName && { model_name: modelName.trim() === '' ? null : modelName.trim() }),
    };
    if (rpmValue !== null) changes.rpm = rpmValue;
    if (tpmValue !== null) changes.tpm = tpmValue;
    setInvalid(false);
    onSubmit(changes);
  }

  return <div role="group" aria-label="Sửa deployment" className="ai-deployment-form">
    <p className="ai-small ai-muted">
      Để trống RPM/TPM để giữ giới hạn hiện tại; API chưa hỗ trợ xóa giới hạn.
    </p>
    {!fixedName && <label>
      Model name tại provider (tùy chọn)
      <input
        value={modelName}
        maxLength={256}
        disabled={submitting}
        onChange={event => setModelName(event.target.value)}
      />
    </label>}
    <div className="ai-deployment-form-grid">
      <label>
        Weight
        <input
          type="number" min={1} step={1} value={weight}
          disabled={submitting}
          onChange={event => setWeight(event.target.value)}
        />
      </label>
      <label>
        Priority
        <input
          type="number" step={1} value={priority}
          disabled={submitting}
          onChange={event => setPriority(event.target.value)}
        />
      </label>
      <label>
        RPM (tùy chọn)
        <input
          type="number" min={1} step={1} value={rpm}
          disabled={submitting}
          onChange={event => setRpm(event.target.value)}
        />
      </label>
      <label>
        TPM (tùy chọn)
        <input
          type="number" min={1} step={1} value={tpm}
          disabled={submitting}
          onChange={event => setTpm(event.target.value)}
        />
      </label>
    </div>
    {invalid && <p className="ai-small ai-inline-message error" role="alert">
      Weight và priority phải là số nguyên; RPM/TPM phải là số nguyên dương hoặc để trống.
    </p>}
    <div className="ai-deployment-actions">
      <button type="button" className="ai-btn ai-btn-small" disabled={submitting} onClick={onCancel}>
        Hủy
      </button>
      <button type="button" className="ai-btn ai-btn-small ai-btn-primary" disabled={submitting} onClick={submit}>
        Lưu deployment
      </button>
    </div>
  </div>;
}

export function ModelDetailDialog({
  model, registry, bound, locked, error, status, probe,
  onClose, onCreateRevision, onProbeDeployment, onAddDeployment,
  onUpdateDeployment, onToggleDeployment, onDeleteDeployment,
}: {
  model: Model;
  registry: Registry;
  bound: boolean;
  locked: boolean;
  error: string;
  status: string;
  probe?: ProbeTarget;
  onClose: () => void;
  onCreateRevision: () => void;
  onProbeDeployment: (model: Model, deploymentId: string) => void;
  onAddDeployment: (draft: DeploymentDraft) => Promise<boolean>;
  onUpdateDeployment: (id: string, changes: DeploymentChanges) => Promise<boolean>;
  onToggleDeployment: (id: string, enabled: boolean) => Promise<boolean>;
  onDeleteDeployment: (id: string) => Promise<boolean>;
}) {
  const [adding, setAdding] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const deployments = revisionDeployments(registry, model.revision);
  const activeDeployments = deployments.filter(
    deployment => deploymentStatus(registry, deployment) === 'ACTIVE',
  );
  const providers = new Map(registry.providers.map(provider => [provider.id, provider]));
  const attached = new Set(deployments.map(deployment => deployment.provider_id));
  const availableProviders = registry.providers.filter(
    provider => !attached.has(provider.id) && protocolCompatible(provider, model),
  );
  // The API refuses a second EMBEDDING deployment; vectors of one index come from one model.
  const embeddingFull = model.purpose === 'EMBEDDING' && deployments.length > 0;

  async function add(draft: DeploymentDraft) {
    setSubmitting(true);
    try {
      if (await onAddDeployment(draft)) setAdding(false);
    } finally {
      setSubmitting(false);
    }
  }

  return <Modal
    open
    wide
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
      <div><p className="ai-small ai-muted">Mục đích</p><strong>{purposeLabel(model.purpose)}</strong></div>
      <div><p className="ai-small ai-muted">Input chars</p><strong>{formatNumber(model.input_chars)}</strong></div>
      <div><p className="ai-small ai-muted">Output tokens</p><strong>{formatNumber(model.output_tokens)}</strong></div>
      <div><p className="ai-small ai-muted">Dimension</p><strong>{formatNumber(model.dimension)}</strong></div>
      <div><p className="ai-small ai-muted">Slot</p><strong>{bound ? 'Đã gán' : 'Chưa gán'}</strong></div>
    </div>
    <p className="ai-small ai-muted">
      Đăng ký revision mới khi cần đổi cấu hình; revision hiện tại vẫn giữ nguyên.
    </p>

    <section className="ai-deployment-section">
      <div className="ai-deployment-section-head">
        <h3>Deployments</h3>
        <button
          type="button"
          className="ai-btn ai-btn-small"
          disabled={locked || adding || availableProviders.length === 0 || embeddingFull}
          onClick={() => setAdding(true)}
        >
          <Icon name="plus" />Thêm deployment
        </button>
      </div>
      <p className="ai-small ai-muted">
        Priority nhỏ hơn được thử trước; weight cân bằng tải giữa các deployment khả dụng.
      </p>
      {embeddingFull && <p className="ai-small ai-muted">
        Model embedding chỉ có một deployment: mọi vector của chỉ mục phải từ cùng một model.
        Muốn đổi host, xoá deployment này rồi thêm deployment mới; muốn đổi model, tạo revision mới.
      </p>}
      {!embeddingFull && !adding && availableProviders.length === 0 && deployments.length > 0
        && <p className="ai-small ai-muted">
          Không còn provider tương thích chưa được gắn vào revision này.
        </p>}
      {adding && <DeploymentForm
        providers={availableProviders}
        fixedName={model.purpose === 'EMBEDDING'}
        submitting={submitting}
        onCancel={() => setAdding(false)}
        onSubmit={add}
      />}
      <div className="ai-deployment-list">
        {deployments.length === 0
          ? <p className="ai-small ai-muted">Chưa có deployment.</p>
          : deployments.map(deployment => (
            <DeploymentRow
              key={deployment.id}
              deployment={deployment}
              provider={providers.get(deployment.provider_id)}
              registry={registry}
              model={model}
              locked={locked}
              busyProbe={probe?.revision === model.revision && probe.deploymentId === deployment.id}
              onProbe={onProbeDeployment}
              onUpdateDeployment={onUpdateDeployment}
              onToggleDeployment={onToggleDeployment}
              onDeleteDeployment={onDeleteDeployment}
              soleActive={activeDeployments.length === 1
                && deploymentStatus(registry, deployment) === 'ACTIVE'}
            />
          ))}
      </div>
    </section>

    {error && <p className="ai-inline-message error" role="alert">{error}</p>}
    {status && <p className="ai-page-status" role="status">{status}</p>}
  </Modal>;
}

function DeploymentRow({
  deployment, provider, registry, model, locked, busyProbe, onProbe,
  onUpdateDeployment, onToggleDeployment, onDeleteDeployment, soleActive,
}: {
  deployment: Deployment;
  provider?: Provider;
  registry: Registry;
  model: Model;
  locked: boolean;
  busyProbe: boolean;
  onProbe: (model: Model, deploymentId: string) => void;
  onUpdateDeployment: (id: string, changes: DeploymentChanges) => Promise<boolean>;
  onToggleDeployment: (id: string, enabled: boolean) => Promise<boolean>;
  onDeleteDeployment: (id: string) => Promise<boolean>;
  soleActive: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const state = deploymentStatus(registry, deployment);

  async function save(changes: DeploymentChanges) {
    setSubmitting(true);
    try {
      if (await onUpdateDeployment(deployment.id, changes)) setEditing(false);
    } finally {
      setSubmitting(false);
    }
  }

  async function remove() {
    setSubmitting(true);
    try {
      if (await onDeleteDeployment(deployment.id)) setConfirmDelete(false);
    } finally {
      setSubmitting(false);
    }
  }

  return <article
    className={'ai-deployment-row' + (state === 'ACTIVE' ? '' : ' is-inactive')}
    aria-label={`Deployment ${provider?.name ?? deployment.provider_id}`}
  >
    <div className="ai-deployment-head">
      <strong>{provider?.name ?? deployment.provider_id}</strong>
      {provider && <Pill tone={provider.execution === 'HOSTED' ? 'pending' : 'off'}>
        {provider.execution}
      </Pill>}
      <Pill tone={state === 'ACTIVE' ? 'success' : 'off'}>{statusLabels[state]}</Pill>
    </div>
    {editing
      ? <EditDeploymentForm
        deployment={deployment}
        fixedName={model.purpose === 'EMBEDDING'}
        submitting={submitting}
        onCancel={() => setEditing(false)}
        onSubmit={save}
      />
      : <>
        <div className="ai-deployment-meta">
          <div>
            <p className="ai-small ai-muted">Model name</p>
            <strong>{deployment.model_name ?? 'Theo tên revision'}</strong>
          </div>
          <div><p className="ai-small ai-muted">Weight</p><strong>{formatNumber(deployment.weight)}</strong></div>
          <div><p className="ai-small ai-muted">Priority</p><strong>{formatNumber(deployment.priority)}</strong></div>
          <div><p className="ai-small ai-muted">RPM</p><strong>{formatNumber(deployment.rpm)}</strong></div>
          <div><p className="ai-small ai-muted">TPM</p><strong>{formatNumber(deployment.tpm)}</strong></div>
        </div>
        <div className="ai-deployment-actions">
          <button
            type="button"
            className="ai-btn ai-btn-small"
            disabled={locked || state !== 'ACTIVE'}
            title={probeTitle(state)}
            onClick={() => onProbe(model, deployment.id)}
          >
            <Icon name="flask" />{busyProbe ? 'Đang kiểm tra…' : 'Probe'}
          </button>
          <button
            type="button"
            className="ai-btn ai-btn-small"
            disabled={locked}
            onClick={() => setEditing(true)}
          >
            Sửa
          </button>
          <label className="ai-switch">
            <input
              type="checkbox"
              role="switch"
              aria-label={`Bật deployment ${provider?.name ?? deployment.provider_id}`}
              checked={deployment.enabled}
              disabled={locked}
              onChange={() => void onToggleDeployment(deployment.id, !deployment.enabled)}
            />
            <span aria-hidden="true" />
          </label>
          <button
            type="button"
            className="ai-btn ai-btn-small ai-btn-danger"
            disabled={locked}
            onClick={() => setConfirmDelete(true)}
          >
            Xóa
          </button>
        </div>
        {confirmDelete && <div role="group" aria-label="Xác nhận xóa deployment" className="ai-deployment-confirm">
          <p className="ai-small">
            Xóa deployment {provider?.name ?? deployment.provider_id}?
            {soleActive && ' Đây là deployment đang bật cuối cùng; slot sẽ không khả dụng.'}
          </p>
          <div className="ai-deployment-actions">
            <button
              type="button"
              className="ai-btn ai-btn-small"
              disabled={submitting}
              onClick={() => setConfirmDelete(false)}
            >
              Hủy
            </button>
            <button
              type="button"
              className="ai-btn ai-btn-small ai-btn-danger"
              disabled={submitting}
              onClick={remove}
            >
              Xác nhận xóa
            </button>
          </div>
        </div>}
      </>}
  </article>;
}
