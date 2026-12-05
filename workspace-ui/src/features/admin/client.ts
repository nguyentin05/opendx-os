// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { bearer } from '../../auth';

export interface Account { id: string; email: string; display_name: string; status: string; roles: string[] }
export interface GrantableRole { name: string; description: string; app_id?: string; cap_id?: string }

export class AdminRequestError extends Error {
  constructor(readonly status: number, message: string, readonly body?: unknown) {
    super(message);
    this.name = 'AdminRequestError';
  }
}

const messages: Record<number, string> = {
  401: 'Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại.',
  403: 'Bạn không còn quyền quản trị người dùng. Hãy làm mới quyền.',
  404: 'Không tìm thấy tài khoản, hoặc vai trò không còn hiệu lực.',
  409: 'Không thể thay đổi vai trò này tại đây.',
};

interface RequestOptions {
  // A JSON request body, sent with the matching content type.
  json?: unknown;
  // Status messages for this call. A caller that passes them names the
  // outcome itself, so the API reason is not appended.
  messages?: Record<number, string>;
}

async function request<T>(
  token: string, path: string, signal?: AbortSignal, method = 'GET', init: RequestInit = {},
  options: RequestOptions = {},
): Promise<T> {
  const response = await fetch(path, {
    ...init,
    method,
    signal,
    headers: {
      Authorization: bearer(token),
      ...(options.json === undefined ? {} : { 'Content-Type': 'application/json' }),
      ...init.headers,
    },
    body: options.json === undefined ? init.body : JSON.stringify(options.json),
  });
  if (!response.ok) {
    let body: unknown;
    try {
      body = await response.json();
    } catch {
      // A missing body keeps the status message.
    }
    const apiError = typeof body === 'object' && body !== null && 'error' in body
      && typeof (body as { error: unknown }).error === 'string' ? (body as { error: string }).error : '';
    // 404 and 409 of the role calls carry the reason the operator needs; show
    // it as written.
    const detail = options.messages === undefined && (response.status === 404 || response.status === 409) ? apiError : '';
    const message = (options.messages ?? messages)[response.status]
      ?? 'Dịch vụ tạm thời không phản hồi. Hãy thử lại sau ít phút.';
    throw new AdminRequestError(response.status, detail ? message + ' (' + detail + ')' : message, body);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export async function listAccounts(token: string, signal?: AbortSignal): Promise<Account[]> {
  return (await request<{ users: Account[] }>(token, '/api/auth/users', signal)).users;
}

export async function listRoles(token: string, signal?: AbortSignal): Promise<GrantableRole[]> {
  return (await request<{ roles: GrantableRole[] }>(token, '/api/auth/roles', signal)).roles;
}

export function changeRole(token: string, userID: string, role: string, grant: boolean): Promise<void> {
  const path = '/api/auth/users/' + encodeURIComponent(userID) + '/roles/' + encodeURIComponent(role);
  return request(token, path, undefined, grant ? 'PUT' : 'DELETE');
}

export interface AppIndexingFailure {
  document_id: string;
  revision: number;
  app_id: string;
  error_code: string | null;
}

export interface AppIndexingFailures {
  failures: AppIndexingFailure[];
  next_cursor?: string | null;
}

export function listAppIndexingFailures(token: string, signal: AbortSignal, cursor = '') {
  const path = '/api/cap/ai/app-indexing-failures' + (cursor ? '?cursor=' + encodeURIComponent(cursor) : '');
  return request<AppIndexingFailures>(token, path, signal, 'GET', {
    cache: 'no-store', headers: { 'X-Hasura-Role': 'role_operator' },
  });
}

export function retryAppIndexing(
  token: string, signal: AbortSignal, doc: AppIndexingFailure, acceptUncertain: boolean,
) {
  const path = '/api/cap/ai/documents/' + encodeURIComponent(doc.document_id) + '/retry';
  return request<void>(token, path, signal, 'POST', {
    headers: {
      'X-Hasura-Role': 'role_operator', 'Content-Type': 'application/json',
      'If-Match': `"${doc.revision}"`,
    },
    body: JSON.stringify({ accept_uncertain: acceptUncertain }),
  });
}

export interface IdentityAccount {
  id: string;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  enabled: boolean;
}

export interface CreatedIdentityAccount extends IdentityAccount {
  temporary_password?: string;
}

// The identity endpoints create and maintain Keycloak accounts; the platform
// mirror follows them. Temporary passwords appear only in the create and reset
// responses.
const identityMessages: Record<number, string> = {
  400: 'Thông tin tài khoản chưa hợp lệ.',
  401: 'Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại.',
  403: 'Bạn không còn quyền quản trị tài khoản. Hãy làm mới quyền.',
  404: 'Không tìm thấy tài khoản.',
  409: 'Tên đăng nhập hoặc email đã tồn tại.',
  503: 'Dịch vụ tài khoản tạm thời không phản hồi. Hãy thử lại sau ít phút.',
};

export async function createIdentityAccount(
  token: string, input: { username: string; email: string; first_name: string; last_name: string },
): Promise<CreatedIdentityAccount> {
  try {
    return await request<CreatedIdentityAccount>(token, '/api/identity/users', undefined, 'POST', {},
      { json: input, messages: identityMessages });
  } catch (failure) {
    // Keycloak created the account but the platform did not record it. The
    // reset endpoint recovers it, and the body names the account.
    if (failure instanceof AdminRequestError && failure.status === 503
      && typeof (failure.body as { id?: unknown } | undefined)?.id === 'string') {
      throw new AdminRequestError(503,
        'Tài khoản đã được tạo trong Keycloak nhưng chưa được ghi nhận. Hãy dùng “Đặt lại mật khẩu” cho tài khoản này để lấy mật khẩu tạm mới.',
        failure.body);
    }
    throw failure;
  }
}

export function getIdentityAccount(token: string, id: string, signal?: AbortSignal): Promise<IdentityAccount> {
  return request<IdentityAccount>(token, '/api/identity/users/' + encodeURIComponent(id), signal, 'GET', {},
    { messages: identityMessages });
}

export async function updateIdentityAccount(
  token: string, id: string, patch: { email?: string; first_name?: string; last_name?: string; enabled?: boolean },
): Promise<IdentityAccount> {
  try {
    return await request<IdentityAccount>(token, '/api/identity/users/' + encodeURIComponent(id), undefined,
      'PATCH', {}, { json: patch, messages: identityMessages });
  } catch (failure) {
    if (failure instanceof AdminRequestError && failure.status === 409 && patch.enabled === false) {
      throw new AdminRequestError(409, 'Bạn không thể vô hiệu hóa tài khoản của chính mình.', failure.body);
    }
    throw failure;
  }
}

export async function resetIdentityPassword(token: string, id: string): Promise<string> {
  const body = await request<{ temporary_password: string }>(
    token, '/api/identity/users/' + encodeURIComponent(id) + '/password-reset', undefined, 'POST', {},
    { messages: identityMessages },
  );
  return body.temporary_password;
}
