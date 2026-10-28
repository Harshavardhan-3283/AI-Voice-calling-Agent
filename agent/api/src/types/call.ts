/**
 * Canonical Call Status vocabulary used across DB, Gate, Telephony Providers, and Webhooks.
 */
export const CALL_STATUSES = [
  "queued",
  "ringing",
  "answered",
  "completed",
  "no-answer",
  "busy",
  "failed",
] as const;

export type CallStatus = (typeof CALL_STATUSES)[number];

/**
 * Calls in these states count toward MAX_CONCURRENT_CALLS in the dial gate.
 */
export const ACTIVE_CALL_STATUSES: readonly CallStatus[] = [
  "queued",
  "ringing",
  "answered",
] as const;

export function isActiveCallStatus(status: string): boolean {
  return (ACTIVE_CALL_STATUSES as readonly string[]).includes(status);
}
