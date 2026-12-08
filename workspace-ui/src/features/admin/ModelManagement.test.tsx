// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
// @vitest-environment jsdom

import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ModelManagement } from './ModelManagement';

if (!HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.open = false;
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const hosted = {
  id: 'p-openai', name: 'OpenAI', endpoint: 'https://api.openai.com/v1',
  protocol: 'openai', enabled: true, has_api_key: true, execution: 'HOSTED',
};
const local = {
  id: 'p-local', name: 'Nội bộ', endpoint: 'http://model.local:8000/v1',
  protocol: 'openai', enabled: true, has_api_key: false, execution: 'LOCAL',
};
const disabledLocal = { ...local, id: 'p-disabled', name: 'Nội bộ tắt', enabled: false };
const hostedLLM = { revision: 'rev-llm-hosted', name: 'gpt-4o', provider_id: 'p-openai', purpose: 'LLM' };
const hostedEmbedding = { revision: 'rev-emb-hosted', name: 'text-embedding-3', provider_id: 'p-openai', purpose: 'EMBEDDING' };
const localEmbedding = { revision: 'rev-emb-local', name: 'bge-m3', provider_id: 'p-local', purpose: 'EMBEDDING' };

function slots(bindings: Partial<Record<'LLM' | 'EMBEDDING' | 'VLM' | 'RERANKER', string>> = {}) {
  return (['LLM', 'EMBEDDING', 'VLM', 'RERANKER'] as const)
    .map(purpose => ({ purpose, revision: bindings[purpose] ?? null }));
}

function settings(personal = false, application = false) {
  return { processing_settings: { allow_hosted_personal: personal, allow_hosted_application: application } };
}

function deploymentRow(
  id: string, revision: string, provider_id: string, overrides: object = {},
) {
  return {
    id, revision, provider_id, model_name: null, weight: 1, priority: 0,
    rpm: null, tpm: null, enabled: true, ...overrides,
  };
}

function registry(overrides: Record<string, any> = {}) {
  const value: any = {
    providers: [hosted], models: [hostedLLM], slots: slots({ LLM: 'rev-llm-hosted' }),
    operations: [], assistant_settings: { working_context_limit: 16384 }, ...settings(), ...overrides,
  };
  if (value.deployments === undefined) {
    value.deployments = value.models.flatMap((model: any) => {
      const provider = value.providers.find((row: any) => row.id === model.provider_id);
      return provider ? [deploymentRow('d-' + model.revision, model.revision, provider.id)] : [];
    });
  }
  return value;
}

function serve(value: object) {
  vi.stubGlobal('fetch', vi.fn(async (input: string) => {
    if (input === '/api/cap/ai/admin/registry') return Response.json(structuredClone(value));
    return new Response(null, { status: 500 });
  }));
}

async function renderSettings(value: object = {}) {
  serve(registry(value));
  render(<ModelManagement token="tok" />);
  fireEvent.click(screen.getByRole('tab', { name: 'Chính sách' }));
  return screen.findByRole('region', { name: 'Chính sách tri thức' });
}

function openPolicies() {
  fireEvent.click(screen.getByRole('tab', { name: 'Chính sách' }));
}

async function openModels() {
  fireEvent.click(screen.getByRole('tab', { name: 'Models & Providers' }));
  return screen.findByRole('table');
}

async function openDetail(modelName = 'gpt-4o') {
  const table = await openModels();
  const row = within(table).getByRole('row', { name: new RegExp(modelName) });
  fireEvent.click(within(row).getByRole('button', { name: 'Chi tiết' }));
  return screen.getByRole('dialog', { name: 'Chi tiết model' });
}

function openKnowledge() {
  fireEvent.click(screen.getByRole('tab', { name: 'Knowledge' }));
}

function toggle(region: HTMLElement, name: string) {
  return within(region).getByRole('checkbox', { name }) as HTMLInputElement;
}

it('renders exactly two editable hosted knowledge controls and read-only explanations', async () => {
  const region = await renderSettings();
  expect(within(region).getAllByRole('checkbox')).toHaveLength(2);
  expect(toggle(region, 'Tri thức cá nhân').checked).toBe(false);
  expect(toggle(region, 'Tri thức ứng dụng').checked).toBe(false);
  expect(within(region).getByText(/Câu hỏi không cần/)).toBeTruthy();
  expect(within(region).getByText(/Mô hình nội bộ/)).toBeTruthy();
});

it('has no approval matrix, per-app list, per-purpose approval or delete control', async () => {
  await renderSettings();
  expect(screen.queryByRole('table', { name: 'Chính sách xử lý dữ liệu' })).toBeNull();
  expect(screen.queryByRole('region', { name: 'Danh sách chính sách' })).toBeNull();
  expect(screen.queryByRole('button', { name: /Xóa chính sách/ })).toBeNull();
  expect(screen.queryByLabelText('Loại dữ liệu để chặn')).toBeNull();
});

function mutableFixture(initial: object) {
  const state = { registry: structuredClone(initial), mutations: [] as Array<Record<string, unknown>>, failReload: false };
  let reads = 0;
  const fetch = vi.fn(async (input: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    if (input === '/api/cap/ai/admin/registry') {
      reads += 1;
      if (state.failReload && reads > 1) return new Response(null, { status: 503 });
      return Response.json(structuredClone(state.registry));
    }
    if (method === 'PATCH' && input === '/api/cap/ai/admin/processing-settings') {
      const body = JSON.parse(String(init?.body));
      state.mutations.push(body);
      const current = (state.registry as { processing_settings: Record<string, boolean> }).processing_settings;
      state.registry = { ...state.registry, processing_settings: { ...current, ...body } } as object;
      return Response.json((state.registry as { processing_settings: object }).processing_settings);
    }
    return new Response(null, { status: 500 });
  });
  vi.stubGlobal('fetch', fetch);
  return state;
}

function deploymentFixture(initial: object) {
  const state = {
    registry: structuredClone(initial) as any,
    mutations: [] as Array<{ method: string; path: string; body?: any }>,
    failReload: false,
  };
  let reads = 0;
  vi.stubGlobal('fetch', vi.fn(async (input: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    if (input === '/api/cap/ai/admin/registry') {
      reads += 1;
      if (state.failReload && reads > 1) return new Response(null, { status: 503 });
      return Response.json(structuredClone(state.registry));
    }
    if (method === 'POST' && input.includes('/probe')) {
      state.mutations.push({ method, path: input });
      return Response.json({ state: 'SUCCEEDED' });
    }
    if (method === 'POST' && input === '/api/cap/ai/admin/deployments') {
      const body = JSON.parse(String(init?.body));
      state.mutations.push({ method, path: input, body });
      state.registry.deployments = [
        ...state.registry.deployments,
        { id: 'd-new', enabled: true, ...body },
      ];
      return Response.json({ id: 'd-new' });
    }
    if (method === 'PATCH' && input.startsWith('/api/cap/ai/admin/deployments/')) {
      const body = JSON.parse(String(init?.body));
      state.mutations.push({ method, path: input, body });
      const id = input.split('/').pop();
      state.registry.deployments = state.registry.deployments.map((row: any) =>
        row.id === id ? { ...row, ...body } : row);
      return new Response(null, { status: 204 });
    }
    if (method === 'DELETE' && input.startsWith('/api/cap/ai/admin/deployments/')) {
      state.mutations.push({ method, path: input });
      const id = input.split('/').pop();
      state.registry.deployments = state.registry.deployments.filter((row: any) => row.id !== id);
      return new Response(null, { status: 204 });
    }
    return new Response(null, { status: 500 });
  }));
  return state;
}

const contextLabel = 'Giới hạn ngữ cảnh làm việc (token)';
const saveContextLabel = 'Lưu giới hạn ngữ cảnh';

async function contextInput() {
  return await screen.findByRole('spinbutton', { name: contextLabel }) as HTMLInputElement;
}

it('shows the server value and saves the working context limit as an integer', async () => {
  let confirmed = 24576;
  const writes: unknown[] = [];
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    if (path === '/api/cap/ai/admin/registry')
      return Response.json(registry({ assistant_settings: { working_context_limit: confirmed } }));
    if (path === '/api/cap/ai/admin/assistant-settings' && init?.method === 'PATCH') {
      writes.push(JSON.parse(String(init.body)));
      confirmed = 32768;
      return Response.json({ working_context_limit: confirmed });
    }
    return new Response(null, { status: 500 });
  }));
  render(<ModelManagement token="tok" />);
  openPolicies();
  const input = await contextInput();
  expect(input.valueAsNumber).toBe(24576);
  expect(within(screen.getByRole('group', { name: 'Cấu hình trợ lý' })).getAllByRole('spinbutton')).toHaveLength(1);
  fireEvent.change(input, { target: { value: '32768' } });
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: saveContextLabel })); });
  expect(writes).toEqual([{ working_context_limit: 32768 }]);
  expect(input.valueAsNumber).toBe(32768);
  expect(screen.getByText('Đã lưu thay đổi.')).toBeTruthy();
});

it('rejects out-of-range and fractional working context limits', async () => {
  serve(registry());
  render(<ModelManagement token="tok" />);
  openPolicies();
  const input = await contextInput();
  const fetch = vi.mocked(globalThis.fetch);
  for (const value of ['4095', '1048577', '16384.5']) {
    fireEvent.change(input, { target: { value } });
    expect(input.checkValidity()).toBe(false);
    await act(async () => { fireEvent.submit(input.form!); });
  }
  expect(fetch.mock.calls.filter(([, init]) => init?.method === 'PATCH')).toHaveLength(0);
});

it('restores the confirmed working context limit when saving fails', async () => {
  serve(registry());
  render(<ModelManagement token="tok" />);
  openPolicies();
  const input = await contextInput();
  fireEvent.change(input, { target: { value: '32768' } });
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: saveContextLabel })); });
  expect(screen.getByRole('alert').textContent).toBe('Dịch vụ quản trị AI tạm thời không khả dụng.');
  expect(input.valueAsNumber).toBe(16384);
});

it('locks the context limit during a save and a stale registry until it is reloaded', async () => {
  let release: (response: Response) => void = () => {};
  const pending = new Promise<Response>(resolve => { release = resolve; });
  let reads = 0;
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    if (path === '/api/cap/ai/admin/registry') {
      reads += 1;
      if (reads === 2) return new Response(null, { status: 503 });
      return Response.json(registry({ assistant_settings: { working_context_limit: reads === 1 ? 16384 : 65536 } }));
    }
    if (path === '/api/cap/ai/admin/assistant-settings' && init?.method === 'PATCH') return pending;
    return new Response(null, { status: 500 });
  }));
  render(<ModelManagement token="tok" />);
  openPolicies();
  const input = await contextInput();
  const submit = screen.getByRole('button', { name: saveContextLabel });
  fireEvent.change(input, { target: { value: '32768' } });
  fireEvent.click(submit);
  expect(input.matches(':disabled')).toBe(true);
  expect(submit.matches(':disabled')).toBe(true);
  await act(async () => { release(Response.json({ working_context_limit: 32768 })); });
  expect(screen.getByRole('alert').textContent).toMatch(/Đã lưu nhưng chưa đọc lại/);
  expect(input.valueAsNumber).toBe(32768);
  expect(input.matches(':disabled')).toBe(true);
  expect(submit.matches(':disabled')).toBe(true);
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Đọc lại cấu hình' })); });
  expect(input.valueAsNumber).toBe(65536);
  expect(input.matches(':disabled')).toBe(false);
  expect(submit.matches(':disabled')).toBe(false);
});

it('toggling personal PATCHes one field and rereads the registry', async () => {
  const state = mutableFixture(registry());
  render(<ModelManagement token="tok" />);
  openPolicies();
  const region = await screen.findByRole('region', { name: 'Chính sách tri thức' });
  await act(async () => { fireEvent.click(toggle(region, 'Tri thức cá nhân')); });
  expect(state.mutations).toEqual([{ allow_hosted_personal: true }]);
  const reread = await screen.findByRole('region', { name: 'Chính sách tri thức' });
  expect(toggle(reread, 'Tri thức cá nhân').checked).toBe(true);
});

it('toggling application preserves the confirmed personal state', async () => {
  const state = mutableFixture(registry(settings(true, false)));
  render(<ModelManagement token="tok" />);
  openPolicies();
  const region = await screen.findByRole('region', { name: 'Chính sách tri thức' });
  expect(toggle(region, 'Tri thức cá nhân').checked).toBe(true);
  await act(async () => { fireEvent.click(toggle(region, 'Tri thức ứng dụng')); });
  expect(state.mutations).toEqual([{ allow_hosted_application: true }]);
  const reread = await screen.findByRole('region', { name: 'Chính sách tri thức' });
  expect(toggle(reread, 'Tri thức cá nhân').checked).toBe(true);
  expect(toggle(reread, 'Tri thức ứng dụng').checked).toBe(true);
});

it('keeps the last confirmed state when a mutation fails', async () => {
  vi.stubGlobal('fetch', vi.fn(async (input: string, init?: RequestInit) => {
    if (input === '/api/cap/ai/admin/registry') return Response.json(registry());
    if ((init?.method ?? 'GET') === 'PATCH') return new Response(null, { status: 503 });
    return new Response(null, { status: 500 });
  }));
  render(<ModelManagement token="tok" />);
  openPolicies();
  const region = await screen.findByRole('region', { name: 'Chính sách tri thức' });
  await act(async () => { fireEvent.click(toggle(region, 'Tri thức cá nhân')); });
  expect(screen.getByRole('alert').textContent).toBe('Dịch vụ quản trị AI tạm thời không khả dụng.');
  const after = screen.getByRole('region', { name: 'Chính sách tri thức' });
  expect(toggle(after, 'Tri thức cá nhân').checked).toBe(false);
});

it('marks the registry stale and blocks writes when the write succeeds but reload fails', async () => {
  const state = mutableFixture(registry());
  state.failReload = true;
  render(<ModelManagement token="tok" />);
  openPolicies();
  const region = await screen.findByRole('region', { name: 'Chính sách tri thức' });
  await act(async () => { fireEvent.click(toggle(region, 'Tri thức cá nhân')); });
  expect(screen.getByRole('alert').textContent).toBe(
    'Đã lưu nhưng chưa đọc lại được cấu hình. Hãy đọc lại trước khi thay đổi tiếp.',
  );
  const disabled = screen.getByRole('region', { name: 'Chính sách tri thức' });
  expect(toggle(disabled, 'Tri thức ứng dụng').disabled).toBe(true);
  expect(state.mutations).toHaveLength(1);
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Đọc lại cấu hình' })); });
  expect(state.mutations).toHaveLength(1);
});

it('does not overlap writes on rapid toggles', async () => {
  let release: (value: Response) => void = () => {};
  const gate = new Promise<Response>(resolve => { release = resolve; });
  const mutations: string[] = [];
  let reads = 0;
  vi.stubGlobal('fetch', vi.fn(async (input: string, init?: RequestInit) => {
    if (input === '/api/cap/ai/admin/registry') {
      reads += 1;
      return Response.json(registry());
    }
    if (input === '/api/cap/ai/app-indexing-failures') return Response.json({ failures: [] });
    mutations.push(String(init?.method));
    if (mutations.length === 1) return gate;
    return Response.json({ allow_hosted_personal: true, allow_hosted_application: false });
  }));
  render(<ModelManagement token="tok" />);
  openPolicies();
  const region = await screen.findByRole('region', { name: 'Chính sách tri thức' });
  const box = toggle(region, 'Tri thức cá nhân');
  await act(async () => {
    fireEvent.click(box);
    fireEvent.click(box);
  });
  expect(mutations).toHaveLength(1);
  await act(async () => {
    release(Response.json({ allow_hosted_personal: true, allow_hosted_application: false }));
    await gate;
  });
  expect(reads).toBeGreaterThanOrEqual(2);
});

it('drops responses from a superseded token instead of committing them', async () => {
  let resolveFirst: (value: Response) => void = () => {};
  const first = new Promise<Response>(resolve => { resolveFirst = resolve; });
  const fetch = vi.fn(async (_input: string, init?: RequestInit) => {
    if (init?.signal?.aborted) throw new DOMException('aborted', 'AbortError');
    if (fetch.mock.calls.length === 1) return first;
    return Response.json(registry(settings(true, false)));
  });
  vi.stubGlobal('fetch', fetch);
  const { rerender } = render(<ModelManagement token="tok" />);
  rerender(<ModelManagement token="tok-2" />);
  openPolicies();
  const region = await screen.findByRole('region', { name: 'Chính sách tri thức' });
  expect(toggle(region, 'Tri thức cá nhân').checked).toBe(true);
  await act(async () => {
    resolveFirst(Response.json(registry()));
    await first;
  });
  const after = screen.getByRole('region', { name: 'Chính sách tri thức' });
  expect(toggle(after, 'Tri thức cá nhân').checked).toBe(true);
});

it('warns concisely when a hosted embedding is active and a knowledge class is disabled', async () => {
  const region = await renderSettings({
    providers: [hosted], models: [hostedLLM, hostedEmbedding],
    slots: slots({ LLM: 'rev-llm-hosted', EMBEDDING: 'rev-emb-hosted' }),
    ...settings(false, false),
  });
  const warnings = within(region).getByRole('list');
  expect(within(warnings).getByText(/tài liệu cá nhân/i)).toBeTruthy();
  expect(within(warnings).getByText(/tài liệu ứng dụng/i)).toBeTruthy();
});

it('does not warn when the embedding slot is local even with a hosted LLM', async () => {
  const region = await renderSettings({
    providers: [hosted, local], models: [hostedLLM, localEmbedding],
    slots: slots({ LLM: 'rev-llm-hosted', EMBEDDING: 'rev-emb-local' }),
    ...settings(false, false),
  });
  expect(within(region).queryByRole('list')).toBeNull();
});

it('does not warn when the hosted embedding classes are both enabled', async () => {
  const region = await renderSettings({
    providers: [hosted], models: [hostedLLM, hostedEmbedding],
    slots: slots({ LLM: 'rev-llm-hosted', EMBEDDING: 'rev-emb-hosted' }),
    ...settings(true, true),
  });
  expect(within(region).queryByRole('list')).toBeNull();
});

it('does not warn about policy waiting for a local embedding', async () => {
  const region = await renderSettings({
    providers: [local], models: [hostedLLM, localEmbedding],
    slots: slots({ EMBEDDING: 'rev-emb-local' }),
    ...settings(false, false),
  });
  expect(within(region).queryByText(/đang chờ/i)).toBeNull();
  expect(within(region).queryByRole('list')).toBeNull();
});

it('states that prompts go to the bound hosted provider and the flags apply to it', async () => {
  await renderSettings();
  const notice = screen.getByRole('region', { name: 'Thông báo mô hình bên ngoài' });
  expect(within(notice).getByText(/OpenAI/)).toBeTruthy();
  expect(within(notice).getByText(/Prompt|câu hỏi/i)).toBeTruthy();
  expect(within(notice).getByText(/Chính sách tri thức/)).toBeTruthy();
});

it('shows only application indexing metadata and retries with the listed revision', async () => {
  const writes = vi.fn();
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    if (path === '/api/cap/ai/admin/registry') return Response.json(registry());
    if (path.endsWith('/retry')) {
      writes(init);
      return new Response(null, { status: 204 });
    }
    return Response.json({ failures: [{
      app_id: 'hr', document_id: 'd', revision: 4,
      error_code: 'INGESTION_UNAVAILABLE', title: 'Private document text',
    }] });
  }));
  render(<ModelManagement token="tok" />);
  openKnowledge();
  const button = await screen.findByRole('button', { name: 'Thử lại hr / d' });
  expect(screen.queryByText('Private document text')).toBeNull();
  fireEvent.click(button);
  await act(async () => {});
  expect(writes).toHaveBeenCalledWith(expect.objectContaining({
    headers: expect.objectContaining({ 'If-Match': '"4"', 'X-Hasura-Role': 'role_operator' }),
  }));
});

it('allows large-window model and assistant limits', async () => {
  await renderSettings();
  const context = await contextInput();
  expect(context.max).toBe('1048576');
  expect(screen.getByText(/1\.048\.576/)).toBeTruthy();

  fireEvent.click(screen.getByRole('tab', { name: 'Models & Providers' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Đăng ký model' }));
  const inputChars = screen.getByRole('spinbutton', { name: 'Input characters' }) as HTMLInputElement;
  const outputTokens = screen.getByRole('spinbutton', { name: 'Output tokens' }) as HTMLInputElement;
  expect(inputChars.max).toBe('4000000');
  expect(outputTokens.max).toBe('65536');
});

it('shows deployment scope and keeps a slot active when the legacy provider is gone', async () => {
  serve(registry({
    providers: [local],
    models: [{ ...hostedLLM, provider_id: null }],
    deployments: [deploymentRow('d-local', 'rev-llm-hosted', 'p-local')],
  }));
  render(<ModelManagement token="tok" />);
  const table = await openModels();
  const row = within(table).getByRole('row', { name: /gpt-4o/ });
  expect(within(row).getByText('Nội bộ')).toBeTruthy();
  expect(within(row).getByText('LOCAL')).toBeTruthy();

  const slot = screen.getByRole('article', { name: 'Model slot LLM' });
  expect(within(slot).getByText('Đang sử dụng')).toBeTruthy();
  expect(within(slot).getByText('Nội bộ · LOCAL')).toBeTruthy();

  const provider = screen.getByRole('article', { name: 'Provider Nội bộ' });
  expect(within(provider).getByText(/1 model/)).toBeTruthy();
});

it('shows zero active deployments when every deployment is disabled', async () => {
  serve(registry({
    deployments: [deploymentRow('d-off', 'rev-llm-hosted', 'p-openai', { enabled: false })],
  }));
  render(<ModelManagement token="tok" />);
  const table = await openModels();
  const row = within(table).getByRole('row', { name: /gpt-4o/ });
  expect(within(row).getByText('0 đang bật')).toBeTruthy();

  const slot = screen.getByRole('article', { name: 'Model slot LLM' });
  expect(within(slot).getByText('Không khả dụng')).toBeTruthy();
  expect(within(slot).getByText('Không có deployment đang bật')).toBeTruthy();
});

it('does not warn when an embedding revision has both local and hosted deployments', async () => {
  const region = await renderSettings({
    providers: [hosted, local],
    models: [hostedLLM, hostedEmbedding],
    slots: slots({ LLM: 'rev-llm-hosted', EMBEDDING: 'rev-emb-hosted' }),
    deployments: [
      deploymentRow('d-emb-hosted', 'rev-emb-hosted', 'p-openai'),
      deploymentRow('d-emb-local', 'rev-emb-hosted', 'p-local'),
    ],
    ...settings(false, false),
  });
  expect(within(region).queryByRole('list')).toBeNull();
  const notice = screen.getByRole('region', { name: 'Thông báo mô hình bên ngoài' });
  expect(within(notice).getByText(/OpenAI/)).toBeTruthy();
  expect(within(notice).queryByText(/Nội bộ/)).toBeNull();
});

it('warns that EMBEDDING is unavailable when its only deployment is disabled', async () => {
  const region = await renderSettings({
    providers: [hosted, local],
    models: [hostedLLM, hostedEmbedding],
    slots: slots({ LLM: 'rev-llm-hosted', EMBEDDING: 'rev-emb-hosted' }),
    deployments: [deploymentRow('d-emb', 'rev-emb-hosted', 'p-openai', { enabled: false })],
    ...settings(false, false),
  });
  expect(screen.getByText(/Chưa có mô hình EMBEDDING đang hoạt động/)).toBeTruthy();
  expect(within(region).queryByText(/đang chờ/i)).toBeNull();
});

const operation = {
  revision: 'rev-llm-hosted', purpose: 'LLM', state: 'SUCCEEDED',
  input_tokens: 12, output_tokens: 34,
  created_at: '2026-12-08T10:00:00Z', finished_at: '2026-12-08T10:00:01Z',
};
const historyNote = 'Cấu hình deployment hiện tại; ledger không ghi deployment đã phục vụ.';

it('labels operation deployment as current configuration', async () => {
  serve(registry({
    providers: [hosted, local],
    slots: slots({ LLM: 'rev-llm-hosted' }),
    deployments: [
      deploymentRow('d-h', 'rev-llm-hosted', 'p-openai'),
      deploymentRow('d-l', 'rev-llm-hosted', 'p-local'),
    ],
    operations: [operation],
  }));
  render(<ModelManagement token="tok" />);
  const table = await screen.findByRole('table');
  expect(within(table).getByRole('columnheader', { name: 'Triển khai hiện tại' })).toBeTruthy();
  const row = within(table).getByRole('row', { name: /gpt-4o/ });
  expect(within(row).getByText('2 đang bật · LOCAL + HOSTED')).toBeTruthy();
  expect(within(table.closest('article')!).getByText(historyNote)).toBeTruthy();
});

it('searches operations by attached deployment provider and alias, including disabled ones', async () => {
  serve(registry({
    providers: [hosted, local, disabledLocal],
    slots: slots({ LLM: 'rev-llm-hosted' }),
    deployments: [
      deploymentRow('d-h', 'rev-llm-hosted', 'p-openai'),
      deploymentRow('d-off', 'rev-llm-hosted', 'p-disabled', { model_name: 'alias-off' }),
    ],
    operations: [operation],
  }));
  render(<ModelManagement token="tok" />);
  fireEvent.click(screen.getByRole('tab', { name: 'Live Operations' }));
  const table = await screen.findByRole('table');
  const search = screen.getByRole('searchbox', { name: 'Tìm lượt gọi' });
  fireEvent.change(search, { target: { value: 'alias-off' } });
  expect(within(table).getByRole('row', { name: /gpt-4o/ })).toBeTruthy();
  fireEvent.change(search, { target: { value: 'Nội bộ tắt' } });
  expect(within(table).getByRole('row', { name: /gpt-4o/ })).toBeTruthy();
  fireEvent.change(search, { target: { value: 'không-tồn-tại' } });
  expect(within(table).queryByRole('row', { name: /gpt-4o/ })).toBeNull();
  expect(within(table).getByText('Không có lượt gọi phù hợp.')).toBeTruthy();
});

it('lists every deployment and explains why each cannot serve', async () => {
  serve(registry({
    providers: [hosted, local, disabledLocal],
    deployments: [
      deploymentRow('d-active', 'rev-llm-hosted', 'p-openai', { model_name: 'gpt-4o-2024' }),
      deploymentRow('d-off', 'rev-llm-hosted', 'p-local', { enabled: false }),
      deploymentRow('d-provider-off', 'rev-llm-hosted', 'p-disabled'),
      deploymentRow('d-missing', 'rev-llm-hosted', 'p-missing'),
    ],
  }));
  render(<ModelManagement token="tok" />);
  const dialog = await openDetail();
  expect(within(dialog).getAllByRole('article')).toHaveLength(4);
  expect(within(dialog).getByText('Đang bật')).toBeTruthy();
  expect(within(dialog).getByText('Đã tắt')).toBeTruthy();
  expect(within(dialog).getByText('Provider đang tắt')).toBeTruthy();
  expect(within(dialog).getByText('Provider đã xóa')).toBeTruthy();
  expect(within(dialog).getByText('gpt-4o-2024')).toBeTruthy();
  expect(within(dialog).getAllByText('Theo tên revision')).toHaveLength(3);

  const disabled = within(dialog).getByRole('article', { name: 'Deployment Nội bộ' });
  expect((within(disabled).getByRole('button', { name: 'Probe' }) as HTMLButtonElement).disabled)
    .toBe(true);
  const providerOff = within(dialog).getByRole('article', { name: 'Deployment Nội bộ tắt' });
  expect((within(providerOff).getByRole('button', { name: 'Probe' }) as HTMLButtonElement).disabled)
    .toBe(true);
  const missing = within(dialog).getByRole('article', { name: 'Deployment p-missing' });
  expect((within(missing).getByRole('button', { name: 'Probe' }) as HTMLButtonElement).disabled)
    .toBe(true);
});

it('probes one deployment and shows the result inside the dialog', async () => {
  const state = deploymentFixture(registry({
    providers: [hosted, local],
    deployments: [
      deploymentRow('d-active', 'rev-llm-hosted', 'p-openai'),
      deploymentRow('d-local', 'rev-llm-hosted', 'p-local'),
    ],
  }));
  render(<ModelManagement token="tok" />);
  const dialog = await openDetail();
  const row = within(dialog).getByRole('article', { name: 'Deployment OpenAI' });
  await act(async () => {
    fireEvent.click(within(row).getByRole('button', { name: 'Probe' }));
  });
  expect(state.mutations).toEqual([{
    method: 'POST',
    path: '/api/cap/ai/admin/models/LLM/rev-llm-hosted/probe?deployment_id=d-active',
  }]);
  expect(within(dialog).getByRole('status').textContent).toContain('Kết quả kiểm tra: SUCCEEDED');
});

it('keeps the table probe revision-scoped', async () => {
  const state = deploymentFixture(registry());
  render(<ModelManagement token="tok" />);
  const table = await openModels();
  const row = within(table).getByRole('row', { name: /gpt-4o/ });
  await act(async () => {
    fireEvent.click(within(row).getByRole('button', { name: 'Probe' }));
  });
  expect(state.mutations).toEqual([{
    method: 'POST', path: '/api/cap/ai/admin/models/LLM/rev-llm-hosted/probe',
  }]);
});

it('offers no second deployment for an EMBEDDING revision', async () => {
  deploymentFixture(registry({
    providers: [hosted, local],
    models: [hostedLLM, hostedEmbedding],
    deployments: [deploymentRow('d-emb', 'rev-emb-hosted', 'p-openai')],
  }));
  render(<ModelManagement token="tok" />);
  const dialog = await openDetail('text-embedding-3');
  expect((within(dialog).getByRole('button', { name: 'Thêm deployment' }) as HTMLButtonElement).disabled).toBe(true);
  expect(within(dialog).getByText(/chỉ có một deployment/)).toBeTruthy();
  const row = within(dialog).getByRole('article', { name: 'Deployment OpenAI' });
  fireEvent.click(within(row).getByRole('button', { name: 'Sửa' }));
  const form = within(dialog).getByRole('group', { name: 'Sửa deployment' });
  expect(within(form).queryByLabelText(/Model name tại provider/)).toBeNull();
});

it('adds a deployment with the exact POST body and refreshes the list', async () => {
  const state = deploymentFixture(registry({
    providers: [hosted, local],
    deployments: [deploymentRow('d-hosted', 'rev-llm-hosted', 'p-openai')],
  }));
  render(<ModelManagement token="tok" />);
  const dialog = await openDetail();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Thêm deployment' }));
  const form = within(dialog).getByRole('group', { name: 'Thêm deployment' });
  fireEvent.change(within(form).getByLabelText('Provider'), { target: { value: 'p-local' } });
  fireEvent.change(within(form).getByLabelText('Model name tại provider (tùy chọn)'),
    { target: { value: 'llama-local' } });
  fireEvent.change(within(form).getByLabelText('Weight'), { target: { value: '2' } });
  fireEvent.change(within(form).getByLabelText('Priority'), { target: { value: '5' } });
  fireEvent.change(within(form).getByLabelText('RPM (tùy chọn)'), { target: { value: '60' } });
  fireEvent.change(within(form).getByLabelText('TPM (tùy chọn)'), { target: { value: '1000' } });
  await act(async () => {
    fireEvent.click(within(form).getByRole('button', { name: 'Lưu deployment' }));
  });
  expect(state.mutations).toEqual([{
    method: 'POST',
    path: '/api/cap/ai/admin/deployments',
    body: {
      revision: 'rev-llm-hosted', provider_id: 'p-local', model_name: 'llama-local',
      weight: 2, priority: 5, rpm: 60, tpm: 1000,
    },
  }]);
  expect(within(dialog).getByRole('article', { name: 'Deployment Nội bộ' })).toBeTruthy();
  expect(within(dialog).queryByRole('group', { name: 'Thêm deployment' })).toBeNull();
});

it('offers only compatible, unattached providers and omits an empty model_name', async () => {
  const cohere = {
    id: 'p-cohere', name: 'Cohere', endpoint: 'https://api.cohere.ai',
    protocol: 'cohere', enabled: true, has_api_key: true, execution: 'HOSTED',
  };
  const infinity = {
    id: 'p-infinity', name: 'Infinity', endpoint: 'http://infinity:7997',
    protocol: 'infinity', enabled: true, has_api_key: false, execution: 'LOCAL',
  };
  const reranker = {
    revision: 'rev-rerank', name: 'rerank-m3', provider_id: 'p-cohere',
    purpose: 'RERANKER', dimension: null, input_chars: 24000, output_tokens: 1024,
  };
  const state = deploymentFixture(registry({
    providers: [hosted, cohere, infinity],
    models: [reranker],
    slots: [],
    deployments: [deploymentRow('d-cohere', 'rev-rerank', 'p-cohere')],
  }));
  render(<ModelManagement token="tok" />);
  const dialog = await openDetail('rerank-m3');
  fireEvent.click(within(dialog).getByRole('button', { name: 'Thêm deployment' }));
  const form = within(dialog).getByRole('group', { name: 'Thêm deployment' });
  const select = within(form).getByLabelText('Provider') as HTMLSelectElement;
  expect(within(select).queryByRole('option', { name: /OpenAI/ })).toBeNull();
  expect(within(select).queryByRole('option', { name: /Cohere/ })).toBeNull();
  expect(within(select).queryByRole('option', { name: /Infinity/ })).toBeTruthy();

  await act(async () => {
    fireEvent.click(within(form).getByRole('button', { name: 'Lưu deployment' }));
  });
  expect(state.mutations[0].body).toEqual({
    revision: 'rev-rerank', provider_id: 'p-infinity', weight: 1, priority: 0,
    rpm: null, tpm: null,
  });
  expect(state.mutations[0].body).not.toHaveProperty('model_name');
});

it('does not turn the Modal form submit into a deployment write', async () => {
  const state = deploymentFixture(registry({
    providers: [hosted, local],
    deployments: [deploymentRow('d-hosted', 'rev-llm-hosted', 'p-openai')],
  }));
  render(<ModelManagement token="tok" />);
  const dialog = await openDetail();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Thêm deployment' }));
  const outer = dialog.querySelector('form')!;
  fireEvent.submit(outer);
  expect(state.mutations).toHaveLength(0);
  expect(within(dialog).getByRole('group', { name: 'Thêm deployment' })).toBeTruthy();
});

it('keeps the add form open when the POST fails', async () => {
  const value = registry({
    providers: [hosted, local],
    deployments: [deploymentRow('d-hosted', 'rev-llm-hosted', 'p-openai')],
  });
  vi.stubGlobal('fetch', vi.fn(async (input: string) => {
    if (input === '/api/cap/ai/admin/registry') return Response.json(value);
    return new Response(null, { status: 503 });
  }));
  render(<ModelManagement token="tok" />);
  const dialog = await openDetail();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Thêm deployment' }));
  const form = within(dialog).getByRole('group', { name: 'Thêm deployment' });
  await act(async () => {
    fireEvent.click(within(form).getByRole('button', { name: 'Lưu deployment' }));
  });
  expect(within(dialog).getByRole('alert').textContent)
    .toBe('Dịch vụ quản trị AI tạm thời không khả dụng.');
  expect(within(dialog).getByRole('group', { name: 'Thêm deployment' })).toBeTruthy();
});

it('edits weight, priority, limits, and model_name', async () => {
  const state = deploymentFixture(registry({
    providers: [hosted, local],
    deployments: [deploymentRow('d-1', 'rev-llm-hosted', 'p-openai', {
      model_name: 'old', rpm: 60, tpm: null,
    })],
  }));
  render(<ModelManagement token="tok" />);
  const dialog = await openDetail();
  const row = within(dialog).getByRole('article', { name: 'Deployment OpenAI' });
  fireEvent.click(within(row).getByRole('button', { name: 'Sửa' }));
  const form = within(dialog).getByRole('group', { name: 'Sửa deployment' });
  fireEvent.change(within(form).getByLabelText('Weight'), { target: { value: '3' } });
  fireEvent.change(within(form).getByLabelText('Priority'), { target: { value: '2' } });
  fireEvent.change(within(form).getByLabelText('RPM (tùy chọn)'), { target: { value: '120' } });
  fireEvent.change(within(form).getByLabelText('TPM (tùy chọn)'), { target: { value: '500' } });
  fireEvent.change(within(form).getByLabelText('Model name tại provider (tùy chọn)'),
    { target: { value: 'alias' } });
  await act(async () => {
    fireEvent.click(within(form).getByRole('button', { name: 'Lưu deployment' }));
  });
  expect(state.mutations).toEqual([{
    method: 'PATCH',
    path: '/api/cap/ai/admin/deployments/d-1',
    body: { weight: 3, priority: 2, rpm: 120, tpm: 500, model_name: 'alias' },
  }]);
  expect(within(dialog).getByText('alias')).toBeTruthy();
});

it('clears model_name and omits empty limits', async () => {
  const state = deploymentFixture(registry({
    deployments: [deploymentRow('d-1', 'rev-llm-hosted', 'p-openai', {
      model_name: 'old', rpm: 60, tpm: 100,
    })],
  }));
  render(<ModelManagement token="tok" />);
  const dialog = await openDetail();
  const row = within(dialog).getByRole('article', { name: 'Deployment OpenAI' });
  fireEvent.click(within(row).getByRole('button', { name: 'Sửa' }));
  const form = within(dialog).getByRole('group', { name: 'Sửa deployment' });
  fireEvent.change(within(form).getByLabelText('RPM (tùy chọn)'), { target: { value: '' } });
  fireEvent.change(within(form).getByLabelText('TPM (tùy chọn)'), { target: { value: '' } });
  fireEvent.change(within(form).getByLabelText('Model name tại provider (tùy chọn)'),
    { target: { value: '' } });
  await act(async () => {
    fireEvent.click(within(form).getByRole('button', { name: 'Lưu deployment' }));
  });
  expect(state.mutations[0].body).toEqual({ weight: 1, priority: 0, model_name: null });
  expect(within(dialog).getByText('Theo tên revision')).toBeTruthy();
});

it('toggles a deployment with PATCH enabled false', async () => {
  const state = deploymentFixture(registry({
    deployments: [deploymentRow('d-1', 'rev-llm-hosted', 'p-openai')],
  }));
  render(<ModelManagement token="tok" />);
  const dialog = await openDetail();
  const row = within(dialog).getByRole('article', { name: 'Deployment OpenAI' });
  await act(async () => {
    fireEvent.click(within(row).getByRole('switch', { name: 'Bật deployment OpenAI' }));
  });
  expect(state.mutations).toEqual([{
    method: 'PATCH', path: '/api/cap/ai/admin/deployments/d-1', body: { enabled: false },
  }]);
  expect(within(dialog).getByText('Đã tắt')).toBeTruthy();
  expect((within(dialog).getByRole('switch', { name: 'Bật deployment OpenAI' }) as HTMLInputElement)
    .checked).toBe(false);
});

it('warns before deleting the last active deployment and removes the row', async () => {
  const state = deploymentFixture(registry({
    deployments: [deploymentRow('d-1', 'rev-llm-hosted', 'p-openai')],
  }));
  render(<ModelManagement token="tok" />);
  const dialog = await openDetail();
  const row = within(dialog).getByRole('article', { name: 'Deployment OpenAI' });
  fireEvent.click(within(row).getByRole('button', { name: 'Xóa' }));
  const confirm = within(row).getByRole('group', { name: 'Xác nhận xóa deployment' });
  expect(within(confirm).getByText(/deployment đang bật cuối cùng/)).toBeTruthy();
  await act(async () => {
    fireEvent.click(within(confirm).getByRole('button', { name: 'Xác nhận xóa' }));
  });
  expect(state.mutations).toEqual([{
    method: 'DELETE', path: '/api/cap/ai/admin/deployments/d-1',
  }]);
  expect(within(dialog).queryByRole('article', { name: 'Deployment OpenAI' })).toBeNull();
  expect(within(dialog).getByText('Chưa có deployment.')).toBeTruthy();
});

it('marks the registry stale and blocks deployment writes when reload fails', async () => {
  const state = deploymentFixture(registry({
    deployments: [deploymentRow('d-1', 'rev-llm-hosted', 'p-openai')],
  }));
  state.failReload = true;
  render(<ModelManagement token="tok" />);
  const dialog = await openDetail();
  const row = within(dialog).getByRole('article', { name: 'Deployment OpenAI' });
  await act(async () => {
    fireEvent.click(within(row).getByRole('switch', { name: 'Bật deployment OpenAI' }));
  });
  expect(within(dialog).getByRole('alert').textContent)
    .toBe('Đã lưu nhưng chưa đọc lại được cấu hình. Hãy đọc lại trước khi thay đổi tiếp.');
  const locked = within(dialog).getByRole('switch', { name: 'Bật deployment OpenAI' });
  expect((locked as HTMLInputElement).disabled).toBe(true);
  fireEvent.click(locked);
  expect(state.mutations).toHaveLength(1);
});
