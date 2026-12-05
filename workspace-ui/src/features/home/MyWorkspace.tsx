// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { useEffect, useMemo, useState } from 'react';
import type { Session } from '../../auth';
import { useWorkspaceRoute } from '../../core/routes';
import { AppIcon } from '../../core/app-icon';
import { resolveAppRole } from '../../core/session-context';
import { WorkspaceLink } from '../../shell/AppShell';
import { isKnowledgeOnlyApp } from '../knowledge/routes';
import { InboxAvailability, InboxList, WorkAvailability, WorkItemList } from './MyWork';
import { loadInbox } from './inbox';
import type { InboxResult } from './inbox';
import { targetURL } from './recent';
import type { RecentTarget } from './recent';
import { loadWorkPreview, workGrants } from './work-items';
import type { WorkItem } from './work-items';

export interface MyWorkspaceProps {
  session: Session;
  onOpenApp: (appID: string) => void;
  onOpenWorkItem: (item: WorkItem) => void;
  recent?: RecentTarget[];
  onOpenRecent?: (target: RecentTarget) => void;
}

type Preview = Awaited<ReturnType<typeof loadWorkPreview>>;

export function MyWorkspace({ session, onOpenApp, onOpenWorkItem, recent = [], onOpenRecent }: MyWorkspaceProps) {
  const { navigate } = useWorkspaceRoute();
  const hasWork = useMemo(() => workGrants(session).length > 0, [session]);
  const [loaded, setLoaded] = useState<{ session: Session; data: Preview }>();
  const [inbox, setInbox] = useState<{ session: Session; data: InboxResult }>();
  const [inboxLoading, setInboxLoading] = useState(false);
  const [inboxRetry, setInboxRetry] = useState(0);
  const result = loaded?.session === session ? loaded.data : undefined;
  const inboxData = inbox?.session === session ? inbox.data : undefined;
  const accessibleApps = session.apps.filter(app => resolveAppRole(session, app.app_id));
  const apps = accessibleApps.filter(app => !isKnowledgeOnlyApp(app));
  const entries = recent.flatMap(target => {
    const href = targetURL(session, target);
    const app = accessibleApps.find(app => app.app_id === target.appID);
    return href && app ? [{ target, href, app }] : [];
  });

  useEffect(() => {
    if (!session.apps.length) return;
    const controller = new AbortController();
    setInboxLoading(true);
    void loadInbox(session, controller.signal, 3).then(data => {
      if (!controller.signal.aborted) setInbox({ session, data });
    }).catch(() => {
      if (!controller.signal.aborted) setInbox({ session, data: { items: [], partial: true } });
    }).finally(() => {
      if (!controller.signal.aborted) setInboxLoading(false);
    });
    return () => controller.abort();
  }, [session, inboxRetry]);

  useEffect(() => {
    if (!hasWork) return;
    const controller = new AbortController();
    void loadWorkPreview(session, 5, controller.signal).then(data => {
      if (!controller.signal.aborted) setLoaded({ session, data });
    }).catch(() => {
      if (!controller.signal.aborted) setLoaded({ session, data: { items: [], partial: true } });
    });
    return () => controller.abort();
  }, [session, hasWork]);

  return (
    <>
      <h1>Không gian của tôi</h1>
      <p className="workspace-greeting">Chào {session.user.display_name}.</p>
      <div className="summary-grid" aria-label="Tổng quan nhanh">
        <div className="summary-card">
          <span className="summary-label">Chờ tôi xử lý</span>
          <strong className="summary-value num">{inboxData?.items.length ?? 0}</strong>
        </div>
        <div className="summary-card">
          <span className="summary-label">Cần bạn chú ý</span>
          <strong className="summary-value num">{result?.items.length ?? 0}</strong>
        </div>
        <div className="summary-card">
          <span className="summary-label">Ứng dụng khả dụng</span>
          <strong className="summary-value num">{apps.length}</strong>
        </div>
      </div>
      <section className="workspace-panel" aria-labelledby="workspace-inbox">
        <h2 id="workspace-inbox">Chờ tôi xử lý</h2>
        {inboxLoading && <p role="status">Đang tải hồ sơ chờ xử lý…</p>}
        <InboxAvailability partial={Boolean(inboxData?.partial)} />
        {inboxData && inboxData.items.length > 0 && <InboxList session={session} items={inboxData.items} />}
        {!inboxLoading && inboxData && !inboxData.items.length && !inboxData.partial && (
          <p>Không có hồ sơ nào đang chờ bạn xử lý.</p>
        )}
        {inboxData?.partial && (
          <button onClick={() => setInboxRetry(value => value + 1)}>Thử lại</button>
        )}
        <WorkspaceLink href="/my-work" onNavigate={navigate}>Xem tất cả trong Việc của tôi</WorkspaceLink>
      </section>

      <section className="workspace-panel" aria-labelledby="workspace-attention">
        <h2 id="workspace-attention">Cần bạn chú ý</h2>
        {hasWork && !result && <p role="status">Đang tải công việc…</p>}
        <WorkAvailability partial={Boolean(result?.partial)} itemCount={result?.items.length ?? 0} />
        {result && result.items.length > 0 && (
          <WorkItemList session={session} onOpenWorkItem={onOpenWorkItem} items={result.items} />
        )}
        {(!hasWork || (result && !result.items.length && !result.partial))
          && <p>Chưa có việc nào dành cho tài khoản của bạn.</p>}
        <WorkspaceLink href="/my-work" onNavigate={navigate}>Xem tất cả trong Việc của tôi</WorkspaceLink>
      </section>

      <section className="workspace-panel" aria-labelledby="workspace-apps-heading">
        <h2 id="workspace-apps-heading">Ứng dụng của bạn</h2>
        {apps.length > 0 ? (
          <ul className="workspace-app-shortcuts" role="list">
            {apps.map(app => (
              <li key={app.app_id}>
                <WorkspaceLink
                  href={'/apps/' + encodeURIComponent(app.app_id)}
                  onNavigate={() => onOpenApp(app.app_id)}
                  className="app-launcher-card"
                >
                  <AppIcon id={app.app_id} label={app.display_name} icon={app.icon} size="md" />
                  <span className="app-launcher-name">{app.display_name}</span>
                </WorkspaceLink>
              </li>
            ))}
          </ul>
        ) : <p>Tài khoản của bạn chưa có ứng dụng nào. Hãy liên hệ quản trị viên để được cấp quyền.</p>}
      </section>

      <section className="workspace-panel" aria-labelledby="workspace-recent-heading">
        <h2 id="workspace-recent-heading">Xem gần đây</h2>
        {entries.length > 0 && onOpenRecent ? (
          <ul className="workspace-recent" role="list">
            {entries.map(({ target, href, app }) => (
              <li key={href}>
                <WorkspaceLink href={href} onNavigate={() => onOpenRecent(target)}>
                  {app.display_name}
                  {target.tableName && ' · ' + target.tableName}
                  {target.recordID && ' · Record ' + target.recordID.slice(-8)}
                </WorkspaceLink>
              </li>
            ))}
          </ul>
        ) : <p>Mở một ứng dụng hoặc hồ sơ để thấy lại tại đây trong phiên làm việc này.</p>}
      </section>
    </>
  );
}
