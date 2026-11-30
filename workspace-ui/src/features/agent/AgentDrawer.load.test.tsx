// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
// @vitest-environment jsdom

import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { AgentDrawer } from './AgentDrawer';

vi.mock('./AgentChat', () => { throw new Error('Assistant chunk unavailable'); });

afterEach(cleanup);

it('keeps the workspace usable if the Assistant chunk cannot load', async () => {
  const onClose = vi.fn();
  render(
    <>
      <main><button type="button">Workspace action</button></main>
      <AgentDrawer token="token" userID="user" open pendingTurns={{}} onClose={onClose} />
    </>,
  );
  await screen.findByText('Trợ lý tạm thời không khả dụng.');
  expect(screen.getByRole('button', { name: 'Workspace action' })).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Đóng trợ lý' }));
  expect(onClose).toHaveBeenCalledOnce();
});
