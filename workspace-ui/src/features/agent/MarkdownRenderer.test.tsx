// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
// @vitest-environment jsdom

import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import type { Citation } from './client';
import { MarkdownRenderer, hasInlineCitation } from './MarkdownRenderer';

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

const key = '11111111-1111-4111-8111-111111111111';
const other = '22222222-2222-4222-8222-222222222222';
const citation: Citation = {
  id: key,
  title: 'Safety handbook',
  url: '/api/cap/ai/conversations/c/citations/' + key,
  section_path: 'Safety > Valves',
};

it('renders a matched inline citation as a button that opens the preview', () => {
  const onCitation = vi.fn();
  render(
    <MarkdownRenderer
      content={`Inspect the valve ([Valves](#cite-${key})).`}
      citations={{ [key]: citation }}
      onCitation={onCitation}
    />,
  );
  const button = screen.getByRole('button', { name: 'Valves' });
  expect(button.getAttribute('title')).toBe('Safety handbook — Safety > Valves');
  expect(button.getAttribute('type')).toBe('button');
  expect(screen.queryByRole('link')).toBeNull();
  fireEvent.click(button);
  expect(onCitation).toHaveBeenCalledWith(citation, button);
});

it('renders a numeric citation as a compact chip that opens the preview', () => {
  const onCitation = vi.fn();
  const paged: Citation = { ...citation, pages: [3, 7] };
  const { container } = render(
    <MarkdownRenderer
      content={`Inspect the valve [1](#cite-${key}).`}
      citations={{ [key]: paged }}
      onCitation={onCitation}
    />,
  );
  const button = screen.getByRole('button', { name: 'Nguồn 1: Safety handbook' });
  expect(button.className).toBe('agent-cite-chip');
  expect(button.textContent).toBe('1');
  expect(button.getAttribute('type')).toBe('button');
  expect(button.getAttribute('title')).toBe('Safety handbook — Safety > Valves — tr. 3, 7');
  expect(container.querySelector('sup.agent-cite')?.contains(button)).toBe(true);
  fireEvent.click(button);
  expect(onCitation).toHaveBeenCalledWith(paged, button);
});

it('keeps the old inline button for a text-labelled citation', () => {
  render(
    <MarkdownRenderer
      content={`Inspect the valve ([Valves](#cite-${key})).`}
      citations={{ [key]: citation }}
    />,
  );
  const button = screen.getByRole('button', { name: 'Valves' });
  expect(button.className).toBe('agent-citation-inline');
  expect(screen.queryByRole('button', { name: /^Nguồn/ })).toBeNull();
});

it('renders an unmatched inline citation as plain text, never a link', () => {
  const onCitation = vi.fn();
  const { container } = render(
    <MarkdownRenderer
      content={`See [missing](#cite-${other}) and [real](#cite-${key}).`}
      citations={{ [key]: citation }}
      onCitation={onCitation}
    />,
  );
  expect(container.querySelector('a')).toBeNull();
  expect(screen.queryByRole('link')).toBeNull();
  const missing = screen.getByText('missing');
  expect(missing.tagName).toBe('SPAN');
  expect(screen.getByRole('button', { name: 'real' })).toBeTruthy();
  expect(onCitation).not.toHaveBeenCalled();
});

it('treats an inline link as matched only when the server returned that citation', () => {
  const answer = `A ([Valves](#cite-${key})) and B ([Gone](#cite-${other})).`;
  expect(hasInlineCitation(answer, { [key]: citation })).toBe(true);
  expect(hasInlineCitation(answer, {})).toBe(false);
  expect(hasInlineCitation('no links here', { [key]: citation })).toBe(false);
});

it('ignores a citation id in prose or code when no link renders', () => {
  const citations = { [key]: citation };
  const code = `Wear gloves. \`#cite-${key}\``;
  const fenced = `Wear gloves.\n\n\`\`\`\n#cite-${key}\n\`\`\``;
  const prose = `Wear gloves. #cite-${key}`;
  const { container } = render(
    <MarkdownRenderer content={code} citations={citations} />,
  );
  expect(container.querySelector('button')).toBeNull();
  expect(container.querySelector('a')).toBeNull();
  expect(hasInlineCitation(code, citations)).toBe(false);
  expect(hasInlineCitation(fenced, citations)).toBe(false);
  expect(hasInlineCitation(prose, citations)).toBe(false);
});

it('keeps the inline citation chip node stable across a parent re-render', () => {
  const onCitation = vi.fn();
  const content = `Inspect ([Valves](#cite-${key})).`;
  const view = render(
    <MarkdownRenderer content={content} citations={{ [key]: citation }} onCitation={onCitation} />,
  );
  const first = screen.getByRole('button', { name: 'Valves' });
  view.rerender(
    <MarkdownRenderer content={content} citations={{ [key]: citation }} onCitation={onCitation} />,
  );
  const second = screen.getByRole('button', { name: 'Valves' });
  expect(second).toBe(first);
  expect(first.isConnected).toBe(true);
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
