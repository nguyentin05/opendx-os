// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { useMemo } from 'react';
import { Icon, Pill } from './ai-center-ui';
import { OperationTable } from './OperationTable';
import {
  activeBinding, averageSuccessDuration, countStates, deploymentSummary, formatDuration, formatNumber,
  formatPercent, formatTime, keyedOperations, operationStates, purposes, purposeLabel, slotDisplay,
  successRate,
} from './ai-center-types';
import type { MonitoringSnapshot, Registry } from './ai-center-types';

const slotIcons = ['cpu', 'layers', 'eye', 'filter'] as const;

function Metric({ label, value, note, icon, tone }: {
  label: string; value: string; note: string; icon: 'cpu' | 'activity' | 'check' | 'clock'; tone?: string;
}) {
  return <article className="ai-card ai-metric">
    <div className="ai-metric-top"><span>{label}</span><Icon name={icon} /></div>
    <div className={'ai-metric-value' + (tone ? ' ' + tone : '')}>{value}</div>
    <p className="ai-small ai-muted">{note}</p>
  </article>;
}

function ActivityChart({ operations }: { operations: MonitoringSnapshot['operations'] }) {
  const buckets = useMemo(() => {
    const times = operations
      .map(operation => Date.parse(operation.created_at))
      .filter(value => Number.isFinite(value));
    if (times.length === 0) return null;
    const newest = Math.max(...times);
    const oldest = Math.min(...times);
    const span = Math.max(0, newest - oldest);
    const bucketMs = Math.max(10000, Math.ceil(span / 7 / 10000) * 10000);
    const newestBucket = Math.floor(newest / bucketMs) * bucketMs;
    const start = newestBucket - bucketMs * 6;
    return Array.from({ length: 7 }, (_, index) => {
      const from = start + index * bucketMs;
      const to = from + bucketMs;
      const rows = operations.filter(operation => {
        const time = Date.parse(operation.created_at);
        return Number.isFinite(time) && time >= from && time < to;
      });
      return {
        from,
        llm: rows.filter(operation => operation.purpose === 'LLM').length,
        other: rows.filter(operation => operation.purpose !== 'LLM').length,
      };
    });
  }, [operations]);

  if (!buckets) return <p className="ai-chart-empty">Chưa có lượt gọi trong snapshot hiện tại.</p>;

  const max = Math.max(4, ...buckets.flatMap(bucket => [bucket.llm, bucket.other]));
  const grid = Array.from({ length: 5 }, (_, index) => {
    const y = 12 + index * 30;
    return <g key={y}>
      <line x1="30" x2="600" y1={y} y2={y} stroke="#e1ebe8" />
      <text x="19" y={y + 4} textAnchor="end" fontSize="10" fill="#5f716d">{Math.round(max * (4 - index) / 4)}</text>
    </g>;
  });

  return <svg className="ai-chart" viewBox="0 0 620 168" role="img"
    aria-label="Số lượt gọi trong snapshot theo khoảng thời gian">
    {grid}
    {buckets.map((bucket, index) => {
      const x = 43 + index * 81;
      const llmHeight = bucket.llm / max * 120;
      const otherHeight = bucket.other / max * 120;
      return <g key={bucket.from}>
        <rect x={x} y={132 - llmHeight} width="23" height={llmHeight} rx="3" fill="#0f7a68" />
        <rect x={x + 26} y={132 - otherHeight} width="23" height={otherHeight} rx="3" fill="#9cd3c4" />
        <text x={x + 24} y="151" fontSize="10" fill="#5f716d" textAnchor="middle">
          {formatTime(bucket.from)}
        </text>
      </g>;
    })}
  </svg>;
}

function StatusDistribution({ operations }: { operations: MonitoringSnapshot['operations'] }) {
  const counts = countStates(operations);
  const known = operationStates.map(state => ({ ...state, count: counts[state.value] ?? 0 }));
  const unknown = Object.entries(counts)
    .filter(([state]) => !operationStates.some(item => item.value === state))
    .map(([state, count]) => ({ value: state, label: state, tone: 'off', count }));
  const rows = [...known, ...unknown];
  const total = operations.length;
  const colors: Record<string, string> = {
    pending: '#0f7a68', success: '#14764e', failed: '#b52e38', warning: '#946000', off: '#566965',
  };

  return <article className="ai-card ai-distribution">
    <div className="ai-card-head">
      <div>
        <h3>Trạng thái operation</h3>
        <p>{total} lượt gọi gần nhất</p>
      </div>
    </div>
    <div className="ai-distribution-bar" aria-hidden="true">
      {rows.map(row => row.count > 0 && <span key={row.value}
        style={{ width: `${row.count / Math.max(total, 1) * 100}%`, background: colors[row.tone] }} />)}
    </div>
    <div className="ai-distribution-list">
      {rows.map(row => <div className="ai-distribution-row" key={row.value}>
        <span><i className="ai-dot" style={{ background: colors[row.tone] }} />{row.label}</span>
        <strong>{row.count}</strong>
      </div>)}
    </div>
  </article>;
}

export function OverviewTab({ registry, snapshot, stale, lastUpdated, onManageModels, onOpenLive }: {
  registry: Registry;
  snapshot?: MonitoringSnapshot;
  stale?: boolean;
  lastUpdated?: number;
  onManageModels: () => void;
  onOpenLive: () => void;
}) {
  const operations = snapshot?.operations ?? [];
  const active = purposes.filter(purpose => activeBinding(registry, purpose)).length;
  const success = successRate(operations);
  const average = averageSuccessDuration(operations);
  const recent = keyedOperations(operations).slice(0, 5);

  return <div className="ai-panel">
    <div className="ai-metrics">
      <Metric label="Model đang hoạt động" value={`${active}/4`} note="Model slots" icon="cpu" />
      <Metric label="Lượt gọi gần đây" value={formatNumber(operations.length)} note="Snapshot tối đa 50 lượt" icon="activity" />
      <Metric label="Tỷ lệ thành công" value={formatPercent(success)} note="Trong các lượt đã kết thúc" icon="check" tone="ai-green" />
      <Metric label="Thời gian xử lý TB" value={formatDuration(average)} note="Các lượt thành công có thời gian" icon="clock" />
    </div>

    {stale && <p className="ai-live-alert" role="status">
      <Icon name="alert" />
      Không cập nhật được snapshot mới. Đang hiển thị lần cập nhật cuối
      {lastUpdated ? ' lúc ' + formatTime(lastUpdated) : ''}.
    </p>}

    <section>
      <div className="ai-section-title">
        <h2>Mô hình đang hoạt động</h2>
        <button type="button" className="ai-btn ai-btn-small" onClick={onManageModels}>
          Quản lý mô hình <Icon name="arrow" />
        </button>
      </div>
      <div className="ai-slots">
        {purposes.map((purpose, index) => {
          const slot = slotDisplay(registry, purpose);
          const status = slot.active ? 'Đang sử dụng' : slot.model ? 'Không khả dụng' : 'Tắt';
          return <article className="ai-card ai-slot" key={purpose}
            aria-label={`Model slot ${purposeLabel(purpose)}`}>
            <div className="ai-slot-top">
              <div className="ai-slot-title">
                <span className="ai-symbol"><Icon name={slotIcons[index]} /></span>
                {purposeLabel(purpose)}
              </div>
              <Pill tone={slot.active ? 'success' : 'off'}>{status}</Pill>
            </div>
            <div>
              <div className="ai-slot-name">{slot.model?.name ?? 'Chưa cấu hình'}</div>
              <div className="ai-slot-meta">{deploymentSummary(slot.deployments)}</div>
            </div>
            <div className="ai-slot-bottom">
              <span>{slot.model ? (purpose === 'EMBEDDING' ? 'Dimension' : 'Output tokens') : 'Model slot'}</span>
              <strong>{slot.model
                ? formatNumber(purpose === 'EMBEDDING' ? slot.model.dimension : slot.model.output_tokens)
                : '—'}</strong>
            </div>
          </article>;
        })}
      </div>
    </section>

    <div className="ai-overview-grid">
      <article className="ai-card ai-chart-card">
        <div className="ai-card-head">
          <div>
            <h3>Hoạt động gần đây</h3>
            <p>Phân bố lượt gọi trong snapshot hiện tại</p>
          </div>
          <div className="ai-legend">
            <span><i style={{ background: '#0f7a68' }} />LLM</span>
            <span><i style={{ background: '#9cd3c4' }} />Khác</span>
          </div>
        </div>
        <ActivityChart operations={operations} />
        <p className="ai-small ai-muted ai-chart-note">
          Snapshot {operations.length} lượt gần nhất, không phải lịch sử đầy đủ.
        </p>
      </article>
      <StatusDistribution operations={operations} />
    </div>

    <article className="ai-card ai-table-card">
      <div className="ai-table-heading">
        <div>
          <h3>Lượt gọi mới nhất</h3>
          <p className="ai-small">Model Gateway · snapshot</p>
        </div>
        <button type="button" className="ai-btn ai-btn-small" onClick={onOpenLive}>
          Xem tất cả <Icon name="arrow" />
        </button>
      </div>
      <p className="ai-small ai-muted ai-table-note">
        Cấu hình deployment hiện tại; ledger không ghi deployment đã phục vụ.
      </p>
      <OperationTable rows={recent} models={snapshot?.models ?? []} providers={snapshot?.providers ?? []}
        deployments={snapshot?.deployments ?? []}
        empty="Chưa có lượt gọi trong snapshot hiện tại." />
    </article>

    <p className="ai-footnote">
      <Icon name="info" />
      <span>Thành công của model không đồng nghĩa Agent đã trả lời thành công. Số liệu chỉ phản ánh snapshot gần nhất.</span>
    </p>
  </div>;
}
