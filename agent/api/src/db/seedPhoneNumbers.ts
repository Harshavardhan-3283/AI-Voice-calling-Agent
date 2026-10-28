import { pool, query } from "./index";
import { config } from "../config";
import { upsertPhoneNumber } from "../services/phoneNumberService";
import { last4 } from "../utils/phone";

/**
 * Seeds the owner's ExoPhone(s) into phone_numbers from environment variables:
 * - EXOTEL_CALLER_ID: inbound + outbound number of the default tenant (seed value for outbound caller ID)
 * - EXOTEL_INBOUND_NUMBERS: optional comma-separated list of extra inbound-only ExoPhones
 * - TWILIO_FROM_NUMBER: the Twilio number (inbound + outbound) for the demo tenant
 * - VOBIZ_FROM_NUMBER: the Vobiz number (inbound + outbound) for the demo tenant
 *
 * Prints variable names and counts only, never the numbers.
 */
export async function seedPhoneNumbers(env: NodeJS.ProcessEnv = process.env): Promise<number> {
  const tenantId = config.defaultTenantId;
  const agentRes = await query<{ id: string }>(
    "SELECT id FROM agents WHERE tenant_id = $1 ORDER BY created_at ASC LIMIT 1",
    [tenantId]
  );
  const agentId = agentRes.rows[0]?.id || null;

  let count = 0;
  const callerId = (env.EXOTEL_CALLER_ID || "").trim();
  if (callerId) {
    await upsertPhoneNumber({
      e164: callerId,
      tenantId,
      agentId,
      label: "EXOTEL_CALLER_ID",
      inboundEnabled: true,
      outboundEnabled: true,
    });
    count += 1;
    console.log("[Seed] phone_numbers: upserted EXOTEL_CALLER_ID (inbound + outbound)");
  } else {
    console.log("[Seed] phone_numbers: EXOTEL_CALLER_ID is not set; skipped");
  }

  const twilioNumber = (env.TWILIO_FROM_NUMBER || "").trim();
  if (twilioNumber) {
    await upsertPhoneNumber({
      e164: twilioNumber,
      tenantId,
      agentId,
      label: "TWILIO_FROM_NUMBER",
      inboundEnabled: true,
      outboundEnabled: true,
    });
    count += 1;
    console.log(`[Seed] phone_numbers: upserted TWILIO_FROM_NUMBER ${last4(twilioNumber)} (inbound + outbound)`);
  }

  const vobizNumber = (env.VOBIZ_FROM_NUMBER || "").trim();
  if (vobizNumber) {
    await upsertPhoneNumber({
      e164: vobizNumber,
      tenantId,
      agentId,
      label: "VOBIZ_FROM_NUMBER",
      inboundEnabled: true,
      outboundEnabled: true,
    });
    count += 1;
    console.log(`[Seed] phone_numbers: upserted VOBIZ_FROM_NUMBER ${last4(vobizNumber)} (inbound + outbound)`);
  }

  const inboundList = (env.EXOTEL_INBOUND_NUMBERS || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  for (const num of inboundList) {
    await upsertPhoneNumber({
      e164: num,
      tenantId,
      agentId,
      label: "EXOTEL_INBOUND_NUMBERS",
      inboundEnabled: true,
      outboundEnabled: false,
    });
    count += 1;
  }
  if (inboundList.length > 0) {
    console.log(`[Seed] phone_numbers: upserted ${inboundList.length} number(s) from EXOTEL_INBOUND_NUMBERS`);
  }
  return count;
}

if (process.argv[1]?.endsWith("seedPhoneNumbers.ts")) {
  seedPhoneNumbers()
    .then((n) => {
      console.log(`[Seed] phone_numbers: ${n} row(s) upserted`);
      return pool.end();
    })
    .catch((err) => {
      console.error("[Seed Failed]", err.message);
      process.exit(1);
    });
}
