/**
 * Platform rule: never show raw database / UUID ids or human-facing ID codes
 * (CLI-…, MAN-…, call codes, client_id labels) in the UI.
 */

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const HEX_ID_RE = /^[0-9a-f]{16,}$/i;
const ORG_LIKE_RE = /^(org_|user_|lead_|call_|proj_|enq_|job_)[0-9a-f-]{8,}$/i;
/** CLI-*, MAN-*, and similar coded call / client identifiers. */
const CODED_ID_RE = /^(CLI|MAN|CALL|ORG|CLIENT)[-_][A-Z0-9-]+$/i;
/** client_id-looking values (e.g. client_abc123, client-12). */
const CLIENT_ID_LIKE_RE = /^client[_-][a-z0-9-]+$/i;

/** True when a string looks like an internal DB / UUID / coded id. */
export function isLikelyDbId(value: unknown): boolean {
  if (value == null) return false;
  const s = String(value).trim();
  if (!s) return false;
  if (UUID_RE.test(s)) return true;
  if (HEX_ID_RE.test(s)) return true;
  if (ORG_LIKE_RE.test(s)) return true;
  if (CODED_ID_RE.test(s)) return true;
  if (CLIENT_ID_LIKE_RE.test(s)) return true;
  return false;
}

/**
 * Prefer a human label; never fall back to a raw DB id.
 * Returns `fallback` (default "—") when the preferred value is missing or is an id.
 */
export function safeDisplay(
  preferred: unknown,
  fallback: string = '—'
): string {
  if (preferred == null) return fallback;
  const s = String(preferred).trim();
  if (!s || isLikelyDbId(s)) return fallback;
  return s;
}
