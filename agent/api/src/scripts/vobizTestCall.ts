import { query, pool } from "../db/index";
import { redis } from "../db/redis";
import { config } from "../config";
import { evaluateDialGate } from "../dialer/gate";
import { dispatchOutboundCall, getDialBlockReason } from "../dialer/dispatch";
import { VobizStreamProvider } from "../telephony/vobiz_stream.provider";
import { last4 } from "../utils/phone";

/**
 * One owner test call through the Vobiz provider (scripts/vobiz_test_call.py runs this).
 * Runs the dial gate with the clock set to 12:00 IST, so ONLY the calling-window check is bypassed:
 * allowlist, DNC, attempt cap and concurrency still apply. Prints one JSON line without secrets.
 */
function noonIstToday(): Date {
  const ist = new Date(Date.now() + 330 * 60_000);
  return new Date(Date.UTC(ist.getUTCFullYear(), ist.getUTCMonth(), ist.getUTCDate(), 12, 0) - 330 * 60_000);
}

async function main(): Promise<number> {
  const testNumber = (process.env.VOBIZ_TEST_TO_NUMBER || "").trim();
  const allowlist = config.dialAllowlist;
  if (!testNumber || allowlist.length !== 1 || allowlist[0] !== testNumber) {
    console.error("FAIL: VOBIZ_TEST_TO_NUMBER must be the only number on DIAL_ALLOWLIST");
    return 1;
  }
  if (await getDialBlockReason()) {
    console.error("FAIL: provider credit block is set (live_readiness.py --clear-credit-block after a top-up)");
    return 1;
  }
  const provider = new VobizStreamProvider(); // refuses with the missing variable names

  const tenantId = config.defaultTenantId;
  const leadRes = await query<{ id: string; name: string; phone_e164: string; tenant_id: string; attempts: number; status: string }>(
    "SELECT id, name, phone_e164, tenant_id, attempts, status FROM leads WHERE tenant_id = $1 AND phone_e164 = $2 ORDER BY created_at ASC LIMIT 1",
    [tenantId, testNumber]
  );
  let lead = leadRes.rows[0];
  if (!lead) {
    const ins = await query<typeof lead>(
      `INSERT INTO leads (tenant_id, name, phone_e164, status, source)
       VALUES ($1, 'Test Owner', $2, 'pending', 'manual')
       RETURNING id, name, phone_e164, tenant_id, attempts, status`,
      [tenantId, testNumber]
    );
    lead = ins.rows[0];
  }

  const gate = await evaluateDialGate(tenantId, lead, noonIstToday());
  if (!gate.allowed) {
    console.error(`FAIL: dial gate refused the test call: ${gate.reason}`);
    return 1;
  }

  const agentRes = await query<{
    id: string;
    name: string;
    voice: string;
    system_prompt: string;
    project_name: string;
    company_name: string;
  }>("SELECT id, name, voice, system_prompt, project_name, company_name FROM agents WHERE tenant_id = $1 ORDER BY created_at ASC LIMIT 1", [
    tenantId,
  ]);
  const agent = agentRes.rows[0];
  if (!agent) {
    console.error("FAIL: no agent for the default tenant (run npm run seed)");
    return 1;
  }

  // The call row exists before the API request (R7.2)
  const callRes = await query<{ id: string }>(
    `INSERT INTO calls (tenant_id, lead_id, agent_id, status, started_at)
     VALUES ($1, $2, $3, 'queued', NOW()) RETURNING id`,
    [tenantId, lead.id, agent.id]
  );
  const callId = callRes.rows[0].id;
  await query(`INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'dial_initiated', $2)`, [
    callId,
    JSON.stringify({ ...gate.details, phone: undefined, gate_bypassed: "calling_window_only" }),
  ]);

  const result = await dispatchOutboundCall({ provider, callId, lead, agent });
  const row = (await query<{ status: string; provider_call_id: string | null; outcome: string | null }>(
    "SELECT status, provider_call_id, outcome FROM calls WHERE id = $1",
    [callId]
  )).rows[0];
  console.log(
    JSON.stringify({
      result,
      call_id: callId,
      vobiz_call_id: row?.provider_call_id || null,
      status: row?.status,
      outcome: row?.outcome || null,
      to_last4: last4(testNumber),
      gate_bypassed: "calling_window_only",
    })
  );
  return result === "placed" || result === "unknown" ? 0 : 1;
}

main()
  .catch((err) => {
    console.error(`FAIL: ${err?.message || err}`);
    return 1;
  })
  .then(async (code) => {
    await pool.end();
    redis.disconnect();
    process.exit(code);
  });
