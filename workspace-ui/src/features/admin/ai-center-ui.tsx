// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { useEffect, useId, useRef } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { statusFor } from './ai-center-types';

const paths = {
  dashboard: <><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></>,
  cpu: <><rect x="5" y="5" width="14" height="14" rx="2" /><rect x="9" y="9" width="6" height="6" /><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3" /></>,
  activity: <path d="M2 12h5l3-8 4 16 3-8h5" />,
  shield: <><path d="M12 22s8-3 8-10V5l-8-3-8 3v7c0 7 8 10 8 10Z" /><path d="m9 12 2 2 4-4" /></>,
  book: <path d="M12 7v14M3 4c4-1 6 0 9 3 3-3 5-4 9-3v14c-4-1-6 0-9 3-3-3-5-4-9-3Z" />,
  refresh: <path d="M20 7v5h-5M4 17v-5h5M20 12a8 8 0 0 0-14-5M4 12a8 8 0 0 0 14 5" />,
  check: <><circle cx="12" cy="12" r="9" /><path d="m8 12 3 3 5-6" /></>,
  clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
  layers: <path d="m12 3 10 6-10 6L2 9Zm-10 10 10 6 10-6M2 17l10 6 10-6" />,
  eye: <><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z" /><circle cx="12" cy="12" r="3" /></>,
  filter: <path d="M3 5h18l-7 8v6l-4 2v-8Z" />,
  plus: <path d="M12 5v14M5 12h14" />,
  key: <><circle cx="8" cy="15" r="5" /><path d="m12 11 8-8m-3 3 3 3m-6 0 3 3" /></>,
  search: <><circle cx="10" cy="10" r="6" /><path d="m15 15 5 5" /></>,
  pause: <path d="M9 5v14M15 5v14" />,
  play: <path d="m8 5 12 7-12 7Z" />,
  x: <path d="m6 6 12 12M18 6 6 18" />,
  info: <><circle cx="12" cy="12" r="9" /><path d="M12 11v5m0-8v.1" /></>,
  alert: <><path d="M12 3 2 21h20Z" /><path d="M12 9v5m0 3v.1" /></>,
  flask: <path d="M9 3h6m-5 0v7l-6 9c-1 2 1 2 2 2h12c1 0 3 0 2-2l-6-9V3M7 15h10" />,
  arrow: <path d="M5 12h14m-6-6 6 6-6 6" />,
  database: <><ellipse cx="12" cy="5" rx="8" ry="3" /><path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6" /></>,
} as const;

export type IconName = keyof typeof paths;

export function Icon({ name }: { name: IconName }) {
  return <svg className="ai-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">{paths[name]}</svg>;
}

export function Pill({ tone, children, title }: { tone: string; children: ReactNode; title?: string }) {
  return <span className={'ai-status ' + tone} title={title}>{children}</span>;
}

export function StatusBadge({ state }: { state: string }) {
  const meta = statusFor(state);
  return <Pill tone={meta.tone} title={state}>{meta.label}</Pill>;
}

export function SectionHead({ title, description, actions }: {
  title: string; description?: string; actions?: ReactNode;
}) {
  return <div className="ai-section-head">
    <div>
      <h2>{title}</h2>
      {description && <p>{description}</p>}
    </div>
    {actions && <div className="ai-actions">{actions}</div>}
  </div>;
}

export function EmptyState({ icon, title, children }: {
  icon: IconName; title: string; children?: ReactNode;
}) {
  return <div className="ai-empty">
    <span className="ai-symbol"><Icon name={icon} /></span>
    <h3>{title}</h3>
    {children && <p>{children}</p>}
  </div>;
}

export function Modal({
  open, title, subtitle, onClose, onSubmit, busy, wide, children, footer,
}: {
  open: boolean;
  title: string;
  subtitle?: string;
  onClose: () => void;
  onSubmit?: (event: FormEvent<HTMLFormElement>) => void;
  busy?: boolean;
  wide?: boolean;
  children: ReactNode;
  footer: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleID = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog || !open) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    if (!dialog.open) dialog.showModal();
    const target = dialog.querySelector<HTMLElement>('[data-autofocus]')
      ?? dialog.querySelector<HTMLElement>('.ai-dialog-body :is(input, select, textarea):not([disabled])')
      ?? dialog.querySelector<HTMLElement>('.ai-dialog-footer button:not([disabled])')
      ?? dialog.querySelector<HTMLElement>('button');
    target?.focus();
    return () => {
      if (dialog.open) dialog.close();
      previous?.focus();
    };
  }, [open]);

  return <dialog
    ref={ref}
    className={'ai-dialog' + (wide ? ' ai-dialog-wide' : '')}
    aria-labelledby={titleID}
    onCancel={event => {
      event.preventDefault();
      if (!busy) onClose();
    }}
    onKeyDown={event => {
      if (event.key !== 'Tab') return;
      const dialog = event.currentTarget;
      const focusable = [...dialog.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href]',
      )].filter(element => element.getClientRects().length > 0);
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }}
  >
    <form className="ai-dialog-form" onSubmit={event => {
      event.preventDefault();
      onSubmit?.(event);
    }}>
      <div className="ai-dialog-head">
        <div>
          <h2 id={titleID}>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        <button type="button" className="ai-icon-btn" aria-label="Đóng" onClick={onClose} disabled={busy}>
          <Icon name="x" />
        </button>
      </div>
      <div className="ai-dialog-body">{children}</div>
      <div className="ai-dialog-footer">{footer}</div>
    </form>
  </dialog>;
}
