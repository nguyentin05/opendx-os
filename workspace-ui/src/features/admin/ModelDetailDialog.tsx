// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { Icon, Modal, Pill } from './ai-center-ui';
import {
  deploymentStatus, formatNumber, purposeLabel, revisionDeployments,
} from './ai-center-types';
import type {
  DeploymentStatus, Model, ProbeTarget, Registry,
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

export function ModelDetailDialog({
  model, registry, bound, locked, error, status, probe,
  onClose, onCreateRevision, onProbeDeployment,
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
}) {
  const deployments = revisionDeployments(registry, model.revision);
  const providers = new Map(registry.providers.map(provider => [provider.id, provider]));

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
      </div>
      <p className="ai-small ai-muted">
        Priority nhỏ hơn được thử trước; weight cân bằng tải giữa các deployment khả dụng.
      </p>
      <div className="ai-deployment-list">
        {deployments.length === 0
          ? <p className="ai-small ai-muted">Chưa có deployment.</p>
          : deployments.map(deployment => {
            const provider = providers.get(deployment.provider_id);
            const state = deploymentStatus(registry, deployment);
            const busyProbe = probe?.revision === model.revision
              && probe.deploymentId === deployment.id;
            return <article
              key={deployment.id}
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
                  onClick={() => onProbeDeployment(model, deployment.id)}
                >
                  <Icon name="flask" />{busyProbe ? 'Đang kiểm tra…' : 'Probe'}
                </button>
              </div>
            </article>;
          })}
      </div>
    </section>

    {error && <p className="ai-inline-message error" role="alert">{error}</p>}
    {status && <p className="ai-page-status" role="status">{status}</p>}
  </Modal>;
}
