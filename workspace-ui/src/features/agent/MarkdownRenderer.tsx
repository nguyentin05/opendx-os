// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { useRef, useState, type ReactNode } from 'react';
import Markdown from 'react-markdown';
import rehypeHighlight from 'rehype-highlight';
import remarkGfm from 'remark-gfm';
import { AgentIconButton } from './AgentIcons';

export function CopyButton({ label, text }: { label: string; text: () => string }) {
  const [status, setStatus] = useState('');
  return (
    <span className="agent-copy">
      <AgentIconButton icon="copy" label={label} onClick={async () => {
        setStatus('');
        try {
          await navigator.clipboard.writeText(text());
          setStatus('Đã sao chép.');
        } catch {
          setStatus('Không sao chép được.');
        }
      }} />
      <span role="status">{status}</span>
    </span>
  );
}

function CodeBlock({ children, language }: { children?: ReactNode; language?: string }) {
  const code = useRef<HTMLPreElement>(null);
  return (
    <div className="agent-code">
      <div className="agent-code-header">
        <span>{language || 'Mã nguồn'}</span>
        <CopyButton label="Sao chép mã" text={() => (code.current?.textContent ?? '').replace(/\n$/, '')} />
      </div>
      <pre ref={code} tabIndex={0} role="region" aria-label="Mã nguồn">{children}</pre>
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
          pre: ({ node, children }) => {
            const code = node?.children[0];
            const classes = code?.type === 'element' ? code.properties.className : undefined;
            const language = Array.isArray(classes)
              ? classes.find((name): name is string => typeof name === 'string' && name.startsWith('language-'))?.slice(9)
              : undefined;
            return <CodeBlock language={language}>{children}</CodeBlock>;
          },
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
