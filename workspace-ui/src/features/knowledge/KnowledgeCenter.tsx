// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import type { Session } from '../../auth';
import type { WorkspaceRoute } from '../../core/routes';
import type { AppRoleContext } from '../../core/session-context';
import { holdsAppGrant } from '../../core/session-context';
import { roleLabel } from '../../core/labels';
import { AppKnowledge } from './AppKnowledge';
import { PersonalLibrary } from './PersonalLibrary';
import { hasAppKnowledge } from './routes';

type KnowledgeRoute = Extract<WorkspaceRoute, { kind: 'knowledge' }>;
type LibraryContext = Pick<AppRoleContext, 'app' | 'role'>;
type KnowledgeTab = 'personal' | 'application';

interface Props {
  session: Session;
  library: LibraryContext | null;
  route: KnowledgeRoute;
  onNavigate: (url: string) => void;
}

export function applicationKnowledgeChoices(session: Session) {
  return session.apps.flatMap(app => {
    const roles = app.roles.filter(grant =>
      holdsAppGrant(session, app.app_id, grant.name)
      && hasAppKnowledge(app, grant.name),
    );
    return roles.length ? [{ app, roles }] : [];
  });
}

function knowledgeURL(tab: KnowledgeTab, appID?: string, role?: string) {
  const params = new URLSearchParams({ tab });
  if (appID !== undefined) params.set('app', appID);
  if (role !== undefined) params.set('role', role);
  return '/knowledge?' + params.toString();
}

export function KnowledgeCenter({ session, library, route, onNavigate }: Props) {
  const choices = applicationKnowledgeChoices(session);
  const tab = route.tab ?? (library ? 'personal' : 'application');
  const selected = route.appID === undefined
    ? choices[0]
    : choices.find(item => item.app.app_id === route.appID);
  const defaultRole = selected?.roles.find(grant =>
    selected?.app.knowledge?.application?.manageRoles.includes(grant.name),
  ) ?? selected?.roles[0];
  const role = route.requestedRole === undefined
    ? defaultRole?.name
    : selected?.roles.find(grant => grant.name === route.requestedRole)?.name;
  const canManage = Boolean(role && selected?.app.knowledge?.application?.manageRoles.includes(role));

  return (
    <div className="knowledge-center">
      <header className="knowledge-header">
        <h1>Trung tâm tri thức</h1>
        <p>Quản lý tài liệu cá nhân và tri thức nghiệp vụ trong không gian làm việc.</p>
      </header>
      <nav className="knowledge-tabs" aria-label="Loại tri thức">
        {library && (
          <button type="button" aria-pressed={tab === 'personal'}
            onClick={() => onNavigate(knowledgeURL('personal'))}>
            Thư viện cá nhân
          </button>
        )}
        {choices.length > 0 && (
          <button type="button" aria-pressed={tab === 'application'}
            onClick={() => onNavigate(knowledgeURL('application'))}>
            Tri thức ứng dụng
          </button>
        )}
      </nav>
      {tab === 'personal' && (
        library ? (
          <div className="knowledge-panel">
            <PersonalLibrary userID={session.user.id} token={session.token}
              appID={library.app.app_id} role={library.role}
              contextKey="knowledge-center:personal" />
          </div>
        ) : (
          <div className="knowledge-panel" role="status">
            Bạn không có quyền truy cập thư viện cá nhân.
          </div>
        )
      )}
      {tab === 'application' && (
        choices.length === 0 ? (
          <div className="knowledge-panel">
            <h2>Chưa có ứng dụng khả dụng</h2>
            <p>Bạn chưa được cấp quyền đọc hoặc quản lý tri thức của ứng dụng nào.</p>
          </div>
        ) : (
          <>
            <div className="knowledge-panel">
              <div className="knowledge-selectors">
                <label>
                  Ứng dụng
                  <select value={selected?.app.app_id ?? ''}
                    onChange={event => onNavigate(knowledgeURL('application', event.target.value))}>
                    <option value="" disabled>Chọn ứng dụng</option>
                    {choices.map(({ app }) => (
                      <option key={app.app_id} value={app.app_id}>{app.display_name}</option>
                    ))}
                  </select>
                </label>
              </div>
              {selected && role && (
                <div className="knowledge-access-summary">
                  <span className="knowledge-access-label">
                    {canManage ? 'Bạn có quyền quản lý tri thức' : 'Bạn có quyền đọc tri thức'}
                  </span>
                  <small>Quyền đọc từng tài liệu được kiểm tra riêng.</small>
                  {route.requestedRole !== undefined && (
                    <small>Đang xem theo: {roleLabel(selected.app, role)}</small>
                  )}
                </div>
              )}
              {selected && (selected.roles.length > 1 || route.requestedRole !== undefined) && (
                <details className="knowledge-access-options">
                  <summary>Đổi phạm vi truy cập</summary>
                  <p>
                    Hệ thống tự chọn quyền phù hợp, ưu tiên quyền quản lý.
                    Nếu cần xem tài liệu được cấp cho vai trò khác, hãy đổi tại đây.
                    Các quyền không được gộp với nhau.
                  </p>
                  <label>
                    Phạm vi truy cập
                    <select
                      value={route.requestedRole === undefined ? '' : (role ?? '__unavailable__')}
                      onChange={event => onNavigate(knowledgeURL(
                        'application', selected.app.app_id, event.target.value || undefined,
                      ))}
                    >
                      <option value="">Tự động (ưu tiên quản lý)</option>
                      {route.requestedRole !== undefined && !role && (
                        <option value="__unavailable__" disabled>Quyền không còn khả dụng</option>
                      )}
                      {selected.roles.map(grant => (
                        <option key={grant.name} value={grant.name}>
                          {roleLabel(selected.app, grant.name)}
                        </option>
                      ))}
                    </select>
                  </label>
                </details>
              )}
            </div>
            {selected && role ? (
              <div className="knowledge-panel">
                <AppKnowledge userID={session.user.id} token={session.token}
                  appID={selected.app.app_id} role={role}
                  contextKey={JSON.stringify(['knowledge-center', selected.app.app_id, role])} />
              </div>
            ) : <p role="status">Hãy chọn ứng dụng hoặc sử dụng quyền tự động trong phần Đổi phạm vi truy cập.</p>}
          </>
        )
      )}
    </div>
  );
}
