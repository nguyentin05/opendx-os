// @vitest-environment jsdom
// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { cleanup, render } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { AppIcon } from './app-icon';

describe('AppIcon', () => {
  afterEach(() => {
    cleanup();
  });

  it('renders Tier 1 whitelisted inline SVG icons without raw markup injection', () => {
    const { container, rerender } = render(
      <AppIcon id="custom-1" label="Custom App" icon="shopping-cart" size="sm" />,
    );
    const span = container.querySelector('.app-icon');
    expect(span).not.toBeNull();
    expect(span?.classList.contains('app-icon--sm')).toBe(true);
    expect(span?.classList.contains('app-icon--svg')).toBe(true);
    expect(span?.querySelector('svg')).not.toBeNull();
    expect(span?.getAttribute('aria-hidden')).toBe('true');

    for (const icon of ['calendar-clock', 'users', 'wrench', 'building', 'folder']) {
      rerender(<AppIcon id="custom-1" label="Custom App" icon={icon} size="md" />);
      expect(container.querySelector('.app-icon--md svg')).not.toBeNull();
    }
  });

  it('rejects unknown or untrusted icon strings and falls back safely', () => {
    const { container } = render(
      <AppIcon id="app-unknown" label="Asset Tracker" icon="<svg onload=alert(1)>" />,
    );
    const span = container.querySelector('.app-icon');
    expect(span).not.toBeNull();
    expect(span?.querySelector('svg')).toBeNull();
    expect(span?.getAttribute('data-monogram')).toBe('AT');
  });

  it('renders Tier 2 keyword heuristic icons when icon is omitted', () => {
    const { container, rerender } = render(
      <AppIcon id="procurement" label="Mua sắm nội bộ" />,
    );
    expect(container.querySelector('.app-icon--svg svg')).not.toBeNull();

    rerender(<AppIcon id="my-timesheet" label="Chấm công" />);
    expect(container.querySelector('.app-icon--svg svg')).not.toBeNull();

    rerender(<AppIcon id="hr-core" label="Quản lý nhân sự" />);
    expect(container.querySelector('.app-icon--svg svg')).not.toBeNull();

    rerender(<AppIcon id="maintenance-ops" label="Bảo trì thiết bị" />);
    expect(container.querySelector('.app-icon--svg svg')).not.toBeNull();
  });

  it('renders Tier 3 deterministic monogram badge with up to 2 initials and hashed color bucket', () => {
    const { container, rerender } = render(
      <AppIcon id="cap-asset" label="Quản lý tài sản" size="md" />,
    );
    const first = container.querySelector('.app-icon');
    expect(first).not.toBeNull();
    expect(first?.getAttribute('data-monogram')).toBe('QL');
    expect(first?.classList.contains('app-icon--md')).toBe(true);
    const bucketClass = Array.from(first?.classList ?? []).find((c) => /^app-icon--b[0-5]$/.test(c));
    expect(bucketClass).toBeDefined();

    // Same id produces the same deterministic bucket
    rerender(<AppIcon id="cap-asset" label="Quản lý tài sản" size="sm" />);
    expect(container.querySelector(`.${bucketClass}`)).not.toBeNull();

    // Single-word label uses first 2 characters uppercased
    rerender(<AppIcon id="kho" label="Kho" />);
    expect(container.querySelector('.app-icon')?.getAttribute('data-monogram')).toBe('KH');
  });
});
