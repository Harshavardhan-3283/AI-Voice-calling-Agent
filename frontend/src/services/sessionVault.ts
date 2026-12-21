/**
 * JWT access tokens are kept strictly in in-memory JS Map so they never touch
 * localStorage or sessionStorage (XSS-hardened; tab reloads silently re-mint via HttpOnly refresh cookie).
 * Non-secret UI profile metadata lives in sessionStorage (tab-lifetime) and purges legacy localStorage keys.
 */

const MEMORY_ONLY_KEYS = new Set(['client_access_token', 'admin_access_token']);
const memoryStore = new Map<string, string>();

// Scrub any leftover tokens written by older builds immediately on module load.
if (typeof window !== 'undefined') {
  for (const k of MEMORY_ONLY_KEYS) {
    try {
      sessionStorage.removeItem(k);
    } catch {
      /* ignore */
    }
    try {
      localStorage.removeItem(k);
    } catch {
      /* ignore */
    }
  }
}

export function getCookieValue(name: string): string | null {
  if (typeof document === 'undefined' || !document.cookie) return null;
  const prefix = `${name}=`;
  const parts = document.cookie.split(';');
  for (const raw of parts) {
    const trimmed = raw.trim();
    if (trimmed.startsWith(prefix)) {
      try {
        return decodeURIComponent(trimmed.slice(prefix.length));
      } catch {
        return trimmed.slice(prefix.length);
      }
    }
  }
  return null;
}

export function authGet(key: string): string | null {
  if (MEMORY_ONLY_KEYS.has(key)) {
    try {
      sessionStorage.removeItem(key);
      localStorage.removeItem(key);
    } catch {
      /* ignore */
    }
    return memoryStore.get(key) ?? null;
  }
  try {
    const live = sessionStorage.getItem(key);
    if (live != null) return live;
  } catch {
    /* ignore */
  }
  try {
    if (localStorage.getItem(key) != null) {
      localStorage.removeItem(key);
    }
  } catch {
    /* ignore */
  }
  return null;
}

export function authSet(key: string, value: string): void {
  if (MEMORY_ONLY_KEYS.has(key)) {
    memoryStore.set(key, value);
    try {
      sessionStorage.removeItem(key);
      localStorage.removeItem(key);
    } catch {
      /* ignore */
    }
    return;
  }
  try {
    sessionStorage.setItem(key, value);
  } catch {
    /* ignore */
  }
  try {
    localStorage.removeItem(key);
  } catch {
    /* ignore */
  }
}

export function authRemove(key: string): void {
  memoryStore.delete(key);
  try {
    sessionStorage.removeItem(key);
  } catch {
    /* ignore */
  }
  try {
    localStorage.removeItem(key);
  } catch {
    /* ignore */
  }
}

/** Wipe known auth keys from memory and browser storage. */
export function wipeAuthKeys(keys: string[]): void {
  for (const key of keys) authRemove(key);
}
