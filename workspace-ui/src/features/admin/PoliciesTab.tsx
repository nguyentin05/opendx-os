// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import type { FormEvent } from 'react';
import { Icon, SectionHead } from './ai-center-ui';
import {
  activeBinding, formatNumber, maxContextLimit, minContextLimit, purposes,
} from './ai-center-types';
import type { ProcessingSettings, Registry } from './ai-center-types';

function KnowledgeSettings({ registry, locked, onToggle }: {
  registry: Registry; locked: boolean;
  onToggle: (field: keyof ProcessingSettings, value: boolean) => void;
}) {
  const settings = registry.processing_settings;
  const deployments = activeBinding(registry, 'EMBEDDING')?.deployments ?? [];
  const hostedEmbedding = deployments.some(row => row.provider.execution === 'HOSTED');
  const localEmbedding = deployments.some(row => row.provider.execution === 'LOCAL');
  const warnings = [
    ...(!settings.allow_hosted_personal && hostedEmbedding && !localEmbedding
      ? ['Tài liệu cá nhân đang chờ: bật Tri thức cá nhân để gửi tài liệu cá nhân tới mô hình bên ngoài.']
      : []),
    ...(!settings.allow_hosted_application && hostedEmbedding && !localEmbedding
      ? ['Tài liệu ứng dụng đang chờ: bật Tri thức ứng dụng để gửi tài liệu ứng dụng tới mô hình bên ngoài.']
      : []),
  ];
  return <section aria-label="Chính sách tri thức">
    <div className="ai-policy-row">
      <div>
        <strong>Tri thức cá nhân</strong>
        <p>Cho phép xử lý dữ liệu trong thư viện cá nhân.</p>
      </div>
      <label className="ai-switch">
        <input
          type="checkbox"
          aria-label="Tri thức cá nhân"
          checked={settings.allow_hosted_personal}
          disabled={locked}
          onChange={() => onToggle('allow_hosted_personal', !settings.allow_hosted_personal)}
        />
        <span aria-hidden="true" />
      </label>
    </div>
    <div className="ai-policy-row">
      <div>
        <strong>Tri thức ứng dụng</strong>
        <p>Cho phép xử lý tài liệu thuộc các ứng dụng.</p>
      </div>
      <label className="ai-switch">
        <input
          type="checkbox"
          aria-label="Tri thức ứng dụng"
          checked={settings.allow_hosted_application}
          disabled={locked}
          onChange={() => onToggle('allow_hosted_application', !settings.allow_hosted_application)}
        />
        <span aria-hidden="true" />
      </label>
    </div>
    <p className="ai-small ai-muted ai-policy-explanation">
      Câu hỏi không cần phê duyệt riêng khi đã chọn mô hình bên ngoài. Mô hình nội bộ không cần
      cấu hình tri thức này. Mỗi lựa chọn áp dụng cho mọi mục đích và mọi ứng dụng.
    </p>
    {warnings.length > 0 && <ul className="ai-warning-list">
      {warnings.map(text => <li key={text}>{text}</li>)}
    </ul>}
  </section>;
}

function HostedNotice({ registry }: { registry: Registry }) {
  const hosted = purposes
    .flatMap(purpose => activeBinding(registry, purpose)?.deployments ?? [])
    .filter(row => row.provider.execution === 'HOSTED');
  return <section aria-label="Thông báo mô hình bên ngoài" className="ai-notice">
    <Icon name="shield" />
    <p>{hosted.length === 0
      ? 'Mô hình nội bộ không cần phê duyệt gửi dữ liệu.'
      : <>Prompt và tài liệu được bật sẽ được gửi tới {[...new Set(hosted.map(row => row.provider.name))].join(', ')}.
        Chính sách tri thức áp dụng cho chính mô hình bên ngoài đang hoạt động này.</>}</p>
  </section>;
}

function ModelWarnings({ registry }: { registry: Registry }) {
  const absent = (['LLM', 'EMBEDDING'] as const)
    .filter(purpose => !activeBinding(registry, purpose))
    .map(purpose => `Chưa có mô hình ${purpose} đang hoạt động; tính năng liên quan tạm không dùng được.`);
  return <section aria-label="Cảnh báo mô hình">
    {absent.length > 0 && <ul className="ai-warning-list">{absent.map(text => <li key={text}>{text}</li>)}</ul>}
  </section>;
}

export function PoliciesTab({
  registry, locked, contextLimitDraft, onContextDraft, onSaveContext, onToggle,
}: {
  registry: Registry;
  locked: boolean;
  contextLimitDraft: string | null;
  onContextDraft: (value: string) => void;
  onSaveContext: () => void;
  onToggle: (field: keyof ProcessingSettings, value: boolean) => void;
}) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const limit = Number(contextLimitDraft ?? registry.assistant_settings.working_context_limit);
    if (!Number.isInteger(limit) || limit < minContextLimit || limit > maxContextLimit) return;
    onSaveContext();
  }

  return <div className="ai-panel">
    <SectionHead
      title="Chính sách & Cấu hình"
      description="Quy định xử lý dữ liệu và giới hạn ngữ cảnh của trợ lý."
    />
    <div className="ai-detail-grid">
      <fieldset className="ai-card ai-config-card" disabled={locked}>
        <legend className="ai-sr-only">Chính sách xử lý dữ liệu</legend>
        <h3>Hosted Data Processing</h3>
        <p>Kiểm soát tri thức được phép gửi đến model bên ngoài.</p>
        <KnowledgeSettings registry={registry} locked={locked} onToggle={onToggle} />
        <HostedNotice registry={registry} />
        <ModelWarnings registry={registry} />
      </fieldset>

      <fieldset className="ai-card ai-config-card" disabled={locked}>
        <legend className="ai-sr-only">Cấu hình trợ lý</legend>
        <h3>Assistant Configuration</h3>
        <p>Giới hạn ngữ cảnh làm việc cho mỗi lượt trợ lý.</p>
        <div className="ai-context-value">
          {formatNumber(registry.assistant_settings.working_context_limit)} <span className="ai-small ai-muted">tokens</span>
        </div>
        <form className="ai-context-form" onSubmit={submit}>
          <div className="ai-form-field">
            <label htmlFor="ai-context-limit">Giới hạn ngữ cảnh làm việc (token)</label>
            <input
              id="ai-context-limit"
              type="number"
              min={minContextLimit}
              max={maxContextLimit}
              step={1}
              required
              value={contextLimitDraft ?? String(registry.assistant_settings.working_context_limit)}
              onChange={event => onContextDraft(event.target.value)}
            />
            <span className="ai-hint">
              {formatNumber(minContextLimit)}–{formatNumber(maxContextLimit)} tokens. Giới hạn thực tế còn phụ thuộc model và input character limit.
            </span>
          </div>
          <div className="ai-actions ai-actions-end">
            <button type="submit" className="ai-btn ai-btn-primary">Lưu giới hạn ngữ cảnh</button>
          </div>
        </form>
      </fieldset>
    </div>
  </div>;
}
