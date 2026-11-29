// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react';
import type { AgentLayout, AgentWindowControls, Pending } from './AgentChat';
import { AgentIconButton } from './AgentIcons';

const AgentChat = lazy(async () => {
  try {
    return { default: (await import('./AgentChat')).AgentChat };
  } catch {
    return { default: ({ windowControls }: { windowControls?: AgentWindowControls }) =>
      <DrawerFallback onClose={windowControls?.onClose} failed /> };
  }
});

function DrawerFallback({ onClose, failed }: { onClose?: () => void; failed?: boolean }) {
  const header = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (document.activeElement === document.body && header.current?.closest("dialog[open]")) {
      header.current.querySelector('button')?.focus();
    }
  }, []);
  return <div className="agent-chat-header" ref={header}>
    <p className="agent-heading" role={failed ? "alert" : "status"}>
      {failed ? "Trợ lý tạm thời không khả dụng." : "Đang mở trợ lý…"}
    </p>
    <AgentIconButton className="agent-close" icon="close" label="Đóng trợ lý" onClick={onClose} />
  </div>;
}

export const agentDrawerID = 'workspace-agent-drawer';
const overlayQuery = '(width < 64rem)';
const minWidth = 24;
const defaultWidth = 26.25;
const expandedWidth = 37.5;

function rootPixels() {
  return Number.parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
}

function maxWidth() {
  return Math.max(minWidth, window.innerWidth / rootPixels() - 35);
}

function closeDialog(dialog: HTMLDialogElement) {
  if (!dialog.open) return;
  if (typeof dialog.close === 'function') dialog.close();
  else dialog.removeAttribute('open');
}

export interface AgentDrawerProps {
  token: string;
  userID: string;
  open: boolean;
  suspended?: boolean;
  onClose: () => void;
  pendingTurns: Record<string, Pending>;
}

export function AgentDrawer(props: AgentDrawerProps) {
  return <AgentDrawerContents key={JSON.stringify([props.token, props.userID])} {...props} />;
}

function AgentDrawerContents({ token, open, suspended, onClose, pendingTurns }: AgentDrawerProps) {
  const visible = open && !suspended;
  const [opened, setOpened] = useState(visible);
  const [mobile, setMobile] = useState(() => window.matchMedia?.(overlayQuery).matches ?? false);
  const [widthLimit, setWidthLimit] = useState(maxWidth);
  const [layout, setLayout] = useState<AgentLayout>('drawer');
  const [widths, setWidths] = useState({ drawer: defaultWidth, expanded: expandedWidth });
  const beforeFullscreen = useRef<'drawer' | 'expanded'>('drawer');
  const drawer = useRef<HTMLDialogElement>(null);
  const wasOpen = useRef(false);
  const presentedAsModal = useRef(false);
  const desktopLayout = layout === 'fullscreen' ? beforeFullscreen.current : layout;
  const width = Math.min(widths[desktopLayout], widthLimit);
  const modal = mobile || layout === 'fullscreen';
  const resizable = visible && !modal;
  const drag = useRef<{ edge: HTMLDivElement; id: number; x: number; width: number } | null>(null);

  const stopResize = useCallback((id?: number, lostCapture = false) => {
    const active = drag.current;
    if (!active || (id !== undefined && id !== active.id)) return;
    drag.current = null;
    delete active.edge.dataset.dragging;
    if (!lostCapture && active.edge.hasPointerCapture(active.id)) active.edge.releasePointerCapture(active.id);
  }, []);

  useLayoutEffect(() => {
    if (resizable) return () => stopResize();
  }, [desktopLayout, resizable, stopResize]);

  function resize(next: number) {
    const clamped = Math.max(minWidth, Math.min(widthLimit, next));
    setWidths(current => ({ ...current, [desktopLayout]: clamped }));
  }

  if (visible && !opened) setOpened(true);

  useLayoutEffect(() => {
    if (!visible) return;
    const viewport = window.matchMedia?.(overlayQuery);
    function syncViewport() {
      setMobile(viewport?.matches ?? false);
      setWidthLimit(maxWidth());
    }
    syncViewport();
    viewport?.addEventListener('change', syncViewport);
    window.addEventListener('resize', syncViewport);
    return () => {
      viewport?.removeEventListener('change', syncViewport);
      window.removeEventListener('resize', syncViewport);
    };
  }, [visible]);

  useLayoutEffect(() => {
    const dialog = drawer.current;
    if (!dialog) return;
    if (!visible) {
      closeDialog(dialog);
      return;
    }
    if (dialog.open && modal === presentedAsModal.current) return;
    const focused = document.activeElement;
    const focusInside = focused instanceof HTMLElement && dialog.contains(focused);
    closeDialog(dialog);
    if (modal && typeof dialog.showModal === 'function') dialog.showModal();
    else dialog.setAttribute('open', '');
    presentedAsModal.current = modal;
    if (focusInside) focused.focus();
  }, [visible, modal]);

  useLayoutEffect(() => {
    if (visible && !wasOpen.current) drawer.current?.querySelector<HTMLButtonElement>(".agent-close")?.focus();
    wasOpen.current = open;
  }, [open, visible]);

  function close() {
    if (drawer.current) closeDialog(drawer.current);
    if (layout === 'fullscreen') setLayout(beforeFullscreen.current);
    onClose();
  }

  function toggleFullscreen() {
    if (layout === 'fullscreen') {
      setLayout(beforeFullscreen.current);
    } else {
      beforeFullscreen.current = layout;
      setLayout('fullscreen');
    }
  }

  function dismiss() {
    if (!mobile && layout === 'fullscreen') toggleFullscreen();
    else close();
  }

  useEffect(() => {
    if (!visible) return;
    function handleEscape(event: KeyboardEvent) {
      if (event.key === 'Escape' && !event.isComposing && !event.defaultPrevented) {
        event.preventDefault();
        dismiss();
      }
    }
    window.addEventListener('keydown', handleEscape);
    return () => window.removeEventListener('keydown', handleEscape);
  }, [visible, layout, mobile, onClose]);

  return (
    <dialog
      ref={drawer}
      id={agentDrawerID}
      className={`workspace-agent-drawer${layout === 'fullscreen' ? ' agent-fullscreen' : ''}`}
      style={{ '--agent-width': `${width}rem` } as CSSProperties}
      aria-label="Trợ lý"
      aria-modal={visible && modal ? true : undefined}
      onCancel={event => {
        event.preventDefault();
        dismiss();
      }}
    >
      {resizable && (
        <div className="agent-resize" role="separator" aria-label="Độ rộng trợ lý"
          aria-orientation="vertical" aria-valuemin={minWidth} aria-valuemax={widthLimit}
          aria-valuenow={width} aria-valuetext={`${Math.round(width * rootPixels())} px`} tabIndex={0}
          onKeyDown={event => {
            const sizes: Record<string, number> = {
              Home: minWidth, End: widthLimit, ArrowLeft: width + 1, ArrowRight: width - 1,
            };
            const next = sizes[event.key];
            if (typeof next !== 'number') return;
            event.preventDefault();
            resize(next);
          }}
          onPointerDown={event => {
            if (!event.isPrimary || event.button !== 0 || drag.current) return;
            const edge = event.currentTarget;
            edge.setPointerCapture(event.pointerId);
            edge.dataset.dragging = '';
            drag.current = { edge, id: event.pointerId, x: event.clientX, width };
          }}
          onPointerMove={event => {
            const active = drag.current;
            if (active?.id === event.pointerId) resize(active.width + (active.x - event.clientX) / rootPixels());
          }}
          onPointerUp={event => stopResize(event.pointerId)}
          onPointerCancel={event => stopResize(event.pointerId)}
          onLostPointerCapture={event => stopResize(event.pointerId, true)} />
      )}
      {opened && (
        <Suspense fallback={<DrawerFallback onClose={close} />}>
          <AgentChat token={token} pendingTurns={pendingTurns} visible={visible}
            layout={mobile ? 'drawer' : layout}
            windowControls={{
              fullscreen: layout === 'fullscreen',
              expanded: layout === 'expanded',
              canExpand: !mobile,
              canFullscreen: !mobile,
              onToggleExpand: () => setLayout(layout === 'expanded' ? 'drawer' : 'expanded'),
              onToggleFullscreen: toggleFullscreen,
              onClose: close,
            }} />
        </Suspense>
      )}
    </dialog>
  );
}
