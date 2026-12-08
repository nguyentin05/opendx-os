// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { useMemo, useState } from 'react';
import { Icon, SectionHead } from './ai-center-ui';
import { OperationTable } from './OperationTable';
import {
  countStates, formatNumber, formatTime, keyedOperations, operationStates, purposeLabel, purposes,
} from './ai-center-types';
import type { Deployment, MonitoringSnapshot } from './ai-center-types';
import type { LivePollingState } from './useLivePolling';

function LiveMetric({ state, count }: { state: typeof operationStates[number]; count: number | null }) {
  const icons = { MAY_HAVE_SENT: 'clock', SUCCEEDED: 'check', FAILED_UNSENT: 'alert', UNCERTAIN: 'alert' } as const;
  const tones = { pending: 'ai-blue', success: 'ai-green', failed: 'ai-red', warning: 'ai-amber' } as const;
  return <article className="ai-card ai-metric">
    <div className="ai-metric-top"><span>{state.label}</span><Icon name={icons[state.value]} /></div>
    <div className={'ai-metric-value ' + tones[state.tone]}>{count == null ? '—' : formatNumber(count)}</div>
    <p className="ai-small ai-muted">Trong snapshot hiện tại</p>
  </article>;
}

export function LiveTab({
  snapshot, polling, error, refreshing, paused, lastUpdated, onTogglePause, onRefresh,
}: {
  snapshot?: MonitoringSnapshot;
  polling: LivePollingState;
  error: string;
  refreshing: boolean;
  paused: boolean;
  lastUpdated?: number;
  onTogglePause: () => void;
  onRefresh: () => void;
}) {
  const [search, setSearch] = useState('');
  const [purposeFilter, setPurposeFilter] = useState('');
  const [stateFilter, setStateFilter] = useState('');

  const operations = snapshot?.operations ?? [];
  const counts = countStates(operations);
  const models = snapshot?.models ?? [];
  const providers = snapshot?.providers ?? [];
  const deployments = snapshot?.deployments ?? [];
  const modelByRevision = useMemo(() => new Map(models.map(model => [model.revision, model])), [models]);
  const providerByID = useMemo(() => new Map(providers.map(provider => [provider.id, provider])), [providers]);
  const deploymentsByRevision = useMemo(() => {
    const map = new Map<string, Deployment[]>();
    for (const row of deployments) {
      map.set(row.revision, [...(map.get(row.revision) ?? []), row]);
    }
    return map;
  }, [deployments]);
  const rows = useMemo(() => {
    const query = search.trim().toLocaleLowerCase('vi');
    return keyedOperations(operations).filter(({ operation }) => {
      if (purposeFilter && operation.purpose !== purposeFilter) return false;
      if (stateFilter && operation.state !== stateFilter) return false;
      if (!query) return true;
      const model = modelByRevision.get(operation.revision);
      const attached = (deploymentsByRevision.get(operation.revision) ?? []).flatMap(row => [
        providerByID.get(row.provider_id)?.name,
        row.model_name,
      ]);
      return [model?.name, operation.revision, ...attached]
        .some(value => value?.toLocaleLowerCase('vi').includes(query));
    });
  }, [operations, purposeFilter, stateFilter, search, modelByRevision, providerByID, deploymentsByRevision]);

  const lastUpdatedLabel = lastUpdated ? formatTime(lastUpdated) : '—';
  const indicatorTone = polling === 'error' ? ' error' : paused ? ' paused' : '';
  const indicatorLabel = polling === 'error'
    ? 'Tạm dừng do lỗi'
    : paused ? 'Đã tạm dừng' : 'Tự động cập nhật · 2 giây';

  return <div className="ai-panel">
    <SectionHead
      title="Live Operations"
      description="Quan sát các lượt gọi Model Gateway gần nhất."
      actions={<>
        <span className={'ai-live-indicator' + indicatorTone}><i />{indicatorLabel}</span>
        <button type="button" className="ai-btn" onClick={onTogglePause}>
          <Icon name={paused ? 'play' : 'pause'} />{paused ? 'Tiếp tục' : 'Tạm dừng'}
        </button>
        <button type="button" className="ai-btn" onClick={onRefresh} disabled={refreshing}>
          <Icon name="refresh" />Làm mới
        </button>
      </>}
    />

    <p className="ai-small ai-muted ai-metrics-note">
      Số liệu theo toàn bộ snapshot hiện tại, không phụ thuộc bộ lọc bên dưới.
    </p>
    <div className="ai-metrics">
      {operationStates.map(state => <LiveMetric key={state.value} state={state}
        count={snapshot ? counts[state.value] ?? 0 : null} />)}
    </div>

    {polling === 'stale' && <p className="ai-live-alert" role="status">
      <Icon name="alert" />Không cập nhật được snapshot mới. Đang thử lại; dữ liệu bên dưới là lần cập nhật cuối.
    </p>}
    {polling === 'error' && <p className="ai-live-alert error" role="alert">
      <Icon name="alert" />{error || 'Đã dừng cập nhật snapshot hoạt động.'}
    </p>}

    <article className="ai-card ai-table-card">
      <div className="ai-table-heading">
        <div>
          <h3>Nhật ký lượt gọi</h3>
          <p className="ai-small ai-muted">
            Cập nhật lần cuối: {lastUpdatedLabel}
            {(polling === 'loading' || refreshing) && ' · Đang tải…'}
            {polling === 'stale' && ' · Dữ liệu có thể đã cũ'}
          </p>
        </div>
        <span className="ai-small ai-muted ai-table-limit">Tối đa 50 lượt gần nhất</span>
      </div>

      <p className="ai-small ai-muted ai-table-note">
        Cấu hình deployment hiện tại; ledger không ghi deployment đã phục vụ.
      </p>

      <div className="ai-filters">
        <label className="ai-search-box">
          <Icon name="search" />
          <input type="search" value={search} onChange={event => setSearch(event.target.value)}
            placeholder="Tìm model, provider hoặc revision…" aria-label="Tìm lượt gọi" />
        </label>
        <select value={purposeFilter} onChange={event => setPurposeFilter(event.target.value)}
          aria-label="Mục đích">
          <option value="">Tất cả mục đích</option>
          {purposes.map(purpose => <option key={purpose} value={purpose}>{purposeLabel(purpose)}</option>)}
        </select>
        <select value={stateFilter} onChange={event => setStateFilter(event.target.value)}
          aria-label="Trạng thái">
          <option value="">Tất cả trạng thái</option>
          {operationStates.map(state => <option key={state.value} value={state.value}>{state.label}</option>)}
        </select>
      </div>

      {snapshot
        ? <OperationTable rows={rows} models={models} providers={providers} deployments={deployments} />
        : <div className="ai-table-empty">
          {paused
            ? 'Đã tạm dừng trước khi có snapshot. Nhấn Làm mới để tải snapshot hoạt động.'
            : polling === 'loading' || polling === 'idle'
              ? 'Đang tải snapshot hoạt động…'
              : 'Chưa tải được snapshot hoạt động. Hãy thử làm mới.'}
        </div>}

      <div className="ai-table-footer">
        {snapshot
          ? `Hiển thị ${rows.length}/${operations.length} lượt gọi trong snapshot hiện tại.`
          : 'Chưa có snapshot.'}
      </div>
    </article>

    <p className="ai-footnote">
      <Icon name="info" />
      <span>
        Cập nhật theo snapshot mỗi 2 giây, không phải event stream; có thể bỏ lỡ chuyển trạng thái
        hoặc lượt cũ ngoài 50 lượt gần nhất. “Đang chờ” nghĩa là chưa xác định kết quả gửi, không
        chứng minh model đang xử lý. Thành công của model không đồng nghĩa Agent đã trả lời thành công.
      </span>
    </p>
  </div>;
}
