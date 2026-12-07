// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
// @vitest-environment jsdom

import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { App } from '../../App';
import type { Session } from '../../auth';
import { changeRole, createIdentityAccount, getIdentityAccount, listAccounts, listRoles, resetIdentityPassword, updateIdentityAccount } from './client';
import { People } from './People';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, '', '/');
});

const department = '00000000-0000-4000-8000-000000000001';

const roles = [
  { name: 'role_operator', description: 'Platform operator' },
  { name: 'role_maintenance_technician', description: 'Technician', app_id: 'maintenance' },
  { name: 'role_hr_admin', description: 'HR administrator', cap_id: 'cap-hr' },
];

function directory() {
  const users = [
    { id: 'u-quan', email: 'quan.tri@example.invalid', display_name: 'Quản Trị', status: 'ACTIVE', roles: ['role_operator'] },
    { id: 'u-an', email: 'an.nguyen@example.invalid', display_name: 'An Nguyễn', status: 'ACTIVE', roles: [] as string[] },
  ];
  const calls: string[] = [];
  const fetch = vi.fn(async (input: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    calls.push(method + ' ' + input);
    if (input === '/api/auth/users') return Response.json({ users: structuredClone(users) });
    if (input === '/api/auth/roles') return Response.json({ roles });
    const match = /^\/api\/auth\/users\/([^/]+)\/roles\/([^/]+)$/.exec(input);
    if (!match) return new Response(null, { status: 500 });
    const [, id, role] = match;
    if (method === 'DELETE' && id === 'u-quan' && role === 'role_operator') {
      return Response.json({ error: 'an operator cannot revoke their own role_operator' }, { status: 409 });
    }
    const user = users.find(entry => entry.id === id)!;
    user.roles = method === 'PUT' ? [...user.roles, role] : user.roles.filter(name => name !== role);
    return new Response(null, { status: 204 });
  });
  vi.stubGlobal('fetch', fetch);
  return { fetch, calls };
}

it('calls the administration API with the bearer token', async () => {
  const { fetch } = directory();
  await expect(listAccounts('tok')).resolves.toHaveLength(2);
  await expect(listRoles('tok')).resolves.toEqual(roles);
  await changeRole('tok', 'u-an', 'role_maintenance_technician', true);
  await changeRole('tok', 'u-an', 'role_maintenance_technician', false);
  expect(fetch.mock.calls.map(([url, init]) => [url, init?.method, (init?.headers as Record<string, string>).Authorization])).toEqual([
    ['/api/auth/users', 'GET', 'Bearer tok'],
    ['/api/auth/roles', 'GET', 'Bearer tok'],
    ['/api/auth/users/u-an/roles/role_maintenance_technician', 'PUT', 'Bearer tok'],
    ['/api/auth/users/u-an/roles/role_maintenance_technician', 'DELETE', 'Bearer tok'],
  ]);
});

it('maps errors and keeps the API reason for 404 and 409', async () => {
  vi.stubGlobal('fetch', vi.fn()
    .mockResolvedValueOnce(Response.json({ error: 'unknown user, or a role that is not in force' }, { status: 404 }))
    .mockResolvedValueOnce(Response.json({ error: 'role_operator is required' }, { status: 403 }))
    .mockResolvedValueOnce(new Response('oops', { status: 503 })));
  await expect(changeRole('tok', 'u', 'role_x', true)).rejects.toMatchObject({
    status: 404, message: 'Không tìm thấy tài khoản, hoặc vai trò không còn hiệu lực. (unknown user, or a role that is not in force)',
  });
  await expect(listAccounts('tok')).rejects.toMatchObject({ status: 403, message: expect.stringMatching(/^Bạn không còn quyền/) });
  await expect(listRoles('tok')).rejects.toMatchObject({ status: 503, message: expect.stringMatching(/^Dịch vụ tạm thời/) });
});

it('calls the identity API with the bearer token and body', async () => {
  const fetch = vi.fn(async (input: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    if (input === '/api/identity/users' && method === 'POST') {
      return Response.json({ id: 'u-new', username: 'new.person', email: 'new@example.invalid',
        first_name: 'New', last_name: 'Person', enabled: true, temporary_password: 'temp-123' }, { status: 201 });
    }
    if (input === '/api/identity/users/u-new' && method === 'GET') {
      return Response.json({ id: 'u-new', username: 'new.person', email: 'new@example.invalid',
        first_name: 'New', last_name: 'Person', enabled: true });
    }
    if (input === '/api/identity/users/u-new' && method === 'PATCH') {
      return Response.json({ id: 'u-new', username: 'new.person', email: 'changed@example.invalid',
        first_name: 'New', last_name: 'Person', enabled: false });
    }
    if (input === '/api/identity/users/u-new/password-reset' && method === 'POST') {
      return Response.json({ temporary_password: 'temp-456' });
    }
    return new Response(null, { status: 500 });
  });
  vi.stubGlobal('fetch', fetch);

  await expect(createIdentityAccount('tok', { username: 'new.person', email: 'new@example.invalid', first_name: 'New', last_name: 'Person' }))
    .resolves.toMatchObject({ id: 'u-new', temporary_password: 'temp-123' });
  await expect(getIdentityAccount('tok', 'u-new')).resolves.toMatchObject({ last_name: 'Person' });
  await expect(updateIdentityAccount('tok', 'u-new', { enabled: false })).resolves.toMatchObject({ enabled: false });
  await expect(resetIdentityPassword('tok', 'u-new')).resolves.toBe('temp-456');

  expect(fetch.mock.calls.map(([url, init]) => [url, init?.method, (init?.headers as Record<string, string>).Authorization, init?.body])).toEqual([
    ['/api/identity/users', 'POST', 'Bearer tok',
      JSON.stringify({ username: 'new.person', email: 'new@example.invalid', first_name: 'New', last_name: 'Person' })],
    ['/api/identity/users/u-new', 'GET', 'Bearer tok', undefined],
    ['/api/identity/users/u-new', 'PATCH', 'Bearer tok', JSON.stringify({ enabled: false })],
    ['/api/identity/users/u-new/password-reset', 'POST', 'Bearer tok', undefined],
  ]);
});

it('maps identity errors to Vietnamese messages', async () => {
  vi.stubGlobal('fetch', vi.fn()
    .mockResolvedValueOnce(Response.json({ error: 'username or email is already taken' }, { status: 409 }))
    .mockResolvedValueOnce(Response.json({ error: 'role_operator is required' }, { status: 403 }))
    .mockResolvedValueOnce(Response.json({ error: 'identity provider unavailable' }, { status: 503 })));
  await expect(createIdentityAccount('tok', { username: 'a', email: 'a@example.invalid', first_name: 'A', last_name: 'B' }))
    .rejects.toMatchObject({ status: 409, message: 'Tên đăng nhập hoặc email đã tồn tại.' });
  await expect(getIdentityAccount('tok', 'u')).rejects.toMatchObject({ status: 403, message: expect.stringMatching(/^Bạn không còn quyền/) });
  await expect(resetIdentityPassword('tok', 'u')).rejects.toMatchObject({ status: 503, message: expect.stringMatching(/^Dịch vụ tài khoản/) });
});

it('searches accounts, grants and revokes a role, and shows the 409 reason', async () => {
  const { calls } = directory();
  render(<People token="tok" />);

  expect(await screen.findByRole('cell', { name: 'An Nguyễn' })).toBeTruthy();
  fireEvent.change(screen.getByLabelText('Tìm theo tên hoặc email'), { target: { value: 'an.nguyen' } });
  expect(screen.queryByRole('cell', { name: 'Quản Trị' })).toBeNull();

  fireEvent.click(screen.getByRole('button', { name: 'Quản lý An Nguyễn' }));
  const heading = screen.getByRole('heading', { name: 'An Nguyễn' });
  expect(document.activeElement).toBe(heading);
  expect(screen.getByText('Tài khoản này chưa giữ vai trò nào.')).toBeTruthy();

  fireEvent.change(screen.getByLabelText('Vai trò để cấp'), { target: { value: 'role_maintenance_technician' } });
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Cấp vai trò' })); });
  const group = within(screen.getByRole('region', { name: 'Ứng dụng maintenance' }));
  expect(group.getByRole('listitem').textContent).toMatch(/^role_maintenance_technician — Technician/);
  expect(screen.getByRole('status').textContent).toBe('Đã cấp vai trò role_maintenance_technician cho An Nguyễn.');

  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Thu hồi role_maintenance_technician' })); });
  expect(screen.queryByRole('region', { name: 'Ứng dụng maintenance' })).toBeNull();
  expect(calls).toContain('PUT /api/auth/users/u-an/roles/role_maintenance_technician');
  expect(calls).toContain('DELETE /api/auth/users/u-an/roles/role_maintenance_technician');

  fireEvent.click(screen.getByRole('button', { name: 'Quay lại danh sách' }));
  expect(document.activeElement).toBe(screen.getByLabelText('Tìm theo tên hoặc email'));
  fireEvent.change(screen.getByLabelText('Tìm theo tên hoặc email'), { target: { value: '' } });
  fireEvent.click(screen.getByRole('button', { name: 'Quản lý Quản Trị' }));
  expect(within(screen.getByRole('region', { name: 'Nền tảng' })).getByRole('listitem').textContent).toMatch(/^role_operator/);
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Thu hồi role_operator' })); });
  expect(screen.getByRole('alert').textContent).toBe(
    'Không thể thay đổi vai trò này tại đây. (an operator cannot revoke their own role_operator)',
  );
});

function session(roles: Session['user']['roles']): Session {
  return { token: 'tok', user: { id: 'u', email: 'u@example.invalid', display_name: 'U', roles }, apps: [] };
}

it('shows the people link and page only to role_operator', async () => {
  directory();
  window.history.replaceState(null, '', '/people');
  render(<App initialSession={session([{ name: 'role_operator' }])} />);
  const navigation = within(screen.getByRole('navigation', { name: 'Không gian làm việc' }));
  expect(navigation.getByRole('link', { name: 'Người dùng & quyền' }).getAttribute('aria-current')).toBe('page');
  expect(await screen.findByRole('cell', { name: 'An Nguyễn' })).toBeTruthy();
});

it('hides the people link and page without role_operator', () => {
  const { fetch } = directory();
  window.history.replaceState(null, '', '/people');
  render(<App initialSession={session([{ name: 'role_operator', app_id: 'maintenance' }])} />);
  expect(screen.queryByRole('link', { name: 'Người dùng & quyền' })).toBeNull();
  expect(screen.getByRole('heading', { name: 'Không thể truy cập' })).toBeTruthy();
  expect(fetch.mock.calls.some(([url]) => String(url).startsWith('/api/auth/users'))).toBe(false);
});

it('links an account to the organization screen only when the viewer may use it', async () => {
  directory();
  const onOpenDepartments = vi.fn();
  const { unmount } = render(<People token="tok" />);
  fireEvent.click(await screen.findByRole('button', { name: 'Quản lý An Nguyễn' }));
  expect(screen.queryByRole('link', { name: 'Xếp phòng ban' })).toBeNull();
  unmount();

  render(<People token="tok" onOpenDepartments={onOpenDepartments} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Quản lý An Nguyễn' }));
  fireEvent.click(screen.getByRole('link', { name: 'Xếp phòng ban' }));
  expect(onOpenDepartments).toHaveBeenCalledWith('/organization?user=u-an');
});

// An operator without cap-hr: the create form still works, without a
// department choice, and the temporary password is shown once.
function accountFixture(options: { department?: boolean; failDepartment?: boolean; createStatus?: number } = {}) {
  const users = [
    { id: 'u-an', email: 'an.nguyen@example.invalid', display_name: 'An Nguyễn', status: 'ACTIVE', roles: [] as string[] },
  ];
  const calls: Array<{ method: string; path: string; body: unknown }> = [];
  const fetch = vi.fn(async (input: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, path: input, body });
    if (input === '/api/auth/users') return Response.json({ users: structuredClone(users) });
    if (input === '/api/auth/roles') return Response.json({ roles });
    if (input === '/api/cap/hr/org-units') {
      return Response.json({ org_units: [{ id: department, parent_id: null, code: 'KD', name: 'Phòng Kinh doanh', staff_count: 0 }] });
    }
    if (input === '/api/identity/users' && method === 'POST') {
      const status = options.createStatus ?? 201;
      if (status !== 201) {
        return Response.json(
          status === 503
            ? { error: 'account created in Keycloak but not recorded; reset its password to recover', id: 'u-new' }
            : { error: 'username or email is already taken' },
          { status },
        );
      }
      users.push({ id: 'u-new', email: body.email, display_name: body.first_name + ' ' + body.last_name, status: 'ACTIVE', roles: [] });
      return Response.json({ id: 'u-new', username: body.username, email: body.email, first_name: body.first_name,
        last_name: body.last_name, enabled: true, temporary_password: 'one-time-password' }, { status: 201 });
    }
    if (input === '/api/cap/hr/staff/u-new' && method === 'PUT') {
      if (options.failDepartment) return new Response(null, { status: 503 });
      return new Response(null, { status: 204 });
    }
    if (/^\/api\/identity\/users\/u-an\/password-reset$/.test(input) && method === 'POST') {
      return Response.json({ temporary_password: 'reset-password' });
    }
    if (input === '/api/identity/users/u-an' && method === 'PATCH') {
      const user = users.find(entry => entry.id === 'u-an')!;
      if (typeof body.enabled === 'boolean') user.status = body.enabled ? 'ACTIVE' : 'DISABLED';
      if (body.email) user.email = body.email;
      return Response.json({ id: 'u-an', username: 'an.nguyen', email: user.email, first_name: 'An',
        last_name: 'Nguyễn', enabled: user.status === 'ACTIVE' });
    }
    if (input === '/api/identity/users/u-an' && method === 'GET') {
      return Response.json({ id: 'u-an', username: 'an.nguyen', email: 'an.nguyen@example.invalid',
        first_name: 'An', last_name: 'Nguyễn', enabled: true });
    }
    return new Response(null, { status: 500 });
  });
  vi.stubGlobal('fetch', fetch);
  return { fetch, calls };
}

async function fillCreate(fields: Record<string, string> = {}) {
  fireEvent.click(screen.getByRole('button', { name: 'Thêm nhân viên' }));
  fireEvent.change(await screen.findByLabelText('Tên đăng nhập'), { target: { value: fields.username ?? 'new.person' } });
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: fields.email ?? 'new@example.invalid' } });
  fireEvent.change(screen.getByLabelText('Họ'), { target: { value: fields.last_name ?? 'Person' } });
  fireEvent.change(screen.getByLabelText('Tên'), { target: { value: fields.first_name ?? 'New' } });
}

it('creates an account without a department field when cap-hr is unavailable, showing the password once', async () => {
  const { calls } = accountFixture();
  render(<People token="tok" />);

  await fillCreate();
  expect(screen.queryByLabelText('Phòng ban (không bắt buộc)')).toBeNull();
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Tạo tài khoản' })); });

  expect(calls.filter(call => call.path === '/api/identity/users' && call.method === 'POST')).toHaveLength(1);
  expect(calls.some(call => call.path.startsWith('/api/cap/hr/staff'))).toBe(false);
  expect(screen.getByText('one-time-password')).toBeTruthy();
  expect(screen.getByRole('note').textContent).toBe(
    'Mật khẩu tạm chỉ hiện một lần. Người dùng phải đổi mật khẩu ở lần đăng nhập đầu.',
  );

  fireEvent.click(screen.getByRole('button', { name: 'Đóng' }));
  expect(screen.queryByText('one-time-password')).toBeNull();
});

it('creates an account and assigns a department when cap-hr is available', async () => {
  const { calls } = accountFixture();
  render(<People token="tok" onOpenDepartments={vi.fn()} />);

  await fillCreate();
  const departmentSelect = await screen.findByLabelText('Phòng ban (không bắt buộc)');
  fireEvent.change(departmentSelect, { target: { value: department } });
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Tạo tài khoản' })); });

  const staff = calls.filter(call => call.method === 'PUT' && call.path === '/api/cap/hr/staff/u-new');
  expect(staff).toHaveLength(1);
  expect(staff[0].body).toEqual({ org_unit_id: department });
  expect(screen.getByText('one-time-password')).toBeTruthy();
});

it('reports a department failure after the account was created', async () => {
  const { calls } = accountFixture({ failDepartment: true });
  render(<People token="tok" onOpenDepartments={vi.fn()} />);

  await fillCreate();
  fireEvent.change(await screen.findByLabelText('Phòng ban (không bắt buộc)'), { target: { value: department } });
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Tạo tài khoản' })); });

  expect(calls.some(call => call.method === 'POST' && call.path === '/api/identity/users')).toBe(true);
  const partial = screen.getByText('Đã tạo tài khoản nhưng chưa gán phòng ban');
  expect(partial).toBeTruthy();
  expect(screen.getByRole('link', { name: 'Mở trang phòng ban' }).getAttribute('href')).toBe('/organization?user=u-new');
});

it('shows the Vietnamese 409 message when the username or email is taken', async () => {
  accountFixture({ createStatus: 409 });
  render(<People token="tok" />);

  await fillCreate();
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Tạo tài khoản' })); });

  expect(within(screen.getByRole('dialog')).getByRole('alert').textContent).toBe('Tên đăng nhập hoặc email đã tồn tại.');
  expect(screen.queryByText('one-time-password')).toBeNull();
});

it('explains an account created in Keycloak but not recorded', async () => {
  accountFixture({ createStatus: 503 });
  render(<People token="tok" />);

  await fillCreate();
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Tạo tài khoản' })); });

  expect(within(screen.getByRole('dialog')).getByRole('alert').textContent).toBe(
    'Tài khoản đã được tạo trong Keycloak nhưng chưa được ghi nhận. Hãy dùng “Đặt lại mật khẩu” cho tài khoản này để lấy mật khẩu tạm mới.',
  );
  expect(screen.queryByText('one-time-password')).toBeNull();
});

it('hides the disable action on the caller own row', async () => {
  accountFixture();
  render(<People token="tok" currentUserID="u-an" />);

  expect(await screen.findByRole('button', { name: 'Sửa An Nguyễn' })).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Vô hiệu hóa An Nguyễn' })).toBeNull();
  expect(screen.getByRole('button', { name: 'Đặt lại mật khẩu An Nguyễn' })).toBeTruthy();
});

it('maps the self-disable 409 to the Vietnamese reason', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(
    Response.json({ error: 'you cannot disable your own account' }, { status: 409 }),
  ));
  await expect(updateIdentityAccount('tok', 'u-me', { enabled: false })).rejects.toMatchObject({
    status: 409, message: 'Bạn không thể vô hiệu hóa tài khoản của chính mình.',
  });
});

it('confirms before disabling and PATCHes enabled=false', async () => {
  const { calls } = accountFixture();
  render(<People token="tok" />);

  fireEvent.click(await screen.findByRole('button', { name: 'Vô hiệu hóa An Nguyễn' }));
  const dialog = screen.getByRole('dialog');
  expect(within(dialog).getByText(/sẽ không đăng nhập được/)).toBeTruthy();

  await act(async () => { fireEvent.click(within(dialog).getByRole('button', { name: 'Vô hiệu hóa' })); });

  const patch = calls.filter(call => call.method === 'PATCH' && call.path === '/api/identity/users/u-an');
  expect(patch).toHaveLength(1);
  expect(patch[0].body).toEqual({ enabled: false });
  expect(await screen.findByRole('cell', { name: 'Đã khoá' })).toBeTruthy();
});

it('edits an account with values prefilled from GET', async () => {
  const { calls } = accountFixture();
  render(<People token="tok" />);

  fireEvent.click(await screen.findByRole('button', { name: 'Sửa An Nguyễn' }));
  const email = await screen.findByLabelText('Email');
  expect((email as HTMLInputElement).value).toBe('an.nguyen@example.invalid');
  expect((screen.getByLabelText('Họ') as HTMLInputElement).value).toBe('Nguyễn');
  fireEvent.change(email, { target: { value: 'an.moi@example.invalid' } });
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Lưu thay đổi' })); });

  expect(calls.some(call => call.method === 'GET' && call.path === '/api/identity/users/u-an')).toBe(true);
  const patch = calls.filter(call => call.method === 'PATCH' && call.path === '/api/identity/users/u-an');
  expect(patch[0].body).toMatchObject({ email: 'an.moi@example.invalid' });
});

it('resets a password after confirmation and shows it once', async () => {
  const { calls } = accountFixture();
  render(<People token="tok" />);

  fireEvent.click(await screen.findByRole('button', { name: 'Đặt lại mật khẩu An Nguyễn' }));
  const dialog = screen.getByRole('dialog');
  await act(async () => { fireEvent.click(within(dialog).getByRole('button', { name: 'Đặt lại mật khẩu' })); });

  expect(calls.some(call => call.method === 'POST' && call.path === '/api/identity/users/u-an/password-reset')).toBe(true);
  expect(screen.getByText('reset-password')).toBeTruthy();
  expect(screen.getByRole('note').textContent).toMatch(/chỉ hiện một lần/);
});
