import { redis } from "../db/redis";

/**
 * Provider credit block (R6.7): when the provider (Vobiz) rejects a call for low credit or payment,
 * the dialer stops starting new calls until the owner clears the block
 * (POST /internal/telephony/credit-block/clear or scripts/live_readiness.py --clear-credit-block).
 */
export const CREDIT_BLOCK_KEY = "telephony:provider_credit_block";
export const CREDIT_ERROR_LOG_KEY = "telephony:provider_credit_error_logged";
export const CREDIT_ERROR_LOG_INTERVAL_SECONDS = 30 * 60;
export const CREDIT_BLOCK_RECHECK_MS = 30 * 60 * 1000;

async function ensureConnected(): Promise<void> {
  if (redis.status === "wait" || redis.status === "end") {
    await redis.connect().catch(() => {});
  }
}

export async function markProviderCreditBlocked(details: {
  provider: string;
  httpStatus?: number;
  callId?: string;
}): Promise<void> {
  await ensureConnected();
  await redis.set(
    CREDIT_BLOCK_KEY,
    JSON.stringify({ ...details, blocked_at: new Date().toISOString() })
  );
}

export async function isProviderCreditBlocked(): Promise<boolean> {
  await ensureConnected();
  return (await redis.exists(CREDIT_BLOCK_KEY)) === 1;
}

export async function clearProviderCreditBlock(): Promise<void> {
  await ensureConnected();
  await redis.del(CREDIT_BLOCK_KEY, CREDIT_ERROR_LOG_KEY);
}

/**
 * Logs the credit ERROR at most once per 30 minutes across all worker processes.
 * Returns true when the line was written.
 */
export async function logCreditErrorRateLimited(
  message: string,
  logger: (msg: string) => void = (m) => console.error(m)
): Promise<boolean> {
  await ensureConnected();
  const acquired = await redis.set(
    CREDIT_ERROR_LOG_KEY,
    new Date().toISOString(),
    "EX",
    CREDIT_ERROR_LOG_INTERVAL_SECONDS,
    "NX"
  );
  if (acquired === "OK") {
    logger(message);
    return true;
  }
  return false;
}
