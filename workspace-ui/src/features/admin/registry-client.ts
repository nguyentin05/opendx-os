// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { bearer } from '../../auth';

export class RegistryRequestError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
    this.name = 'RegistryRequestError';
  }
}

const messages: Record<number, string> = {
  401: 'Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại.',
  403: 'Quyền quản trị AI không còn hiệu lực.',
  409: 'Mục này đang được sử dụng hoặc đã tồn tại.',
  422: 'Cấu hình không hợp lệ hoặc điểm kết nối không an toàn.',
};

export async function registryRequest<T>(
  token: string, signal: AbortSignal, path: string, method = 'GET', body?: object,
): Promise<T> {
  const response = await fetch('/api/cap/ai/admin' + path, {
    method,
    signal,
    cache: 'no-store',
    headers: {
      Authorization: bearer(token),
      'X-Hasura-Role': 'role_operator',
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    throw new RegistryRequestError(
      response.status,
      messages[response.status] ?? 'Dịch vụ quản trị AI tạm thời không khả dụng.',
    );
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}
