// @vitest-environment jsdom
// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  THEME_STORAGE_KEY,
  applyThemeMode,
  normalizeThemeMode,
  readStoredThemeMode,
} from './theme';

describe('theme', () => {
  beforeEach(() => {
    window.localStorage.clear();
    delete document.documentElement.dataset.theme;
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('normalizes valid modes and defaults invalid values to system', () => {
    expect(normalizeThemeMode('light')).toBe('light');
    expect(normalizeThemeMode('dark')).toBe('dark');
    expect(normalizeThemeMode('system')).toBe('system');
    expect(normalizeThemeMode('sepia')).toBe('system');
    expect(normalizeThemeMode(null)).toBe('system');
    expect(normalizeThemeMode(undefined)).toBe('system');
  });

  it('reads stored theme mode safely from localStorage', () => {
    expect(readStoredThemeMode()).toBe('system');

    window.localStorage.setItem(THEME_STORAGE_KEY, 'dark');
    expect(readStoredThemeMode()).toBe('dark');

    window.localStorage.setItem(THEME_STORAGE_KEY, 'invalid');
    expect(readStoredThemeMode()).toBe('system');

    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('storage blocked');
    });
    expect(readStoredThemeMode()).toBe('system');
  });

  it('applies dataset.theme on documentElement and persists to localStorage', () => {
    applyThemeMode('dark');
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark');

    applyThemeMode('light');
    expect(document.documentElement.dataset.theme).toBe('light');
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('light');

    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('quota exceeded');
    });
    expect(() => applyThemeMode('system')).not.toThrow();
    expect(document.documentElement.dataset.theme).toBe('system');
  });
});
