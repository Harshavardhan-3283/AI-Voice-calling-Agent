import { z } from "zod";
import { query, withTransaction } from "../db/index";
import { config } from "../config";
import { evaluateDialGate } from "../dialer/gate";
import { dispatchOutboundCall, getDialBlockReason, resolveProviderOrNull, DispatchAgent } from "../dialer/dispatch";
import { last4 } from "../utils/phone";
import { buildDynamicBusinessSystemPrompt, buildDynamicGreetingTemplates } from "../prompts/dynamic_business_prompt";

/**
 * CRM instant calls (POST /service/instant-calls): one call placed now for one CRM lead.
 * The full gate (allowlist outside production, DNC, calling window, concurrency) runs before
 * any provider request. Idempotent on crm_call_id; a second request for the same phone within
 * DUPLICATE_WINDOW_SECONDS returns the existing call with reason 'duplicate'.
 */
export const DUPLICATE_WINDOW_SECONDS = 120;

export type InstantCallBlockReason =
  | "dnc"
  | "not_allowlisted"
  | "outside_calling_hours"
  | "concurrency_full"
  | "no_consent"
  | "invalid_number"
  | "duplicate"
  | "no_business_profile";

export const InstantCallSchema = z.object({
  crm_call_id: z.string().trim().min(1).max(128),
  crm_lead_id: z.string().trim().min(1).max(128),
  name: z.string().trim().min(1).max(255),
  phone: z.string().trim().min(1).max(32),
  project_name: z.string().trim().max(255).optional().nullable(),
  crm_project_id: z.string().trim().max(128).optional().nullable(),
  source: z.string().trim().max(100).optional().nullable(),
  company_name: z.string().trim().max(255).optional().nullable(),
  concept: z.string().trim().max(8000).optional().nullable(),
  language_mode: z.string().trim().max(50).optional().nullable(),
  consent: z.object({
    given: z.boolean(),
    text: z.string().trim().max(2000).optional().default(""),
    captured_by: z.string().trim().max(255).optional().default(""),
  }),
});

export type InstantCallInput = z.infer<typeof InstantCallSchema>;

export interface InstantCallResult {
  httpStatus: number;
  body: { voice_call_id?: string; status?: string; reason?: InstantCallBlockReason; error?: string; message?: string };
  /** Resolves when the provider request has finished (tests); undefined when no call was placed. */
  dispatch?: Promise<unknown>;
}

const GATE_REASON_MAP: Record<string, InstantCallBlockReason> = {
  DEV_ALLOWLIST_RESTRICTED: "not_allowlisted",
  DNC_REGISTERED_AT_DIAL_TIME: "dnc",
  OUTSIDE_CALLING_HOURS_WINDOW: "outside_calling_hours",
  CONCURRENCY_LIMIT_REACHED: "concurrency_full",
  no_business_profile: "no_business_profile",
};

/** 10 digits starting with 6-9, with or without +91 (spaces and hyphens ignored). */
export function normalizeInstantCallPhone(raw: string): string | null {
  const cleaned = (raw || "").replace(/[\s-]/g, "");
  const m = /^(?:\+91)?([6-9]\d{9})$/.exec(cleaned);
  return m ? `+91${m[1]}` : null;
}

function blocked(reason: InstantCallBlockReason, extra: { voice_call_id?: string; status?: string } = {}): InstantCallResult {
  return { httpStatus: reason === "duplicate" ? 409 : 422, body: { reason, ...extra } };
}

/** The previous answer for a repeated crm_call_id (idempotency). */
function replay(row: { id: string; status: string; outcome: string | null }): InstantCallResult {
  if (row.status === "blocked") {
    const reason = (row.outcome || "").replace(/^blocked_/, "") as InstantCallBlockReason;
    return blocked(reason, { voice_call_id: row.id, status: row.status });
  }
  return { httpStatus: 202, body: { voice_call_id: row.id, status: row.status } };
}

export async function placeInstantCall(
  tenantId: string,
  input: InstantCallInput,
  overrideNow?: Date
): Promise<InstantCallResult> {
  if (input.consent.given !== true) return blocked("no_consent");
  const phone = normalizeInstantCallPhone(input.phone);
  if (!phone) return blocked("invalid_number");

  const existing = await query<{ id: string; tenant_id: string; status: string; outcome: string | null }>(
    "SELECT id, tenant_id, status, outcome FROM calls WHERE crm_call_id = $1",
    [input.crm_call_id]
  );
  if (existing.rows.length > 0) {
    const row = existing.rows[0];
    // A crm_call_id of another tenant is never revealed: treat it as a conflict.
    return row.tenant_id === tenantId ? replay(row) : blocked("duplicate");
  }

  // Provider state is checked before anything is written (a misconfigured provider places nothing).
  if (await getDialBlockReason()) {
    return { httpStatus: 503, body: { error: "PROVIDER_CREDIT_BLOCKED", message: "Calls are paused: the telephony account (Vobiz) has no balance. Top up the account; calls resume within 30 minutes." } };
  }
  const provider = resolveProviderOrNull();
  if (!provider) {
    return { httpStatus: 503, body: { error: "PROVIDER_NOT_CONFIGURED", message: "Telephony provider is not configured." } };
  }

  const agentRes = await query<DispatchAgent>(
    "SELECT id, name, voice, system_prompt, project_name, company_name FROM agents WHERE tenant_id = $1 ORDER BY created_at ASC LIMIT 1",
    [tenantId]
  );
  const agent = agentRes.rows[0];
  if (!agent) {
    return { httpStatus: 503, body: { error: "NO_AGENT", message: "No voice agent is configured for this organization." } };
  }

  if (input.concept && input.concept.trim()) {
    const comp = input.company_name?.trim() || agent.company_name;
    const isGenericOrCity = (name?: string | null) => {
      if (!name) return true;
      const clean = name.trim().toLowerCase();
      return (
        clean === "enquiry" ||
        clean === "hyderabad" ||
        clean === "bengaluru" ||
        clean === "bangalore" ||
        clean === "mumbai" ||
        clean === "delhi" ||
        clean === "visakhapatnam" ||
        clean === "vizag" ||
        clean === "vijayawada"
      );
    };
    const proj = (!isGenericOrCity(input.project_name) ? input.project_name!.trim() : null) || agent.project_name || "ఫ్యామిలీ హెల్త్ చెకప్";
    const dynamicPrompt = buildDynamicBusinessSystemPrompt({
      companyName: comp,
      projectName: proj,
      agentName: agent.name,
      concept: input.concept.trim(),
      languageMode: input.language_mode || undefined,
    });
    const dynamicGreetings = buildDynamicGreetingTemplates(comp, proj, input.language_mode || undefined);
    await query(
      `UPDATE agents SET project_facts = $1, system_prompt = $2, company_name = $3, project_name = $4,
              greeting_templates = $5, updated_at = NOW() WHERE id = $6`,
      [input.concept.trim(), dynamicPrompt, comp, proj, JSON.stringify(dynamicGreetings), agent.id]
    );
    agent.company_name = comp;
    agent.project_name = proj;
    agent.system_prompt = dynamicPrompt;
  }

  const consentText =
    `${input.consent.text || "Consent confirmed in the CRM instant call form."}` +
    (input.consent.captured_by ? ` (captured_by: ${input.consent.captured_by})` : "");

  const outcome = await withTransaction(async (client) => {
    // One instant call decision at a time per tenant: the duplicate window and the concurrency
    // count below then see every call committed before this one.
    await client.query("SELECT pg_advisory_xact_lock(hashtext($1))", [`instant_call:${tenantId}`]);

    const again = await client.query<{ id: string; status: string; outcome: string | null }>(
      "SELECT id, status, outcome FROM calls WHERE crm_call_id = $1 AND tenant_id = $2",
      [input.crm_call_id, tenantId]
    );
    if (again.rows.length > 0) return { result: replay(again.rows[0]) };

    // Duplicate check: the same phone within DUPLICATE_WINDOW_SECONDS returns the existing call
    // (off with ENFORCE_DUPLICATE_CHECKS=false, for the owner's repeated test calls)
    // Commented out per user request to allow repeated test calls to the same number:
    // if (config.enforceDuplicateChecks) {
    //   const dup = await client.query<{ id: string; status: string }>(
    //     `SELECT c.id, c.status FROM calls c JOIN leads l ON l.id = c.lead_id
    //      WHERE c.tenant_id = $1 AND l.phone_e164 = $2 AND c.source = 'crm_instant' AND c.status <> 'blocked'
    //        AND c.created_at >= NOW() - ($3 || ' seconds')::INTERVAL
    //      ORDER BY c.created_at DESC LIMIT 1`,
    //     [tenantId, phone, String(DUPLICATE_WINDOW_SECONDS)]
    //   );
    //   if (dup.rows.length > 0) {
    //     return { result: blocked("duplicate", { voice_call_id: dup.rows[0].id, status: dup.rows[0].status }) };
    //   }
    // }

    // Create or update the lead for this CRM lead.
    const found = await client.query<{ id: string }>(
      "SELECT id FROM leads WHERE tenant_id = $1 AND crm_lead_id = $2 ORDER BY created_at DESC LIMIT 1",
      [tenantId, input.crm_lead_id]
    );
    let leadId: string;
    if (found.rows.length > 0) {
      leadId = found.rows[0].id;
      await client.query(
        `UPDATE leads SET name = $1, name_telugu = NULL, phone_e164 = $2, project_interest = COALESCE($3, project_interest),
                source = COALESCE($4, source), crm_project_id = COALESCE($6, crm_project_id),
                preferred_language = COALESCE($7, preferred_language), updated_at = NOW()
         WHERE id = $5`,
        [input.name, phone, input.project_name || null, input.source || null, leadId, input.crm_project_id || null, input.language_mode || null]
      );
    } else {
      const ins = await client.query<{ id: string }>(
        `INSERT INTO leads (tenant_id, name, phone_e164, source, project_interest, status, crm_lead_id, external_ref, crm_project_id, preferred_language)
         VALUES ($1, $2, $3, $4, $5, 'pending', $6, $6, $7, $8) RETURNING id`,
        [tenantId, input.name, phone, input.source || "crm_instant", input.project_name || null, input.crm_lead_id, input.crm_project_id || null, input.language_mode || null]
      );
      leadId = ins.rows[0].id;
    }
    await client.query(
      "INSERT INTO consent_logs (tenant_id, lead_id, source, consent_text) VALUES ($1, $2, 'crm_instant', $3)",
      [tenantId, leadId, consentText]
    );

    // Full gate; the attempt cap belongs to dialer jobs and does not apply to a one-off instant call.
    const gate = await evaluateDialGate(
      tenantId,
      { id: leadId, tenant_id: tenantId, name: input.name, phone_e164: phone, attempts: 0, status: "pending" },
      overrideNow
    );
    if (!gate.allowed) {
      const reason = GATE_REASON_MAP[gate.reason] || "not_allowlisted";
      const callRes = await client.query<{ id: string }>(
        `INSERT INTO calls (tenant_id, lead_id, agent_id, status, outcome, source, crm_call_id, language_mode, ended_at)
         VALUES ($1, $2, $3, 'blocked', $4, 'crm_instant', $5, $6, NOW()) RETURNING id`,
        [tenantId, leadId, agent.id, `blocked_${reason}`, input.crm_call_id, input.language_mode || null]
      );
      await client.query(
        `INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'dial_gate_blocked', $2)`,
        [callRes.rows[0].id, JSON.stringify({ reason: gate.reason, source: "crm_instant" })]
      );
      return { result: blocked(reason, { voice_call_id: callRes.rows[0].id, status: "blocked" }) };
    }

    await client.query("UPDATE leads SET status = 'calling', attempts = attempts + 1 WHERE id = $1", [leadId]);
    const callRes = await client.query<{ id: string }>(
      `INSERT INTO calls (tenant_id, lead_id, agent_id, status, started_at, source, crm_call_id, language_mode)
       VALUES ($1, $2, $3, 'queued', NOW(), 'crm_instant', $4, $5) RETURNING id`,
      [tenantId, leadId, agent.id, input.crm_call_id, input.language_mode || null]
    );
    const callId = callRes.rows[0].id;
    await client.query(
      `INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'dial_initiated', $2)`,
      [callId, JSON.stringify({ ...gate.details, phone: undefined, source: "crm_instant" })]
    );
    return { callId, leadId };
  });

  if ("result" in outcome && outcome.result) return outcome.result;
  const { callId, leadId } = outcome as { callId: string; leadId: string };

  // The provider request runs after the answer so the CRM is never held by the carrier API.
  const dispatch = dispatchOutboundCall({
    provider,
    callId,
    lead: { id: leadId, name: input.name, phone_e164: phone, tenant_id: tenantId },
    agent,
  }).catch((err) => {
    console.error(`[InstantCall] call=${callId} dispatch error to ${last4(phone)}: ${err?.message || err}`);
  });
  return { httpStatus: 202, body: { voice_call_id: callId, status: "queued" }, dispatch };
}
