// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import type { ReactNode } from 'react';

export interface AppIconProps {
  id: string;
  label: string;
  icon?: string;
  size?: 'sm' | 'md';
}

function renderWhitelistedSvg(name: string, px: number): ReactNode | null {
  const common = {
    width: px,
    height: px,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 2,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
  };

  switch (name) {
    case 'shopping-cart':
      return (
        <svg {...common}>
          <circle cx="9" cy="21" r="1" />
          <circle cx="20" cy="21" r="1" />
          <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6" />
        </svg>
      );
    case 'calendar-clock':
      return (
        <svg {...common}>
          <rect x="3" y="4" width="18" height="18" rx="2" />
          <line x1="16" y1="2" x2="16" y2="6" />
          <line x1="8" y1="2" x2="8" y2="6" />
          <line x1="3" y1="10" x2="21" y2="10" />
        </svg>
      );
    case 'users':
      return (
        <svg {...common}>
          <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" />
          <circle cx="9" cy="7" r="4" />
          <path d="M23 21v-2a4 4 0 0 0-3-3.87" />
          <path d="M16 3.13a4 4 0 0 1 0 7.75" />
        </svg>
      );
    case 'wrench':
      return (
        <svg {...common}>
          <path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" />
        </svg>
      );
    case 'building':
      return (
        <svg {...common}>
          <rect x="4" y="2" width="16" height="20" rx="2" />
          <path d="M9 22v-4h6v4" />
          <path d="M8 6h.01M16 6h.01M12 6h.01M12 10h.01M12 14h.01M16 10h.01M16 14h.01M8 10h.01M8 14h.01" />
        </svg>
      );
    case 'folder':
      return (
        <svg {...common}>
          <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z" />
        </svg>
      );
    default:
      return null;
  }
}

function inferKeywordIcon(id: string, label: string): string | null {
  const haystack = `${id} ${label}`.toLowerCase();
  if (haystack.includes('mua sắm') || haystack.includes('procurement')) {
    return 'shopping-cart';
  }
  if (haystack.includes('công') || haystack.includes('timesheet')) {
    return 'calendar-clock';
  }
  if (haystack.includes('nhân sự') || /\bhr\b/.test(haystack) || haystack.startsWith('hr-')) {
    return 'users';
  }
  if (haystack.includes('bảo trì') || haystack.includes('maintenance')) {
    return 'wrench';
  }
  return null;
}

function hashBucket(id: string): number {
  let h = 0;
  for (let i = 0; i < id.length; i++) {
    h = (h * 31 + id.charCodeAt(i)) >>> 0;
  }
  return h % 6;
}

function monogramText(label: string): string {
  const parts = label.trim().split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }
  return label.trim().slice(0, 2).toUpperCase();
}

export function AppIcon({ id, label, icon, size = 'sm' }: AppIconProps) {
  const sizeClass = size === 'md' ? 'app-icon--md' : 'app-icon--sm';
  const px = size === 'md' ? 18 : 14;

  // Tier 1: explicit whitelisted icon from manifest
  const explicitSvg = icon ? renderWhitelistedSvg(icon, px) : null;
  if (explicitSvg) {
    return (
      <span className={`app-icon ${sizeClass} app-icon--svg`} aria-hidden="true">
        {explicitSvg}
      </span>
    );
  }

  // Tier 2: keyword heuristic fallback when icon is omitted or unrecognized
  const inferred = !icon ? inferKeywordIcon(id, label) : null;
  const inferredSvg = inferred ? renderWhitelistedSvg(inferred, px) : null;
  if (inferredSvg) {
    return (
      <span className={`app-icon ${sizeClass} app-icon--svg`} aria-hidden="true">
        {inferredSvg}
      </span>
    );
  }

  // Tier 3: deterministic monogram badge
  const bucket = hashBucket(id);
  const text = monogramText(label);
  return (
    <span
      className={`app-icon ${sizeClass} app-icon--b${bucket}`}
      data-monogram={text}
      aria-hidden="true"
    />
  );
}
