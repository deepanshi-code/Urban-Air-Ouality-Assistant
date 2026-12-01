/**
 * localStorage wrappers that never throw: storage can be blocked (privacy modes,
 * sandboxed iframes, quota), and every preference here is non-essential.
 */
export function readStorage(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writeStorage(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Non-essential preference; the in-memory value still applies for this tab.
  }
}
