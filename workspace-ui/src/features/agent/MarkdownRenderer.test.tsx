// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
// @vitest-environment jsdom

import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { MarkdownRenderer } from './MarkdownRenderer';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it('renders GFM and highlights known languages with plain fallback', () => {
  const { container } = render(<MarkdownRenderer content={[
    '# Guide', '', '> A quote', '', '- [x] **Done**', '', '| A | B |', '| - | - |',
    '| 1 | 2 |', '', 'Use `code`.', '', '```js', 'const x = 1;', '```',
    '', '```unknown', 'plain', '```',
  ].join('\n')} />);
  expect(screen.getByRole('heading', { name: 'Guide' })).toBeTruthy();
  expect(screen.getByRole('region', { name: 'Bảng trong câu trả lời' }).contains(screen.getByRole('table'))).toBe(true);
  expect(screen.getByRole<HTMLInputElement>('checkbox').disabled).toBe(true);
  expect(container.querySelector('blockquote')).toBeTruthy();
  expect(container.querySelector('strong')?.textContent).toBe('Done');
  expect(container.querySelector('.hljs-keyword')?.textContent).toBe('const');
  expect(container.querySelector('.language-unknown')?.textContent).toBe('plain\n');
  expect(screen.getByText('js')).toBeTruthy();
  expect(screen.getByText('unknown')).toBeTruthy();
});

it('omits raw elements and remote media and only activates ordinary links', () => {
  const { container } = render(<MarkdownRenderer content={[
    '<video src="https://example.invalid/movie"></video>', '',
    '![photo](https://example.invalid/image)',
    '[protected](/api/cap/ai/conversations/x/citations/y)',
    '[file](file:///tmp/example)',
    '[data](data:text/plain,example)',
    '[public](https://example.invalid/page)',
    '[email](mailto:team@example.invalid)',
  ].join('\n')} />);
  expect(container.querySelector('img, video')).toBeNull();
  expect(screen.queryByRole('link', { name: /protected|file|data/ })).toBeNull();
  const link = screen.getByRole('link', { name: 'public' });
  expect(link.getAttribute('rel')).toBe('noopener noreferrer');
  expect(link.getAttribute('referrerpolicy')).toBe('no-referrer');
  expect(screen.getByRole('link', { name: 'email' })).toBeTruthy();
});

it('copies raw code and announces clipboard success or failure', async () => {
  const writeText = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error());
  vi.stubGlobal('navigator', { clipboard: { writeText } });
  render(<MarkdownRenderer content={'```js\n  const x = 1;\n\n```'} />);
  expect(screen.getByRole('region', { name: 'Mã nguồn' }).tabIndex).toBe(0);
  const copy = screen.getByRole('button', { name: 'Sao chép mã' });
  fireEvent.click(copy);
  expect(writeText).toHaveBeenCalledWith('  const x = 1;\n');
  await screen.findByText('Đã sao chép.');
  fireEvent.click(copy);
  await screen.findByText('Không sao chép được.');
});
