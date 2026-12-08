// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { useEffect, useId, useRef, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { WorkspaceLink } from '../../shell/AppShell';
import { listOrgUnits, placeStaff } from '../hr/client';
import type { OrgUnit } from '../hr/client';
import {
  changeRole, createIdentityAccount, getIdentityAccount, listAccounts, listRoles,
  resetIdentityPassword, updateIdentityAccount,
} from './client';
import type { Account, GrantableRole, IdentityAccount } from './client';

const statuses: Record<string, string> = { ACTIVE: 'Đang hoạt động', DISABLED: 'Đã khoá' };
const passwordWarning = 'Mật khẩu tạm chỉ hiện một lần. Người dùng phải đổi mật khẩu ở lần đăng nhập đầu.';

function owner(role: GrantableRole | undefined): string {
  if (!role) return 'Vai trò không còn hiệu lực';
  if (role.app_id) return 'Ứng dụng ' + role.app_id;
  if (role.cap_id) return 'Năng lực ' + role.cap_id;
  return 'Nền tảng';
}

function message(failure: unknown): string {
  return failure instanceof Error ? failure.message : String(failure);
}

// A native dialog with the same focus handling as the other workspace dialogs;
// the fallback keeps the tests (and older browsers) working without showModal.
function Dialog({ title, busy, onClose, children }: {
  title: string;
  busy?: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleID = useId();

  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    if (typeof node.showModal === 'function') node.showModal();
    else node.setAttribute('open', '');
    const target = node.querySelector<HTMLElement>('[data-autofocus]')
      ?? node.querySelector<HTMLElement>('input:not([disabled]), select:not([disabled]), textarea:not([disabled])')
      ?? node.querySelector<HTMLElement>('button:not([disabled])');
    target?.focus();
    return () => {
      if (typeof node.close === 'function') node.close();
      else node.removeAttribute('open');
      if (previous?.isConnected) previous.focus();
    };
  }, []);

  return (
    <dialog ref={ref} aria-labelledby={titleID} aria-modal="true" onCancel={event => {
      event.preventDefault();
      if (!busy) onClose();
    }} onKeyDown={event => {
      if (event.key === 'Escape') {
        event.preventDefault();
        if (!busy) onClose();
        return;
      }
      if (event.key !== 'Tab') return;
      const focusable = [...event.currentTarget.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href]',
      )].filter(element => element.getClientRects().length > 0);
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }}>
      <h2 id={titleID}>{title}</h2>
      {children}
    </dialog>
  );
}

function CreateDialog({ canAssign, units, unitsError, busy, error, onClose, onSubmit }: {
  canAssign: boolean;
  units?: OrgUnit[];
  unitsError: string;
  busy: boolean;
  error: string;
  onClose: () => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
}) {
  return (
    <Dialog title="Thêm nhân viên" busy={busy} onClose={onClose}>
      <form className="workspace-dialog-form" onSubmit={onSubmit}>
        {error && <p role="alert">{error}</p>}
        <label>Tên đăng nhập
          <input name="username" required minLength={3} maxLength={255} autoComplete="off" data-autofocus />
        </label>
        <label>Email <input name="email" type="email" required maxLength={255} /></label>
        <label>Họ <input name="last_name" required maxLength={255} /></label>
        <label>Tên <input name="first_name" required maxLength={255} /></label>
        {canAssign && (
          <label>Phòng ban (không bắt buộc)
            <select name="org_unit_id" defaultValue="">
              <option value="">Chưa xếp phòng ban</option>
              {(units ?? []).map(unit => <option key={unit.id} value={unit.id}>{unit.name} ({unit.code})</option>)}
            </select>
          </label>
        )}
        {canAssign && unitsError && <p role="alert">{unitsError}</p>}
        <div className="workspace-dialog-actions">
          <button type="button" onClick={onClose} disabled={busy}>Huỷ</button>
          <button type="submit" disabled={busy}>Tạo tài khoản</button>
        </div>
      </form>
    </Dialog>
  );
}

function EditDialog({ token, account, busy, error, onClose, onSubmit }: {
  token: string;
  account: Account;
  busy: boolean;
  error: string;
  onClose: () => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
}) {
  const [identity, setIdentity] = useState<IdentityAccount>();
  const [loadError, setLoadError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    void getIdentityAccount(token, account.id, controller.signal).then(setIdentity).catch(failure => {
      if (!controller.signal.aborted) setLoadError(message(failure));
    });
    return () => controller.abort();
  }, [token, account.id]);

  return (
    <Dialog title={'Sửa ' + account.display_name} busy={busy} onClose={onClose}>
      {loadError ? (
        <>
          <p role="alert">{loadError}</p>
          <div className="workspace-dialog-actions"><button type="button" onClick={onClose}>Đóng</button></div>
        </>
      ) : !identity ? (
        <p role="status">Đang tải tài khoản…</p>
      ) : (
        <form className="workspace-dialog-form" onSubmit={onSubmit}>
          {error && <p role="alert">{error}</p>}
          <label>Email <input name="email" type="email" required maxLength={255} defaultValue={identity.email} data-autofocus /></label>
          <label>Họ <input name="last_name" required maxLength={255} defaultValue={identity.last_name} /></label>
          <label>Tên <input name="first_name" required maxLength={255} defaultValue={identity.first_name} /></label>
          <div className="workspace-dialog-actions">
            <button type="button" onClick={onClose} disabled={busy}>Huỷ</button>
            <button type="submit" disabled={busy}>Lưu thay đổi</button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

export function People({ token, currentUserID, onOpenDepartments }: {
  token: string;
  // The caller cannot disable their own account; the server refuses it too.
  currentUserID?: string;
  // Given when the viewer may also place people in departments (cap-hr), which
  // is exactly when the department field is offered.
  onOpenDepartments?: (href: string) => void;
}) {
  const [accounts, setAccounts] = useState<Account[]>();
  const [roles, setRoles] = useState<GrantableRole[]>([]);
  const [query, setQuery] = useState('');
  const [selectedID, setSelectedID] = useState<string>();
  const [grant, setGrant] = useState('');
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [createOpen, setCreateOpen] = useState(false);
  const [units, setUnits] = useState<OrgUnit[]>();
  const [unitsError, setUnitsError] = useState('');
  const [editing, setEditing] = useState<Account>();
  const [pending, setPending] = useState<{ kind: 'disable' | 'enable' | 'reset'; account: Account }>();
  const [dialogError, setDialogError] = useState('');
  const [password, setPassword] = useState<{ label: string; value: string }>();
  const [copied, setCopied] = useState(false);
  const [notice, setNotice] = useState<{ text: string; href: string }>();
  const accountHeading = useRef<HTMLHeadingElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const canAssign = Boolean(onOpenDepartments);

  useEffect(() => {
    const controller = new AbortController();
    setError('');
    void Promise.all([listAccounts(token, controller.signal), listRoles(token, controller.signal)]).then(([users, inForce]) => {
      if (controller.signal.aborted) return;
      setAccounts(users);
      setRoles(inForce);
    }).catch(failure => {
      if (!controller.signal.aborted) setError(message(failure));
    });
    return () => controller.abort();
  }, [token, attempt]);

  // The department choice is offered only with the cap-hr screen that lists
  // departments; its absence is the same signal as canAdministerOrganization.
  useEffect(() => {
    if (!createOpen || !canAssign) return;
    const controller = new AbortController();
    setUnitsError('');
    void listOrgUnits(token, controller.signal).then(setUnits).catch(failure => {
      if (!controller.signal.aborted) setUnitsError(message(failure));
    });
    return () => controller.abort();
  }, [createOpen, canAssign, token]);

  // Opening an account focuses its heading; going back focuses the search.
  const previousID = useRef<string>();
  useEffect(() => {
    if (selectedID) accountHeading.current?.focus();
    else if (previousID.current) search.current?.focus();
    previousID.current = selectedID;
  }, [selectedID]);

  const account = accounts?.find(entry => entry.id === selectedID);

  async function refresh() {
    try {
      setAccounts(await listAccounts(token));
    } catch {
      // The action itself already succeeded; a stale list is not a failure.
    }
  }

  function openCreate() {
    setDialogError('');
    setUnitsError('');
    setCreateOpen(true);
  }

  function openEdit(entry: Account) {
    setDialogError('');
    setEditing(entry);
  }

  function openConfirm(kind: 'disable' | 'enable' | 'reset', entry: Account) {
    setDialogError('');
    setPending({ kind, account: entry });
  }

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setBusy(true);
    setDialogError('');
    setStatus('');
    setError('');
    setNotice(undefined);
    try {
      const created = await createIdentityAccount(token, {
        username: String(data.get('username') ?? '').trim(),
        email: String(data.get('email') ?? '').trim(),
        last_name: String(data.get('last_name') ?? '').trim(),
        first_name: String(data.get('first_name') ?? '').trim(),
      });
      const department = String(data.get('org_unit_id') ?? '');
      let departmentFailed = false;
      if (department) {
        try {
          await placeStaff(token, created.id, department, '');
        } catch {
          departmentFailed = true;
        }
      }
      setCreateOpen(false);
      setPassword({ label: 'Mật khẩu tạm cho ' + created.username, value: created.temporary_password ?? '' });
      if (departmentFailed) {
        setNotice({ text: 'Đã tạo tài khoản nhưng chưa gán phòng ban', href: '/organization?user=' + created.id });
      }
      await refresh();
    } catch (failure) {
      setDialogError(message(failure));
    } finally {
      setBusy(false);
    }
  }

  async function saveEdit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editing) return;
    const data = new FormData(event.currentTarget);
    const target = editing;
    setBusy(true);
    setDialogError('');
    setStatus('');
    setError('');
    try {
      await updateIdentityAccount(token, target.id, {
        email: String(data.get('email') ?? '').trim(),
        last_name: String(data.get('last_name') ?? '').trim(),
        first_name: String(data.get('first_name') ?? '').trim(),
      });
      setEditing(undefined);
      setStatus('Đã lưu thay đổi cho ' + target.display_name + '.');
      await refresh();
    } catch (failure) {
      setDialogError(message(failure));
    } finally {
      setBusy(false);
    }
  }

  async function confirmPending(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!pending) return;
    const target = pending;
    setBusy(true);
    setDialogError('');
    setStatus('');
    setError('');
    try {
      if (target.kind === 'reset') {
        const value = await resetIdentityPassword(token, target.account.id);
        setPending(undefined);
        setPassword({ label: 'Mật khẩu tạm cho ' + target.account.display_name, value });
        setStatus('Đã đặt lại mật khẩu cho ' + target.account.display_name + '.');
      } else {
        const enabled = target.kind === 'enable';
        await updateIdentityAccount(token, target.account.id, { enabled });
        setPending(undefined);
        setStatus((enabled ? 'Đã kích hoạt ' : 'Đã vô hiệu hóa ') + target.account.display_name + '.');
        await refresh();
      }
    } catch (failure) {
      setDialogError(message(failure));
    } finally {
      setBusy(false);
    }
  }

  async function change(role: string, granting: boolean) {
    if (!account || busy) return;
    setBusy(true);
    setStatus('');
    setError('');
    try {
      await changeRole(token, account.id, role, granting);
      setAccounts(await listAccounts(token));
      setGrant('');
      setStatus((granting ? 'Đã cấp vai trò ' : 'Đã thu hồi vai trò ') + role + (granting ? ' cho ' : ' của ') + account.display_name + '.');
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
      accountHeading.current?.focus();
    }
  }

  async function copyPassword(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
    } catch {
      // A blocked clipboard leaves the password visible for manual copying.
    }
  }

  const messages = (
    <>
      <p role="status">{status}</p>
      {error && <p role="alert">{error}</p>}
    </>
  );

  const dialogs = (
    <>
      {createOpen && <CreateDialog
        canAssign={canAssign}
        units={units}
        unitsError={unitsError}
        busy={busy}
        error={dialogError}
        onClose={() => setCreateOpen(false)}
        onSubmit={event => void create(event)}
      />}
      {editing && <EditDialog
        token={token}
        account={editing}
        busy={busy}
        error={dialogError}
        onClose={() => setEditing(undefined)}
        onSubmit={event => void saveEdit(event)}
      />}
      {pending && <Dialog
        title={pending.kind === 'reset' ? 'Đặt lại mật khẩu'
          : pending.kind === 'disable' ? 'Vô hiệu hóa tài khoản' : 'Kích hoạt tài khoản'}
        busy={busy}
        onClose={() => setPending(undefined)}
      >
        <form className="workspace-dialog-form" onSubmit={event => void confirmPending(event)}>
          {dialogError && <p role="alert">{dialogError}</p>}
          <p>{pending.kind === 'reset'
            ? 'Mật khẩu hiện tại của ' + pending.account.display_name + ' sẽ bị thay bằng một mật khẩu tạm mới.'
            : pending.kind === 'disable'
              ? pending.account.display_name + ' sẽ không đăng nhập được cho đến khi được kích hoạt lại.'
              : pending.account.display_name + ' sẽ đăng nhập được trở lại.'}</p>
          <div className="workspace-dialog-actions">
            <button type="button" onClick={() => setPending(undefined)} disabled={busy}>Huỷ</button>
            <button type="submit" disabled={busy}>{pending.kind === 'reset' ? 'Đặt lại mật khẩu'
              : pending.kind === 'disable' ? 'Vô hiệu hóa' : 'Kích hoạt'}</button>
          </div>
        </form>
      </Dialog>}
      {password && <Dialog title={password.label} busy={busy} onClose={() => { setPassword(undefined); setCopied(false); }}>
        <p>Hãy sao chép và gửi mật khẩu này cho người dùng qua kênh an toàn.</p>
        <code className="workspace-password-value">{password.value}</code>
        <p role="note">{passwordWarning}</p>
        <div className="workspace-dialog-actions">
          <button type="button" onClick={() => void copyPassword(password.value)}>
            {copied ? 'Đã sao chép' : 'Sao chép mật khẩu tạm'}
          </button>
          <button type="button" onClick={() => { setPassword(undefined); setCopied(false); }}>Đóng</button>
        </div>
      </Dialog>}
    </>
  );

  if (account) {
    const byName = new Map(roles.map(role => [role.name, role]));
    const groups = new Map<string, string[]>();
    for (const name of account.roles) {
      const label = owner(byName.get(name));
      groups.set(label, [...groups.get(label) ?? [], name]);
    }
    const grantable = roles.filter(role => !account.roles.includes(role.name));
    return (
      <>
        <h1>Người dùng & quyền</h1>
        <button type="button" onClick={() => {
          setSelectedID(undefined);
          setStatus('');
          setError('');
        }}>Quay lại danh sách</button>
        <section className="workspace-panel" aria-labelledby="people-account">
          <h2 id="people-account" ref={accountHeading} tabIndex={-1}>{account.display_name}</h2>
          <p>{account.email} · {statuses[account.status] ?? account.status}</p>
          {onOpenDepartments && (
            <p><WorkspaceLink href={'/organization?' + new URLSearchParams({ user: account.id })} onNavigate={onOpenDepartments}>
              Xếp phòng ban
            </WorkspaceLink></p>
          )}
          {messages}
          <h3>Vai trò đang giữ</h3>
          {account.roles.length === 0 && <p>Tài khoản này chưa giữ vai trò nào.</p>}
          {[...groups].map(([label, names]) => (
            <section key={label} aria-label={label}>
              <h4>{label}</h4>
              <ul>
                {names.map(name => (
                  <li key={name}>
                    {name}{byName.get(name)?.description && ' — ' + byName.get(name)?.description}{' '}
                    <button type="button" disabled={busy} onClick={() => void change(name, false)}>Thu hồi {name}</button>
                  </li>
                ))}
              </ul>
            </section>
          ))}
          <form className="workspace-table-controls" onSubmit={event => {
            event.preventDefault();
            if (grant) void change(grant, true);
          }}>
            <label>Vai trò để cấp <select value={grant} onChange={event => setGrant(event.target.value)}>
              <option value="">Chọn vai trò</option>
              {grantable.map(role => (
                <option key={role.name} value={role.name}>{owner(role)} · {role.name}{role.description && ' — ' + role.description}</option>
              ))}
            </select></label>
            <button type="submit" disabled={busy || !grant}>Cấp vai trò</button>
          </form>
        </section>
        {dialogs}
      </>
    );
  }

  const needle = query.trim().toLowerCase();
  const shown = accounts?.filter(entry => !needle
    || entry.display_name.toLowerCase().includes(needle) || entry.email.toLowerCase().includes(needle)) ?? [];
  return (
    <>
      <h1>Người dùng & quyền</h1>
      <section className="workspace-table" aria-label="Tài khoản">
        <div className="workspace-table-controls">
          <label>Tìm theo tên hoặc email <input ref={search} type="search" value={query} onChange={event => setQuery(event.target.value)} /></label>
          <button type="button" onClick={openCreate}>Thêm nhân viên</button>
        </div>
        {messages}
        {notice && (
          <p role="status">{notice.text}{' '}
            {onOpenDepartments && <WorkspaceLink href={notice.href} onNavigate={onOpenDepartments}>Mở trang phòng ban</WorkspaceLink>}
          </p>
        )}
        {error && <button type="button" onClick={() => setAttempt(value => value + 1)}>Thử lại</button>}
        {!accounts && !error && <p role="status">Đang tải tài khoản…</p>}
        {accounts && shown.length === 0 && <p>Không có tài khoản nào phù hợp.</p>}
        {shown.length > 0 && (
          <table>
            <thead><tr>
              <th scope="col">Tên</th>
              <th scope="col">Email</th>
              <th scope="col">Trạng thái</th>
              <th scope="col">Vai trò</th>
              <th scope="col">Thao tác</th>
            </tr></thead>
            <tbody>
              {shown.map(entry => (
                <tr key={entry.id}>
                  <td>{entry.display_name}</td>
                  <td>{entry.email}</td>
                  <td>{statuses[entry.status] ?? entry.status}</td>
                  <td>{entry.roles.join(', ') || '—'}</td>
                  <td>
                    <button type="button" aria-label={'Quản lý ' + entry.display_name} onClick={() => {
                      setStatus('');
                      setError('');
                      setSelectedID(entry.id);
                    }}>Mở</button>{' '}
                    <button type="button" aria-label={'Sửa ' + entry.display_name} disabled={busy} onClick={() => openEdit(entry)}>Sửa</button>{' '}
                    {(entry.id !== currentUserID || entry.status === 'DISABLED') && (
                      <button type="button" aria-label={(entry.status === 'DISABLED' ? 'Kích hoạt ' : 'Vô hiệu hóa ') + entry.display_name}
                        disabled={busy} onClick={() => openConfirm(entry.status === 'DISABLED' ? 'enable' : 'disable', entry)}>
                        {entry.status === 'DISABLED' ? 'Kích hoạt' : 'Vô hiệu hóa'}
                      </button>
                    )}{' '}
                    <button type="button" aria-label={'Đặt lại mật khẩu ' + entry.display_name} disabled={busy}
                      onClick={() => openConfirm('reset', entry)}>Đặt lại mật khẩu</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      {dialogs}
    </>
  );
}
