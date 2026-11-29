import { CLIENT_ID_STORAGE_KEY } from '../constants';

const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

let cachedId: string | null = null;

function generateUuidV4(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  // Fallback for insecure contexts (e.g. plain-http LAN hosts) where randomUUID is unavailable.
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

function readStoredId(): string | null {
  try {
    const value = window.localStorage.getItem(CLIENT_ID_STORAGE_KEY);
    return value && UUID_V4.test(value) ? value : null;
  } catch {
    return null;
  }
}

function storeId(id: string): void {
  try {
    window.localStorage.setItem(CLIENT_ID_STORAGE_KEY, id);
  } catch {
    // Storage blocked (private mode, quota, sandbox) — the in-memory id still works for this tab.
  }
}

/**
 * Anonymous per-browser identifier sent as `X-Client-Id` so the server can scope
 * profile / tracker data without accounts. Never contains personal data.
 */
export function getClientId(): string {
  if (cachedId) return cachedId;
  const id = readStoredId() ?? generateUuidV4();
  storeId(id);
  cachedId = id;
  return id;
}

/** Test helper: forget the cached id so the next call re-reads storage. */
export function resetClientIdCache(): void {
  cachedId = null;
}
