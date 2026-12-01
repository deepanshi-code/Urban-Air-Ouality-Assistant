import { useCallback, useEffect, useState } from 'react';
import { THEME_STORAGE_KEY } from '../constants';
import { readStorage, writeStorage } from '../utils/storage';

/** Saved choice first, then the operating-system preference. */
function initialDarkMode(): boolean {
  const saved = readStorage(THEME_STORAGE_KEY);
  if (saved === 'dark' || saved === 'light') return saved === 'dark';
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches;
}

export interface ThemeState {
  darkMode: boolean;
  toggleTheme: () => void;
}

/**
 * Light / dark theme. Applies exactly one of `dark` / `light` to <html> (the CSS falls back
 * to the OS preference until a class is present) and persists the choice.
 */
export function useTheme(): ThemeState {
  const [darkMode, setDarkMode] = useState(initialDarkMode);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle('dark', darkMode);
    root.classList.toggle('light', !darkMode);
    writeStorage(THEME_STORAGE_KEY, darkMode ? 'dark' : 'light');
  }, [darkMode]);

  const toggleTheme = useCallback(() => setDarkMode((d) => !d), []);
  return { darkMode, toggleTheme };
}
