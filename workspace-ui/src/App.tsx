// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { useCallback, useEffect, useRef, useState } from 'react';
import { endKeycloakSession, endSession, finishSignIn, refreshSession, registerSession, sessionDeadlines, signIn, signedInMarker, watchSession } from './auth';
import type { Session } from './auth';
import { canAdministerOrganization, canAdministerPeople, toTableURL, useWorkspaceRoute } from './core/routes';
import { resolveAppRole, useSessionContext } from './core/session-context';
import { listAccounts } from './features/admin/client';
import { ModelManagement } from './features/admin/ModelManagement';
import { People } from './features/admin/People';
import { AgentDrawer, agentDrawerID } from './features/agent/AgentDrawer';
import type { Pending } from './features/agent/AgentChat';
import type { CommandAttempts } from './features/dynamic-ui/CommandPanel';
import { tableLabel, topLevelTables } from './features/dynamic-ui/registry';
import { RecordDetail } from './features/dynamic-ui/RecordDetail';
import { EditRecord, RecordForm } from './features/dynamic-ui/RecordForm';
import { TableList } from './features/dynamic-ui/TableList';
import { MyWork } from './features/home/MyWork';
import { MyWorkspace } from './features/home/MyWorkspace';
import { targetURL, updateRecentTargets, workTarget } from './features/home/recent';
import type { RecentTarget } from './features/home/recent';
import type { WorkItem } from './features/home/work-items';
import { Organization } from './features/hr/Organization';
import { AppKnowledge } from './features/knowledge/AppKnowledge';
import { KnowledgeCenter, applicationKnowledgeChoices } from './features/knowledge/KnowledgeCenter';
import { PersonalLibrary } from './features/knowledge/PersonalLibrary';
import { allowsPersonalLibrary, hasAppKnowledge, knowledgeOnlyView } from './features/knowledge/routes';
import { AppShell, WorkspaceLink } from './shell/AppShell';
import logo from './assets/logo.png';

export function libraryFor(session: Session) {
  const matches = session.apps.filter(app =>
    app.knowledge?.version === 1 && app.knowledge.personalLibrary?.enabled,
  );
  if (matches.length !== 1) return null;

  const [app] = matches;
  const role = app.roles.find(grant =>
    allowsPersonalLibrary(app, grant.name) && resolveAppRole(session, app.app_id, grant.name),
  );
  return role ? { app, role: role.name } : null;
}

export function App({ initialSession }: { initialSession?: Session }) {
  const accountKey = initialSession ? JSON.stringify([initialSession.user.id, initialSession.token]) : undefined;
  return <WorkspaceRoot key={accountKey} initialSession={initialSession} />;
}

function callbackInURL() {
  const params = new URLSearchParams(window.location.search);
  return params.has('code') || params.has('error');
}

function WorkspaceRoot({ initialSession }: { initialSession?: Session }) {
  const [credential, setCredential] = useState<{ token: string; expires: number } | null>(
    initialSession ? { token: initialSession.token, expires: Infinity } : null,
  );
  const [message, setMessage] = useState('');
  const [retrying, setRetrying] = useState(() => !initialSession && !callbackInURL()
    && sessionStorage.getItem(signedInMarker) === '1');
  const callbackStarted = useRef(false);

  useEffect(() => {
    if (initialSession || callbackStarted.current) return;
    callbackStarted.current = true;

    void finishSignIn().then(value => {
      if (value) {
        registerSession(value);
        setCredential({ token: value.token, expires: value.expires });
        setRetrying(false);
        return;
      }
      if (!callbackInURL() && sessionStorage.getItem(signedInMarker) === '1') {
        sessionStorage.removeItem(signedInMarker);
        setRetrying(true);
        void signIn({ silent: true }).catch(() => {
          setRetrying(false);
          setMessage('Dịch vụ đăng nhập tạm thời không phản hồi. Hãy thử lại sau ít phút.');
        });
        return;
      }
      setRetrying(false);
    }).catch(() => {
      setRetrying(false);
      setMessage('Đăng nhập thất bại. Hãy thử lại.');
    });
  }, [initialSession]);

  const signInToken = credential?.token;
  const sessionEnded = useCallback(() => {
    setCredential(null);
    setMessage('Phiên đăng nhập đã kết thúc. Hãy đăng nhập lại.');
  }, []);
  useEffect(() => {
    if (!signInToken) return;
    return watchSession(signInToken, sessionEnded);
  }, [signInToken, sessionEnded]);

  if (credential) {
    return (
      <SignedInWorkspace
        key={credential.token}
        token={credential.token}
        initialSession={initialSession}
        onSessionEnded={sessionEnded}
        onSignOut={() => {
          const idToken = endSession(credential.token);
          setCredential(null);
          setMessage('');
          void endKeycloakSession(idToken);
        }}
      />
    );
  }

  if (retrying) {
    return (
      <main className="workspace-sign-in">
        <p role="status">Đang đăng nhập lại…</p>
      </main>
    );
  }

  return (
    <main className="workspace-sign-in workspace-sign-in-split">
      <div className="workspace-sign-in-brand">
        <img src={logo} alt="OpenDX-OS" />
        <p>Nhóm Devora · OLP Phần mềm nguồn mở 2026</p>
      </div>
      <div className="workspace-sign-in-panel">
        <section className="workspace-sign-in-card" aria-labelledby="sign-in-title">
          <h1 id="sign-in-title">Chào mừng đến với OpenDX-OS</h1>
          <p>Đăng nhập để mở các ứng dụng của bạn.</p>
          {message && <p role="status">{message}</p>}
          <button className="workspace-sign-in-primary" onClick={() => void signIn().catch(() => setMessage('Dịch vụ đăng nhập tạm thời không phản hồi. Hãy thử lại sau ít phút.'))}>
            Đăng nhập <span aria-hidden="true">→</span>
          </button>
          <p className="workspace-sign-in-note">Một lần đăng nhập, dùng cho mọi ứng dụng trong hệ thống.</p>
        </section>
      </div>
    </main>
  );
}

interface AssistantSession {
  token: string;
  userID: string;
  open: boolean;
  turns: Record<string, Pending>;
}

function SignedInWorkspace({ token, initialSession, onSignOut, onSessionEnded }: {
  token: string;
  initialSession?: Session;
  onSignOut: () => void;
  onSessionEnded: () => void;
}) {
  const { route, navigate } = useWorkspaceRoute();
  const { session, context, refresh, pending, error } = useSessionContext(token, route, initialSession);
  // "Làm mới quyền" forces a client refresh first: a newly granted role reaches
  // Hasura and /me only in a fresh access token (ADR 0017). The focus and
  // visibility re-fetch keeps using the token it already has.
  const refreshing = useRef(false);
  const refreshPermissions = useCallback(async () => {
    if (refreshing.current) return;
    refreshing.current = true;
    try {
      // Without a refresh token there is nothing newer to fetch; the reload
      // proceeds with the token at hand.
      if (sessionDeadlines(token)?.refresh) {
        const outcome = await refreshSession(token);
        if (outcome === 'ended') {
          onSessionEnded();
          return;
        }
      }
      // An 'unavailable' refresh keeps the session: the reload proceeds with
      // the token at hand and the existing error message covers the failure.
      refresh();
    } finally {
      refreshing.current = false;
    }
  }, [token, refresh, onSessionEnded]);
  const [recent, setRecent] = useState<{ userID: string; entries: RecentTarget[] }>();
  const [destination, setDestination] = useState<{ target: RecentTarget; work: boolean; href: string }>();
  const [assistantSession, setAssistantSession] = useState<AssistantSession>();
  const assistantTrigger = useRef<HTMLButtonElement>(null);
  const commandAttempts = useRef<{ userID: string; attempts: CommandAttempts }>({ userID: '', attempts: new Map() });
  if (session && commandAttempts.current.userID !== session.user.id) {
    commandAttempts.current = { userID: session.user.id, attempts: new Map() };
  }
  // Verification temporarily withholds the drawer. Keep its state only while
  // waiting for the same credential to be verified again.
  let assistant = assistantSession;
  if (session && (assistant?.userID !== session.user.id || assistant.token !== session.token)) {
    assistant = { token: session.token, userID: session.user.id, open: false, turns: {} };
  } else if (!session && !pending) {
    assistant = undefined;
  }
  if (assistant !== assistantSession) setAssistantSession(assistant);

  function closeAssistant() {
    if (assistant) setAssistantSession({ ...assistant, open: false });
    assistantTrigger.current?.focus();
  }

  const library = session && libraryFor(session);
  const app = context?.app;
  const showAppKnowledge = Boolean(context && !context.app.tables.length
    && hasAppKnowledge(context.app, context.role));
  const tables = context ? topLevelTables(context.app, context.role) : [];
  const requestedTable = route.kind === 'app' ? route.tableName : undefined;
  const table = requestedTable === undefined ? tables[0] : tables.find(entry => entry.name === requestedTable);
  const scope = JSON.stringify([session?.user.id, token, app?.app_id, context?.role, table?.name]);

  const guardedDestination = destination?.href === window.location.pathname + window.location.search ? destination : undefined;
  const targetDenied = Boolean(session && guardedDestination
    && !targetURL(session, guardedDestination.target, guardedDestination.work));

  const knowledgeView = context && requestedTable === undefined && !targetDenied
    ? knowledgeOnlyView(context.app, context.role) : undefined;
  const routeLibrary = knowledgeView === 'library' ? context : null;
  const libraryView = routeLibrary;

  const updateRecent = useCallback((target: RecentTarget, visible: boolean) => {
    if (!session || !targetURL(session, target)) return;
    setRecent(previous => {
      const entries = previous?.userID === session.user.id ? previous.entries : [];
      const updated = updateRecentTargets(entries, target, visible);
      return updated === entries ? previous : { userID: session.user.id, entries: updated };
    });
  }, [session]);

  useEffect(() => {
    if (route.kind !== 'app' || route.mode || route.recordID !== undefined
      || !context || targetDenied || (!table && !knowledgeView)) return;
    updateRecent({ appID: route.appID, role: context.role, tableName: table?.name }, true);
  }, [route, table, context, targetDenied, knowledgeView, updateRecent]);

  const onRecordAccess = useCallback((visible: boolean) => {
    if (route.kind !== 'app' || !table || !route.recordID || !context || targetDenied) return;
    updateRecent({ appID: route.appID, role: context.role, tableName: table.name, recordID: route.recordID }, visible);
  }, [route, table, context, targetDenied, updateRecent]);

  function go(href: string, target?: { target: RecentTarget; work: boolean }) {
    setDestination(target ? { ...target, href } : undefined);
    navigate(href);
  }

  function openTarget(target: RecentTarget, work: boolean) {
    if (!session) return;
    const href = targetURL(session, target, work);
    if (!href) return;
    refresh();
    go(href, { target, work });
  }

  function openWorkItem(item: WorkItem) {
    openTarget(workTarget(item), true);
  }

  function openApp(appID: string) {
    if (!session || !resolveAppRole(session, appID)) return;
    refresh();
    go('/apps/' + encodeURIComponent(appID));
  }

  function changeRole(role: string) {
    if (!session || route.kind !== 'app') return;
    const next = resolveAppRole(session, route.appID, role);
    if (!next) return;

    const canKeepTable = !requestedTable || topLevelTables(next.app, role).some(entry => entry.name === requestedTable);
    const path = canKeepTable ? window.location.pathname : '/apps/' + encodeURIComponent(route.appID);
    go(path + '?' + new URLSearchParams({ role }));
  }

  function renderView() {
    if (!session) return null;
    if (route.kind === 'knowledge') {
      return <KnowledgeCenter session={session} library={library} route={route}
        onNavigate={href => { go(href); refresh(); }} />;
    }
    if (libraryView) {
      return (
        <PersonalLibrary
          key={JSON.stringify([scope, libraryView.app.app_id, libraryView.role])}
          userID={session.user.id}
          token={token}
          appID={libraryView.app.app_id}
          role={libraryView.role}
          contextKey={scope}
        />
      );
    }
    if (route.kind === 'home') {
      return <MyWorkspace
        session={session}
        recent={recent?.userID === session.user.id ? recent.entries : []}
        onOpenApp={openApp}
        onOpenWorkItem={openWorkItem}
        onOpenRecent={target => openTarget(target, false)}
      />;
    }
    if (route.kind === 'work') {
      return <MyWork session={session} onOpenWorkItem={openWorkItem} />;
    }
    if (route.kind === 'ai-management' && canAdministerPeople(session.user)) {
      return <ModelManagement key={session.user.id} token={token} />;
    }
    if (route.kind === 'people' && canAdministerPeople(session.user)) {
      return <People
        key={session.user.id}
        token={token}
        currentUserID={session.user.id}
        onOpenDepartments={canAdministerOrganization(session.user) ? go : undefined}
      />;
    }
    if (route.kind === 'organization' && canAdministerOrganization(session.user)) {
      return <Organization
        key={JSON.stringify([session.user.id, route.userID])}
        token={token}
        initialUserID={route.userID}
        loadAccounts={canAdministerPeople(session.user) ? listAccounts : undefined}
      />;
    }
    if (route.kind !== 'app' || targetDenied || !context || (requestedTable && !table)) {
      return (
        <>
          <h1>Không thể truy cập</h1>
          <p role="alert">Ứng dụng, vai trò hoặc màn hình này không khả dụng với tài khoản của bạn.</p>
        </>
      );
    }

    if (table && (route.recordID !== undefined || route.mode === 'new')) {
      const { app, role } = context;
      const listURL = toTableURL(app.app_id, table.name, undefined, role);
      const recordID = route.recordID;
      const back = () => go(listURL);
      const detail = () => go(toTableURL(app.app_id, table.name, recordID, role));
      const props = { table, app, context };
      return (
        <>
          <h1>{app.display_name}</h1>
          {recordID === undefined
            ? <RecordForm {...props} mode="insert" onSaved={back} onCancel={back} />
            : route.mode === 'edit'
              ? <EditRecord {...props} recordID={recordID} onSaved={detail} onCancel={detail} />
              : <RecordDetail
                {...props}
                recordID={recordID}
                onEdit={() => go(toTableURL(app.app_id, table.name, recordID) + '/edit?' + new URLSearchParams({ role }))}
                onBack={back}
                onAccessResult={onRecordAccess}
                commandAttempts={commandAttempts.current.attempts}
              />}
        </>
      );
    }

    return (
      <>
        <h1>{context.app.display_name}</h1>
        {tables.length > 0 && (
          <nav className="workspace-table-nav" aria-label="Các màn hình của ứng dụng">
            {tables.map(entry => (
              <WorkspaceLink
                key={entry.name}
                current={entry.name === table?.name}
                href={toTableURL(context.app.app_id, entry.name, undefined, context.role)}
                onNavigate={go}
              >
                {tableLabel(entry)}
              </WorkspaceLink>
            ))}
          </nav>
        )}
        {table && (
          <TableList
            table={table}
            context={context}
            onOpen={id => go(toTableURL(context.app.app_id, table.name, id, context.role))}
            onCreate={() => {
              const path = toTableURL(context.app.app_id, table.name);
              go(path + '/new?' + new URLSearchParams({ role: context.role }));
            }}
          />
        )}
        {showAppKnowledge && (
          <AppKnowledge
            userID={session.user.id}
            token={token}
            appID={context.app.app_id}
            role={context.role}
            contextKey={scope}
          />
        )}
        {!table && !showAppKnowledge && (
          <p>Vai trò này chưa có màn hình nghiệp vụ.{' '}
            {hasAppKnowledge(context.app, context.role) ? (
              <WorkspaceLink href={'/knowledge?' + new URLSearchParams({
                tab: 'application', app: context.app.app_id, role: context.role,
              })} onNavigate={go}>Mở tri thức của ứng dụng</WorkspaceLink>
            ) : 'Hãy chọn vai trò khác.'}
          </p>
        )}
      </>
    );
  }

  return (
    <AppShell
      session={session}
      route={route}
      context={context}
      onNavigate={go}
      onChangeRole={changeRole}
      onRefresh={refresh}
      onRefreshPermissions={refreshPermissions}
      onSignOut={onSignOut}
      pending={pending}
      error={error}
      assistant={session && assistant && (
        <button
          type="button"
          className="workspace-assistant-trigger"
          ref={assistantTrigger}
          aria-expanded={assistant.open}
          aria-controls={agentDrawerID}
          aria-haspopup="dialog"
          onClick={() => assistant.open ? closeAssistant() : setAssistantSession({ ...assistant, open: true })}
        >
          <span aria-hidden="true">✦</span> Trợ lý
        </button>
      )}
      assistantDrawer={assistant && (
        <AgentDrawer
          token={assistant.token}
          userID={assistant.userID}
          open={assistant.open}
          suspended={!session}
          onClose={closeAssistant}
          pendingTurns={assistant.turns}
        />
      )}
      knowledgeCenter={Boolean(session && (library || applicationKnowledgeChoices(session).length))}
    >
      {renderView()}
    </AppShell>
  );
}
