import { pool, query } from "./index";
import { config } from "../config";
import { upsertPhoneNumber } from "../services/phoneNumberService";
import { last4 } from "../utils/phone";

/**
 * Seeds the owner's Vobiz number into phone_numbers from VOBIZ_FROM_NUMBER: inbound + outbound number
 * of the default tenant. Prints variable names and the last 4 digits only.
 */
export async function seedPhoneNumbers(env: NodeJS.ProcessEnv = process.env): Promise<number> {
  const tenantId = config.defaultTenantId;
  const agentRes = await query<{ id: string }>(
    "SELECT id FROM agents WHERE tenant_id = $1 ORDER BY created_at ASC LIMIT 1",
    [tenantId]
  );
  const agentId = agentRes.rows[0]?.id || null;

  const vobizNumber = (env.VOBIZ_FROM_NUMBER || "").trim();
  if (!vobizNumber) {
    console.log("[Seed] phone_numbers: VOBIZ_FROM_NUMBER is not set; skipped");
    return 0;
  }
  await upsertPhoneNumber({
    e164: vobizNumber,
    tenantId,
    agentId,
    label: "VOBIZ_FROM_NUMBER",
    inboundEnabled: true,
    outboundEnabled: true,
  });
  console.log(`[Seed] phone_numbers: upserted VOBIZ_FROM_NUMBER ${last4(vobizNumber)} (inbound + outbound)`);
  return 1;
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
