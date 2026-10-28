/**
 * Auth credentials live in sessionStorage only (cleared when all CRM tabs close).
 * Any leftover localStorage auth keys are wiped on read so old durable sessions cannot resume.
 */

export function authGet(key: string): string | null {
  try {
    const live = sessionStorage.getItem(key);
    if (live != null) return live;
  } catch {
    /* ignore */
  }
  try {
    // Destroy legacy durable tokens — do not migrate (forces fresh sign-in)
    if (localStorage.getItem(key) != null) {
      localStorage.removeItem(key);
    }
  } catch {
    /* ignore */
  }
  return null;
}

export function authSet(key: string, value: string): void {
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

/** Wipe known auth keys from both stores. */
export function wipeAuthKeys(keys: string[]): void {
  for (const key of keys) authRemove(key);
}
