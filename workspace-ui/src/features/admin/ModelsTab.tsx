// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { Icon, Pill, SectionHead } from './ai-center-ui';
import {
  deploymentScope, deploymentSummary, deploymentsFor, formatNumber, purposes, purposeLabel,
  registryDeployments, slotDisplay,
} from './ai-center-types';
import type { Model, ProbeTarget, Provider, Purpose, Registry } from './ai-center-types';

export function ModelsTab({
  registry, busy, stale, probe,
  onAddProvider, onEditProvider, onDeleteProvider, onAddModel, onProbe, onDetail, onDeleteModel, onSlotChange,
}: {
  registry: Registry;
  busy: boolean;
  stale: boolean;
  probe?: ProbeTarget;
  onAddProvider: () => void;
  onEditProvider: (provider: Provider) => void;
  onDeleteProvider: (provider: Provider) => void;
  onAddModel: () => void;
  onProbe: (model: Model) => void;
  onDetail: (model: Model) => void;
  onDeleteModel: (model: Model) => void;
  onSlotChange: (purpose: Purpose, revision: string) => void;
}) {
  const locked = busy || stale;

  return <div className="ai-panel">
    <SectionHead
      title="Models & Providers"
      description="Quản lý nhà cung cấp và các phiên bản model đã đăng ký."
    />

    <section>
      <div className="ai-section-title">
        <h3>Nhà cung cấp <span className="ai-muted">({registry.providers.length})</span></h3>
        <button type="button" className="ai-btn ai-btn-primary" onClick={onAddProvider} disabled={locked}>
          <Icon name="plus" />Thêm provider
        </button>
      </div>
      {registry.providers.length === 0
        ? <p className="ai-muted">Chưa có provider. Thêm provider trước khi đăng ký model.</p>
        : <div className="ai-provider-grid">
          {registry.providers.map(provider => {
            const modelCount = registryDeployments(registry)
              .filter(row => row.provider_id === provider.id).length;
            return <article className="ai-card ai-provider" key={provider.id}
              aria-label={`Provider ${provider.name}`}>
              <div className="ai-provider-top">
                <span className="ai-symbol ai-provider-symbol">{provider.name.slice(0, 1).toUpperCase()}</span>
                <div className="ai-grow">
                  <h3>{provider.name}</h3>
                  <p className="ai-small ai-muted">
                    {provider.execution === 'HOSTED' ? 'Hosted' : 'Local'} · {provider.protocol}
                  </p>
                </div>
                <Pill tone={provider.enabled ? 'success' : 'off'}>{provider.enabled ? 'Đang bật' : 'Tắt'}</Pill>
              </div>
              <p className="ai-endpoint">{provider.endpoint}</p>
              <div className="ai-provider-foot">
                <span className="ai-small ai-muted">
                  <Icon name="key" />{provider.has_api_key ? 'API key đã cấu hình' : 'Chưa cấu hình API key'} · {modelCount} model
                </span>
                <div className="ai-actions">
                  <button type="button" className="ai-btn ai-btn-small" disabled={locked}
                    onClick={() => onEditProvider(provider)}>Chỉnh sửa</button>
                  <button type="button" className="ai-btn ai-btn-small ai-btn-danger" disabled={locked}
                    onClick={() => onDeleteProvider(provider)}>Xóa</button>
                </div>
              </div>
            </article>;
          })}
        </div>}
    </section>

    <article className="ai-card ai-table-card">
      <div className="ai-table-heading">
        <div>
          <h3>Model Registry</h3>
          <p className="ai-small ai-muted">Mỗi cấu hình là một revision bất biến.</p>
        </div>
        <button type="button" className="ai-btn ai-btn-primary" onClick={onAddModel}
          disabled={locked || registry.providers.length === 0}>
          <Icon name="plus" />Đăng ký model
        </button>
      </div>
      <div className="ai-table-scroll">
        <table className="ai-table">
          <thead>
            <tr>
              <th>Model / Revision</th>
              <th>Deployments</th>
              <th>Mục đích</th>
              <th className="ai-num">Input chars</th>
              <th className="ai-num">Output tokens</th>
              <th className="ai-num">Dimension</th>
              <th>Slot</th>
              <th>Thao tác</th>
            </tr>
          </thead>
          <tbody>
            {registry.models.length === 0
              ? <tr><td colSpan={8} className="ai-empty-row">Chưa đăng ký model.</td></tr>
              : registry.models.map(model => {
                const active = deploymentsFor(registry, model.revision);
                const scope = deploymentScope(active);
                const aliases = active.filter(row => row.model_name);
                const title = active.length === 0
                  ? 'Không có deployment đang bật cho revision này.'
                  : active.map(row => row.model_name
                    ? `${row.provider.name} · ${row.model_name}`
                    : row.provider.name).join(', ')
                    + (aliases.length > 0 ? ' — có model_name override' : '');
                const bound = registry.slots.some(slot => slot.purpose === model.purpose && slot.revision === model.revision);
                return <tr key={model.revision}>
                  <td className="ai-model-cell" title={model.revision}>
                    {model.name}
                    <span className="ai-subline">{model.revision.slice(0, 8)}</span>
                  </td>
                  <td className="ai-deployment-cell" title={title}>
                    {active.length === 0
                      ? <Pill tone="off">0 đang bật</Pill>
                      : <div className="ai-deployment-cell-line">
                        {active.length === 1
                          ? <strong>{active[0].provider.name}</strong>
                          : <strong>{active.length} đang bật</strong>}
                        <Pill tone={scope === 'LOCAL' ? 'off' : 'pending'}>{scope}</Pill>
                        {aliases.length > 0 && <Pill tone="warning" title="Có model_name override">alias</Pill>}
                      </div>}
                  </td>
                  <td>{purposeLabel(model.purpose)}</td>
                  <td className="ai-num">{formatNumber(model.input_chars)}</td>
                  <td className="ai-num">{formatNumber(model.output_tokens)}</td>
                  <td className="ai-num">{formatNumber(model.dimension)}</td>
                  <td><Pill tone={bound ? 'success' : 'off'}>{bound ? 'Đã gán' : 'Chưa gán'}</Pill></td>
                  <td>
                    <div className="ai-actions">
                      <button type="button" className="ai-btn ai-btn-small" disabled={locked}
                        onClick={() => onProbe(model)}>
                        <Icon name="flask" />{probe?.revision === model.revision && !probe.deploymentId
                          ? 'Đang kiểm tra…' : 'Probe'}
                      </button>
                      <button type="button" className="ai-btn ai-btn-small" disabled={locked}
                        onClick={() => onDetail(model)}>Chi tiết</button>
                      <button type="button" className="ai-btn ai-btn-small ai-btn-danger" disabled={locked}
                        onClick={() => onDeleteModel(model)}>Xóa</button>
                    </div>
                  </td>
                </tr>;
              })}
          </tbody>
        </table>
      </div>
      <div className="ai-table-footer">{registry.models.length} model revisions</div>
    </article>

    <section>
      <div className="ai-section-title">
        <h3>Model slots</h3>
        <p className="ai-small ai-muted">Chọn phiên bản đang phục vụ từng mục đích</p>
      </div>
      <div className="ai-slots ai-slot-controls">
        {purposes.map(purpose => {
          const slot = slotDisplay(registry, purpose);
          const summaryTitle = slot.deployments.length === 0
            ? 'Không có deployment đang bật cho revision này.'
            : slot.deployments.map(row => row.model_name
              ? `${row.provider.name} · ${row.model_name}`
              : row.provider.name).join(', ');
          return <article className="ai-card ai-slot" key={purpose}
            aria-label={`Model slot ${purposeLabel(purpose)}`}>
            <div className="ai-slot-top">
              <strong>{purposeLabel(purpose)}</strong>
              {slot.model && <Pill tone={slot.active ? 'success' : 'off'}>
                {slot.active ? 'Đang sử dụng' : 'Không khả dụng'}
              </Pill>}
            </div>
            <label className="ai-form-field">
              Model đang hoạt động
              <select
                value={slot.revision ?? ''}
                disabled={locked}
                onChange={event => onSlotChange(purpose, event.target.value)}
              >
                <option value="">Tắt</option>
                {registry.models.filter(model => model.purpose === purpose).map(model =>
                  <option key={model.revision} value={model.revision}>
                    {model.name}
                  </option>)}
              </select>
            </label>
            <p className="ai-small ai-muted ai-deployment-summary" title={summaryTitle}>
              {slot.model ? deploymentSummary(slot.deployments) : 'Chưa cấu hình'}
            </p>
          </article>;
        })}
      </div>
    </section>
  </div>;
}
