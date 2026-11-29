// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react';
import type { AgentLayout, Pending } from './AgentChat';

const AgentChat = lazy(async () => {
  try {
    return { default: (await import('./AgentChat')).AgentChat };
  } catch {
    return { default: () => <p role="alert">Trợ lý tạm thời không khả dụng.</p> };
  }
});

export const agentDrawerID = 'workspace-agent-drawer';
const overlayQuery = '(width < 64rem)';
const minWidth = 24;
const expandedWidth = 36;

function maxWidth() {
  const rem = Number.parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
  return Math.max(minWidth, Math.floor(window.innerWidth / rem - 35));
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
  const [widths, setWidths] = useState({ drawer: minWidth, expanded: expandedWidth });
  const beforeFullscreen = useRef<'drawer' | 'expanded'>('drawer');
  const drawer = useRef<HTMLDialogElement>(null);
  const wasOpen = useRef(false);
  const closeButton = useRef<HTMLButtonElement>(null);
  const presentedAsModal = useRef(false);
  const desktopLayout = layout === 'fullscreen' ? beforeFullscreen.current : layout;
  const width = Math.min(widths[desktopLayout], widthLimit);
  const modal = mobile || layout === 'fullscreen';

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
    if (visible && !wasOpen.current) closeButton.current?.focus();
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
      <div className="agent-window-controls" role="group" aria-label="Hiển thị trợ lý">
        {!mobile && layout !== 'fullscreen' && (
          <>
            <label className="agent-width">
              <span>Độ rộng trợ lý</span>
              <input type="range" min={minWidth} max={widthLimit} value={width}
                aria-valuetext={`${width} rem`}
                onChange={event => {
                  const next = event.currentTarget.valueAsNumber;
                  setWidths(current => ({ ...current, [desktopLayout]: next }));
                }} />
            </label>
            <button type="button" onClick={() => setLayout(layout === 'expanded' ? 'drawer' : 'expanded')}>
              {layout === 'expanded' ? 'Thu gọn trợ lý' : 'Mở rộng trợ lý'}
            </button>
          </>
        )}
        {!mobile && <button type="button" onClick={toggleFullscreen}>
          {layout === 'fullscreen' ? 'Thoát toàn màn hình' : 'Toàn màn hình'}
        </button>}
        <button type="button" ref={closeButton} onClick={close}>Đóng trợ lý</button>
      </div>
      {opened && (
        <Suspense fallback={<p role="status">Đang mở trợ lý…</p>}>
          <AgentChat token={token} pendingTurns={pendingTurns} visible={visible}
            layout={mobile ? 'drawer' : layout} />
        </Suspense>
      )}
    </dialog>
  );
}
