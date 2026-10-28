/**
 * Firebase is disabled. CRM data comes from the FastAPI + PostgreSQL backend.
 * Kept as no-op helpers so auth logout call sites do not need Firebase SDK.
 */

export function isFirebaseEnabled(): boolean {
  return false;
}

export function getFirebaseClient(): null {
  return null;
}

export async function signOutFirebase(): Promise<void> {
  /* no-op */
}
