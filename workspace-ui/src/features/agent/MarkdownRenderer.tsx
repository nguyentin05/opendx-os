// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { useRef, useState, type ReactNode } from 'react';
import Markdown from 'react-markdown';
import rehypeHighlight from 'rehype-highlight';
import remarkGfm from 'remark-gfm';

export function CopyButton({ label, text }: { label: string; text: () => string }) {
  const [status, setStatus] = useState('');
  return (
    <span className="agent-copy">
      <button type="button" onClick={async () => {
        setStatus('');
        try {
          await navigator.clipboard.writeText(text());
          setStatus('Đã sao chép.');
        } catch {
          setStatus('Không sao chép được.');
        }
      }}>{label}</button>
      <span role="status">{status}</span>
    </span>
  );
}

function CodeBlock({ children }: { children?: ReactNode }) {
  const code = useRef<HTMLPreElement>(null);
  return (
    <div className="agent-code">
      <CopyButton label="Sao chép mã" text={() => (code.current?.textContent ?? '').replace(/\n$/, '')} />
      <pre ref={code}>{children}</pre>
    </div>
  );
}

function safeUrl(url: string, key: string) {
  if (key !== 'href') return;
  try {
    const link = new URL(url);
    if (link.protocol === 'mailto:') return link.href;
    if ((link.protocol === 'https:' || link.protocol === 'http:')
      && link.origin !== window.location.origin && !link.username && !link.password) {
      return link.href;
    }
  } catch {
    // Relative links remain plain text.
  }
}

export function MarkdownRenderer({ content }: { content: string }) {
  return (
    <div className="agent-markdown">
      <Markdown
        skipHtml
        disallowedElements={['img']}
        urlTransform={safeUrl}
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeHighlight]}
        components={{
          a: ({ href, children }) => href
            ? <a href={href} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">{children}</a>
            : <span>{children}</span>,
          pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
          table: ({ children }) => (
            <div className="agent-table" tabIndex={0} role="region" aria-label="Bảng trong câu trả lời">
              <table>{children}</table>
            </div>
          ),
        }}
      >{content}</Markdown>
    </div>
  );
}
