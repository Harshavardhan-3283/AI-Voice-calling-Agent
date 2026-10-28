import crypto from "crypto";
import { query, pool } from "../db/index";
import { config } from "../config";
import { TwilioStreamProvider } from "../telephony/twilio_stream.provider";
import { isNumberDnc } from "../services/dncService";
import { DEMO_AGENT } from "../prompts/real_estate_prompt";
import { last4 } from "../utils/phone";

async function main() {
  const testNumber = (process.env.TWILIO_TEST_TO_NUMBER || "").trim();
  const allowlist = (process.env.DIAL_ALLOWLIST || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

  if (!testNumber) {
    console.error("FAIL: TWILIO_TEST_TO_NUMBER is not set");
    process.exit(1);
  }

  if (allowlist.length !== 1) {
    console.error(`FAIL: DIAL_ALLOWLIST must have exactly one number (found ${allowlist.length})`);
    process.exit(1);
  }

  if (allowlist[0] !== testNumber) {
    console.error("FAIL: TWILIO_TEST_TO_NUMBER is not in DIAL_ALLOWLIST");
    process.exit(1);
  }

  const tenantId = config.defaultTenantId;
  if (await isNumberDnc(tenantId, testNumber)) {
    console.error(`FAIL: Test number ${last4(testNumber)} is on the Do Not Call (DNC) list`);
    process.exit(1);
  }

  // 1. Get or create lead
  const leadRes = await query<{ id: string; name: string; phone_e164: string; tenant_id: string }>(
    `SELECT id, name, phone_e164, tenant_id FROM leads WHERE tenant_id = $1 AND phone_e164 = $2 LIMIT 1`,
    [tenantId, testNumber]
  );
  let lead = leadRes.rows[0];
  if (!lead) {
    const insertLead = await query<{ id: string; name: string; phone_e164: string; tenant_id: string }>(
      `INSERT INTO leads (tenant_id, name, phone_e164, status, source)
       VALUES ($1, 'Test Owner', $2, 'pending', 'manual')
       RETURNING id, name, phone_e164, tenant_id`,
      [tenantId, testNumber]
    );
    lead = insertLead.rows[0];
  }

  // 2. Insert call row
  const callId = crypto.randomUUID();
  await query(
    `INSERT INTO calls (id, tenant_id, lead_id, direction, status, started_at)
     VALUES ($1, $2, $3, 'outbound', 'queued', NOW())`,
    [callId, tenantId, lead.id]
  );

  // 3. Place call via R5 provider code
  const provider = new TwilioStreamProvider();
  const agentConfig = {
    id: "00000000-0000-0000-0000-000000000002",
    name: "మాయ",
    voice: "roopa",
    systemPrompt: DEMO_AGENT.systemPrompt,
    projectName: "Vennela Heights",
    companyName: "ఆరుణ్య డెవలపర్స్",
  };

  const res = await provider.startOutboundCall({
    callId,
    lead: {
      id: lead.id,
      name: lead.name,
      tenant_id: lead.tenant_id,
      phone_e164: lead.phone_e164,
    },
    agentConfig,
  });

  await query(`UPDATE calls SET status = 'in-progress', provider_call_id = $2 WHERE id = $1`, [callId, res.providerCallId]);

  console.log(
    JSON.stringify({
      call_sid: res.providerCallId,
      status: "queued",
      call_id: callId,
      to_last4: last4(testNumber),
      gate_bypassed: "calling_window_only",
    })
  );

  await pool.end();
}

main().catch((err) => {
  console.error("FAIL:", err.message || err);
  process.exit(1);
});
