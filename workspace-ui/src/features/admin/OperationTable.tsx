// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { StatusBadge } from './ai-center-ui';
import {
  deploymentSummary, deploymentsFor, formatDateTime, formatDuration, formatNumber, formatTime,
  operationDuration, purposeLabel,
} from './ai-center-types';
import type { Deployment, KeyedOperation, Model, Provider } from './ai-center-types';

export function OperationTable({
  rows, models, providers, deployments, empty = 'Không có lượt gọi phù hợp.',
}: {
  rows: KeyedOperation[];
  models: Model[];
  providers: Provider[];
  deployments: Deployment[];
  empty?: string;
}) {
  const modelByRevision = new Map(models.map(model => [model.revision, model]));

  return <div className="ai-table-scroll">
    <table className="ai-table">
      <thead>
        <tr>
          <th>Thời gian</th>
          <th>Model / Revision</th>
          <th>Triển khai hiện tại</th>
          <th>Mục đích</th>
          <th>Trạng thái</th>
          <th className="ai-num">Thời gian xử lý</th>
          <th className="ai-num">Token vào</th>
          <th className="ai-num">Token ra</th>
        </tr>
      </thead>
      <tbody>
        {rows.length === 0
          ? <tr><td colSpan={8} className="ai-empty-row">{empty}</td></tr>
          : rows.map(({ key, operation }) => {
            const model = modelByRevision.get(operation.revision);
            const active = deploymentsFor({ deployments, providers }, operation.revision);
            const title = (active.length === 0
              ? 'Không có deployment đang bật'
              : active.map(row => row.model_name
                ? `${row.provider.name} · ${row.model_name}`
                : row.provider.name).join(', '))
              + ' — cấu hình hiện tại; ledger không ghi deployment đã phục vụ.';
            return <tr key={key}>
              <td title={formatDateTime(operation.created_at)}>{formatTime(operation.created_at)}</td>
              <td className="ai-model-cell" title={operation.revision}>
                {model?.name ?? operation.revision}
                <span className="ai-subline">{operation.revision.slice(0, 8)}</span>
              </td>
              <td title={title}>{deploymentSummary(active)}</td>
              <td>{purposeLabel(operation.purpose)}</td>
              <td><StatusBadge state={operation.state} /></td>
              <td className="ai-num">{formatDuration(operationDuration(operation))}</td>
              <td className="ai-num">{formatNumber(operation.input_tokens)}</td>
              <td className="ai-num">{formatNumber(operation.output_tokens)}</td>
            </tr>;
          })}
      </tbody>
    </table>
  </div>;
}
