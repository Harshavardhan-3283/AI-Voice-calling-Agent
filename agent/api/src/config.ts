import dotenv from "dotenv";
import path from "path";
import fs from "fs";
import { normalizeIndianPhone } from "./utils/phone";

// Look for .env in current directory, then parent directory (monorepo root)
const apiEnv = path.resolve(process.cwd(), ".env");
const rootEnv = path.resolve(process.cwd(), "../.env");

if (fs.existsSync(apiEnv)) {
  dotenv.config({ path: apiEnv });
} else if (fs.existsSync(rootEnv)) {
  dotenv.config({ path: rootEnv });
} else {
  dotenv.config();
}

const nodeEnv = process.env.NODE_ENV || "development";
const isProduction = nodeEnv === "production";
const isTest = nodeEnv === "test";

const devDatabaseUrl =
  process.env.DATABASE_URL || "postgresql://postgres:postgres@localhost:5434/voice_agent";
const testDatabaseUrl =
  process.env.TEST_DATABASE_URL || "postgresql://postgres:postgres@localhost:5434/voice_agent_test";

// Parse comma-separated allowlist (normalize to E.164 so formatting mismatches don't block)
const rawAllowlist = process.env.DIAL_ALLOWLIST || "";
const dialAllowlist = rawAllowlist
  .split(",")
  .map((s) => {
    const trimmed = s.trim();
    if (!trimmed) return "";
    return normalizeIndianPhone(trimmed) || trimmed;
  })
  .filter(Boolean);

// Validate TELEPHONY_BILLING_PULSE_SECONDS (Allowed values: 1 and 60, default 60)
const rawPulse = process.env.TELEPHONY_BILLING_PULSE_SECONDS || "60";
const telephonyBillingPulseSeconds = parseInt(rawPulse, 10);
if (telephonyBillingPulseSeconds !== 1 && telephonyBillingPulseSeconds !== 60) {
  throw new Error(
    `Invalid TELEPHONY_BILLING_PULSE_SECONDS: '${rawPulse}'. Allowed values are 1 and 60.`
  );
}

// Telephony Rate Per Minute (R6: remove default 0.60, if unset return null)
const rawRate = process.env.TELEPHONY_RATE_PER_MINUTE;
const telephonyRatePerMinute =
  rawRate !== undefined && rawRate.trim() !== "" ? parseFloat(rawRate) : null;

// RECORDINGS_DIR: relative paths resolve against the repository root, so the API (cwd api/) and the
// stream server (cwd repo root) agree on one folder.
const repoRoot = path.resolve(__dirname, "../..");
const recordingsDir = path.resolve(repoRoot, (process.env.RECORDINGS_DIR || "recordings").trim() || "recordings");
const rawRetention = parseInt(process.env.RECORDING_RETENTION_DAYS || "30", 10);

export function maskPhoneNumber(phone: string): string {
  if (phone.length <= 4) return phone;
  const last4 = phone.slice(-4);
  const prefix = phone.startsWith("+") ? phone.slice(0, 3) : "";
  const maskedCount = Math.max(0, phone.length - prefix.length - 4);
  return `${prefix}${"*".repeat(maskedCount)}${last4}`;
}

export function logAllowlistWarnings(isProd: boolean, allowlist: string[]): void {
  if (!isProd) {
    const masked = allowlist.map(maskPhoneNumber);
    console.log(`[Config] Non-production DIAL_ALLOWLIST (${masked.length} entries): [${masked.join(", ")}]`);
    if (allowlist.includes("+919999999999")) {
      console.warn("placeholder number in DIAL_ALLOWLIST");
    }
  }
}

// Execute allowlist check on startup in non-production
if (!isProduction && !isTest) {
  logAllowlistWarnings(isProduction, dialAllowlist);
}

export const config = {
  nodeEnv,
  isProduction,
  isTest,
  port: parseInt(process.env.PORT || "3000", 10),
  databaseUrl: isTest ? testDatabaseUrl : devDatabaseUrl,
  testDatabaseUrl,
  redisUrl: process.env.REDIS_URL || "redis://localhost:6379",
  webhookApiKey: process.env.API_KEY_FOR_WEBHOOKS || "your_webhook_api_key_secret",
  internalApiToken: process.env.INTERNAL_API_TOKEN || "your_internal_worker_secret_token",
  // Service token for the CRM integration API (/crm/v1). Empty = integration disabled (503).
  crmApiToken: process.env.CRM_API_TOKEN || "",
  // Service key for the CRM service API (/service, header X-Service-Key). Empty = /service disabled (503).
  voiceServiceKey: process.env.VOICE_SERVICE_KEY || "",
  recordingsDir,
  recordingRetentionDays: Number.isFinite(rawRetention) && rawRetention > 0 ? rawRetention : 30,
  telephonyWebhookSecret: process.env.TELEPHONY_WEBHOOK_SECRET || "your_telephony_webhook_secret",
  telephonyProvider: process.env.TELEPHONY_PROVIDER || "mock",
  maxConcurrentCalls: parseInt(process.env.MAX_CONCURRENT_CALLS || "5", 10),
  callWindowStart: process.env.CALL_WINDOW_START || "09:00",
  callWindowEnd: process.env.CALL_WINDOW_END || "21:00",
  // TRAI calling hours (09:00-21:00 IST): enforced in production unless ENFORCE_CALLING_HOURS=false;
  // off in local dev unless ENFORCE_CALLING_HOURS=true (owner's choice, 2026-11-02).
  // Duplicate-call rules: on unless set to "false". Tests always run with both on (vitest.config.ts).
  enforceCallingHours: isProduction
    ? (process.env.ENFORCE_CALLING_HOURS || "true").toLowerCase() !== "false"
    : (process.env.ENFORCE_CALLING_HOURS || "false").toLowerCase() === "true",
  enforceDuplicateChecks: (process.env.ENFORCE_DUPLICATE_CHECKS || "true").toLowerCase() !== "false",
  dialAllowlist,
  defaultTenantId: process.env.DEFAULT_TENANT_ID || "00000000-0000-0000-0000-000000000001",
  livekitUrl: process.env.LIVEKIT_URL || "",
  livekitApiKey: process.env.LIVEKIT_API_KEY || "",
  livekitApiSecret: process.env.LIVEKIT_API_SECRET || "",
  livekitSipTrunkId: process.env.LIVEKIT_SIP_TRUNK_ID || "",
  apiBaseUrl: process.env.API_BASE_URL || "http://localhost:3000",
  telephonyRatePerMinute,
  telephonyBillingPulseSeconds,
};

