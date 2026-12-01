import { describe, expect, it, vi } from 'vitest';
import { act, renderHook } from '@testing-library/react';
import { useTheme } from './useTheme';
import { isAnswerLanguage, useLanguage } from './useLanguage';
import { LANGUAGE_STORAGE_KEY, THEME_STORAGE_KEY } from '../constants';
import { readStorage, writeStorage } from '../utils/storage';

function mockMatchMedia(matches: boolean) {
  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => ({ matches, media: query, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
  );
}

function blockStorage() {
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
    throw new DOMException('blocked', 'SecurityError');
  });
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
    throw new DOMException('blocked', 'SecurityError');
  });
}

describe('useTheme', () => {
  const root = document.documentElement;

  it('follows the OS preference when nothing is saved', () => {
    mockMatchMedia(true);
    const { result } = renderHook(() => useTheme());
    expect(result.current.darkMode).toBe(true);
    expect(root).toHaveClass('dark');
    expect(root).not.toHaveClass('light');
  });

  it('defaults to light when matchMedia is unavailable', () => {
    vi.stubGlobal('matchMedia', undefined);
    const { result } = renderHook(() => useTheme());
    expect(result.current.darkMode).toBe(false);
    expect(root).toHaveClass('light');
  });

  it('prefers the saved choice over the OS preference', () => {
    mockMatchMedia(true);
    window.localStorage.setItem(THEME_STORAGE_KEY, 'light');
    const { result } = renderHook(() => useTheme());
    expect(result.current.darkMode).toBe(false);
  });

  it('toggles exactly one theme class and persists the choice', () => {
    mockMatchMedia(false);
    const { result } = renderHook(() => useTheme());

    act(() => result.current.toggleTheme());
    expect(root).toHaveClass('dark');
    expect(root).not.toHaveClass('light');
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark');

    act(() => result.current.toggleTheme());
    expect(root).toHaveClass('light');
    expect(root).not.toHaveClass('dark');
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('light');
  });

  it('still works when storage throws', () => {
    mockMatchMedia(false);
    blockStorage();
    const { result } = renderHook(() => useTheme());
    expect(() => act(() => result.current.toggleTheme())).not.toThrow();
    expect(result.current.darkMode).toBe(true);
  });
});

describe('useLanguage', () => {
  it('defaults to English and ignores invalid stored values', () => {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, 'fr');
    const { result } = renderHook(() => useLanguage());
    expect(result.current[0]).toBe('en');
  });

  it('restores and persists the selection', () => {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, 'hi');
    const { result } = renderHook(() => useLanguage());
    expect(result.current[0]).toBe('hi');

    act(() => result.current[1]('en'));
    expect(result.current[0]).toBe('en');
    expect(window.localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('en');
  });

  it('keeps working in memory when storage is blocked', () => {
    blockStorage();
    const { result } = renderHook(() => useLanguage());
    act(() => result.current[1]('hi'));
    expect(result.current[0]).toBe('hi');
  });

  it('narrows unknown values', () => {
    expect(isAnswerLanguage('hi')).toBe(true);
    expect(isAnswerLanguage(null)).toBe(false);
  });
});

describe('storage helpers', () => {
  it('round-trip values and swallow storage errors', () => {
    writeStorage('k', 'v');
    expect(readStorage('k')).toBe('v');
    blockStorage();
    expect(readStorage('k')).toBeNull();
    expect(() => writeStorage('k', 'x')).not.toThrow();
  });
});
