// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
// @vitest-environment jsdom

import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { AgentDrawer } from './AgentDrawer';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it('loads on first open and retains the transcript, draft and exact retry across close and reopen', async () => {
  await import('./AgentChat');
  const attempts: { key: string | null; body: BodyInit | null | undefined }[] = [];
  const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === 'POST') {
      attempts.push({ key: new Headers(init.headers).get('Idempotency-Key'), body: init.body });
      if (attempts.length === 1) throw new TypeError('network');
      return Response.json({ status: 'ANSWERED', answer: 'New answer', citations: [], message_seq: 3 });
    }
    if (String(input).endsWith('/thread')) {
      return Response.json({
        messages: [{ id: 'm1', seq: 1, role: 'ASSISTANT', status: 'COMPLETE', content: 'Earlier answer' }],
        next_after_seq: null,
      });
    }
    return Response.json({ conversations: [{ id: 'thread', title: 'Policy chat' }], next_cursor: null });
  });
  vi.stubGlobal('fetch', fetcher);

  const props = { token: 'token-a', userID: 'user-a', pendingTurns: {}, onClose: vi.fn() };
  const view = render(<AgentDrawer {...props} open={false} />);
  expect(fetcher).toHaveBeenCalledTimes(0);
  view.rerender(<AgentDrawer {...props} open />);
  const drawer = within(screen.getByRole('dialog', { name: 'Trợ lý' }));
  expect(document.activeElement).toBe(drawer.getByRole('button', { name: 'Đóng trợ lý' }));
  const header = within(await drawer.findByRole('group', { name: 'Điều khiển trợ lý' }));
  const history = header.getByRole('button', { name: 'Lịch sử trò chuyện' });
  expect(history.getAttribute('aria-expanded')).toBe('false');
  expect(header.getAllByRole('button')).toHaveLength(6);
  fireEvent.click(history);
  fireEvent.click(await drawer.findByRole('button', { name: 'Policy chat' }));
  expect(history.getAttribute('aria-expanded')).toBe('false');
  await drawer.findByText('Earlier answer');
  const question = drawer.getByRole<HTMLTextAreaElement>('textbox', { name: 'Câu hỏi' });
  fireEvent.change(question, { target: { value: 'Draft question' } });

  fireEvent.keyDown(question, { key: 'Escape' });
  expect(props.onClose).toHaveBeenCalledOnce();
  view.rerender(<AgentDrawer {...props} open={false} />);
  expect(screen.queryByRole('dialog', { name: 'Trợ lý' })).toBeNull();
  view.rerender(<AgentDrawer {...props} open />);
  expect(drawer.getByText('Earlier answer')).toBeTruthy();
  expect(drawer.getByRole<HTMLTextAreaElement>('textbox', { name: 'Câu hỏi' }).value).toBe('Draft question');
  fireEvent.click(drawer.getByRole('button', { name: 'Gửi' }));
  await drawer.findByText(/Chưa xác định/);

  fireEvent.click(drawer.getByRole('button', { name: 'Đóng trợ lý' }));
  expect(props.onClose).toHaveBeenCalledTimes(2);
  view.rerender(<AgentDrawer {...props} open={false} />);
  view.rerender(<AgentDrawer {...props} open />);
  fireEvent.click(drawer.getByRole('button', { name: 'Thử lại' }));
  await drawer.findByText('New answer');
  expect(attempts).toHaveLength(2);
  expect(attempts[0].key).toBeTruthy();
  expect(attempts[1]).toEqual(attempts[0]);
});

it('requires a fresh request to reopen a protected citation preview', async () => {
  let previews = 0;
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes('/citations/')) {
      if (++previews > 1) return new Response('', { status: 403 });
      return Response.json({ title: 'Policy excerpt', snippet: 'Restricted preview text' });
    }
    if (url.endsWith('/thread')) {
      return Response.json({
        messages: [{
          id: 'm1', seq: 1, role: 'ASSISTANT', status: 'COMPLETE', content: '',
          response: {
            status: 'ANSWERED', answer: 'Historical answer',
            citations: [{
              title: 'Open policy',
              url: '/api/cap/ai/conversations/thread/citations/k?document_id=d&version_id=v&message_seq=1',
            }],
          },
        }],
        next_after_seq: null,
      });
    }
    return Response.json({ conversations: [{ id: 'thread', title: 'Policy chat' }], next_cursor: null });
  }));

  const props = { token: 'token-a', userID: 'user-a', pendingTurns: {}, onClose: vi.fn() };
  const view = render(<AgentDrawer {...props} open />);
  fireEvent.click(await screen.findByRole('button', { name: 'Lịch sử trò chuyện' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Policy chat' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Nguồn 1: Open policy' }));
  await screen.findByText('Restricted preview text');

  view.rerender(<AgentDrawer {...props} open={false} />);
  view.rerender(<AgentDrawer {...props} open />);
  expect(screen.getByText('Historical answer')).toBeTruthy();
  expect(screen.queryByText('Restricted preview text')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Nguồn 1: Open policy' }));
  await screen.findByText(/Trích dẫn này không khả dụng/i);
  expect(previews).toBe(2);
});

it('preserves the selected chat, draft and pending request through layout changes', async () => {
  let finish!: (response: Response) => void;
  const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === 'POST') return new Promise<Response>(resolve => { finish = resolve; });
    if (String(input).endsWith('/thread')) return Response.json({ messages: [], next_after_seq: null });
    return Response.json({ conversations: [{ id: 'thread', title: 'Policy chat' }], next_cursor: null });
  });
  vi.stubGlobal('fetch', fetcher);
  vi.stubGlobal('innerWidth', 1440);
  const onClose = vi.fn();
  render(<AgentDrawer token="token" userID="user" open pendingTurns={{}} onClose={onClose} />);
  const dialog = screen.getByRole('dialog', { name: 'Trợ lý' });
  fireEvent.click(await screen.findByRole('button', { name: 'Lịch sử trò chuyện' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Policy chat' }));
  await screen.findByText('Chưa có tin nhắn nào.');
  const draft = screen.getByRole<HTMLTextAreaElement>('textbox', { name: 'Câu hỏi' });
  fireEvent.change(draft, { target: { value: 'Draft' } });
  const resize = screen.getByRole('separator', { name: 'Độ rộng trợ lý' });
  expect(screen.queryByRole('slider')).toBeNull();
  expect(resize.getAttribute('aria-valuemin')).toBe('24');
  expect(resize.getAttribute('aria-valuemax')).toBe('55');
  expect(resize.getAttribute('aria-valuenow')).toBe('26.25');
  fireEvent.keyDown(resize, { key: 'Home' });
  fireEvent.keyDown(resize, { key: 'ArrowRight' });
  expect(resize.getAttribute('aria-valuenow')).toBe('24');
  fireEvent.keyDown(resize, { key: 'End' });
  fireEvent.keyDown(resize, { key: 'ArrowLeft' });
  expect(resize.getAttribute('aria-valuenow')).toBe('55');
  fireEvent.keyDown(resize, { key: 'ArrowRight' });
  expect(resize.getAttribute('aria-valuenow')).toBe('54');
  fireEvent.click(screen.getByRole('button', { name: 'Mở rộng trợ lý' }));
  expect(resize.getAttribute('aria-valuenow')).toBe('37.5');
  expect(draft.value).toBe('Draft');
  fireEvent.keyDown(draft, { key: 'Enter' });
  await screen.findByText('Đang chờ trợ lý trả lời…');
  const fullscreen = screen.getByRole('button', { name: 'Toàn màn hình' });
  fullscreen.focus();
  fireEvent.click(fullscreen);
  expect(dialog.getAttribute('aria-modal')).toBe('true');
  expect(screen.getByRole('textbox', { name: 'Câu hỏi' })).toBe(draft);
  expect(document.activeElement).toBe(fullscreen);
  const history = screen.getByRole('button', { name: 'Lịch sử trò chuyện' });
  expect(history.getAttribute('aria-expanded')).toBe('true');
  fireEvent.click(history);
  expect(history.getAttribute('aria-expanded')).toBe('false');
  fireEvent.keyDown(fullscreen, { key: 'Escape' });
  expect(dialog.getAttribute('aria-modal')).toBeNull();
  expect(onClose).not.toHaveBeenCalled();
  expect(resize.isConnected).toBe(false);
  const restored = screen.getByRole('separator', { name: 'Độ rộng trợ lý' });
  expect(restored.getAttribute('aria-valuenow')).toBe('37.5');
  fireEvent.click(screen.getByRole('button', { name: 'Thu gọn trợ lý' }));
  expect(restored.getAttribute('aria-valuenow')).toBe('54');
  vi.stubGlobal('innerWidth', 1024);
  fireEvent(window, new Event('resize'));
  expect(restored.getAttribute('aria-valuemax')).toBe('29');
  expect(restored.getAttribute('aria-valuenow')).toBe('29');
  finish(Response.json({ status: 'ANSWERED', answer: 'New answer', citations: [], message_seq: 2 }));
  await screen.findByText('New answer');
  expect(fetcher).toHaveBeenCalledTimes(3);
});

it('shows a mobile modal with working close and hides desktop sizing controls', async () => {
  vi.stubGlobal('matchMedia', vi.fn(() => ({
    matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn(),
  })));
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ conversations: [], next_cursor: null })));
  const onClose = vi.fn();
  render(<AgentDrawer token="token" userID="user" open pendingTurns={{}} onClose={onClose} />);
  const dialog = screen.getByRole('dialog', { name: 'Trợ lý' });
  expect(dialog.getAttribute('aria-modal')).toBe('true');
  expect(screen.queryByRole('separator')).toBeNull();
  expect(screen.queryByRole('button', { name: 'Toàn màn hình' })).toBeNull();
  fireEvent.click(await screen.findByRole('button', { name: 'Lịch sử trò chuyện' }));
  await screen.findByText('Chưa có cuộc trò chuyện nào.');
  fireEvent.keyDown(dialog, { key: 'Escape' });
  expect(onClose).toHaveBeenCalledOnce();
});

it('ends captured resize on pointer up, cancel and lost capture', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ conversations: [], next_cursor: null })));
  vi.stubGlobal('innerWidth', 1440);
  render(<AgentDrawer token="token" userID="user" open pendingTurns={{}} onClose={() => {}} />);
  await screen.findByRole('group', { name: 'Điều khiển trợ lý' });
  const resize = screen.getByRole('separator', { name: 'Độ rộng trợ lý' });
  const capture = vi.fn();
  const release = vi.fn();
  Object.assign(resize, { setPointerCapture: capture, hasPointerCapture: () => true, releasePointerCapture: release });
  const value = () => resize.getAttribute('aria-valuenow');
  for (const [index, name] of ['pointerUp', 'pointerCancel', 'lostPointerCapture'].entries()) {
    fireEvent.pointerDown(resize, { clientX: 800, pointerId: 7, button: 0, isPrimary: true });
    fireEvent.pointerMove(resize, { clientX: 768, pointerId: 7 });
    expect(Number(value())).toBe(28.25 + index * 2);
    fireEvent[name as 'pointerUp'](resize, { pointerId: 7 });
    fireEvent.pointerMove(resize, { clientX: 688, pointerId: 7 });
    expect(Number(value())).toBe(28.25 + index * 2);
  }
  expect(capture).toHaveBeenCalledTimes(3);
  expect(release).toHaveBeenCalledTimes(2);
});
