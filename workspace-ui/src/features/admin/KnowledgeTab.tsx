// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { useEffect, useRef, useState } from 'react';
import { EmptyState, Icon, SectionHead } from './ai-center-ui';
import { uncertainRetryWarning } from '../knowledge/client';
import { listAppIndexingFailures, retryAppIndexing } from './client';
import type { AppIndexingFailure, AppIndexingFailures } from './client';

function AppIndexingPanel({ token }: { token: string }) {
  const active = useRef<AbortController | null>(null);
  const [page, setPage] = useState<AppIndexingFailures>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function load(signal: AbortSignal, cursor = '') {
    const result = await listAppIndexingFailures(token, signal, cursor);
    if (!Array.isArray(result.failures)) throw new Error('Invalid indexing response');
    if (!signal.aborted) setPage(result);
  }

  useEffect(() => {
    const controller = new AbortController();
    active.current = controller;
    void load(controller.signal).catch(() => {
      if (!controller.signal.aborted) setError('Chưa tải được lỗi đánh chỉ mục.');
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
    setError('');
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
        setError('Chưa cập nhật được danh sách. Hãy tải lại.');
      }
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }

  return <article className="ai-card ai-table-card" aria-label="Lỗi đánh chỉ mục ứng dụng">
    <div className="ai-table-heading">
      <div>
        <h3>Lỗi đánh chỉ mục ứng dụng</h3>
        <p className="ai-small ai-muted">Chỉ hiển thị các lỗi hiện có</p>
      </div>
      <button type="button" className="ai-btn ai-btn-small" disabled={busy}
        onClick={() => void change()}>
        <Icon name="refresh" />Làm mới
      </button>
    </div>
    {message && <p className="ai-inline-message" role="status">{message}</p>}
    {error && <p className="ai-inline-message error" role="alert">{error}</p>}
    {!page && !error && <p className="ai-table-empty">Đang tải lỗi đánh chỉ mục…</p>}
    {page?.failures.length === 0 && <EmptyState icon="check" title="Không có tài liệu cần thử lại">
      Không phát hiện lỗi indexing ứng dụng trong dữ liệu hiện tại.
    </EmptyState>}
    {page?.failures.length ? <div className="ai-table-scroll">
      <table className="ai-table">
        <thead>
          <tr>
            <th>Ứng dụng</th>
            <th>Tài liệu</th>
            <th>Mã lỗi</th>
            <th>Thao tác</th>
          </tr>
        </thead>
        <tbody>
          {page.failures.map(row => <tr key={row.document_id}>
            <td>{row.app_id}</td>
            <td>{row.document_id}</td>
            <td>{row.error_code ?? '—'}</td>
            <td>
              <button type="button" className="ai-btn ai-btn-small" disabled={busy}
                onClick={() => void change(null, row)}>
                Thử lại {row.app_id} / {row.document_id}
              </button>
            </td>
          </tr>)}
        </tbody>
      </table>
    </div> : null}
    {page?.next_cursor && <div className="ai-table-footer">
      <button type="button" className="ai-btn ai-btn-small" disabled={busy}
        onClick={() => void change(page.next_cursor)}>Trang tiếp theo</button>
    </div>}
  </article>;
}

export function KnowledgeTab({ token }: { token: string }) {
  return <div className="ai-panel">
    <SectionHead
      title="Knowledge Operations"
      description="Theo dõi lỗi đánh chỉ mục tài liệu ứng dụng."
    />
    <AppIndexingPanel token={token} />
  </div>;
}
