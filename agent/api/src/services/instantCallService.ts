import { z } from "zod";
import { query, withTransaction } from "../db/index";
import { config } from "../config";
import { evaluateDialGate } from "../dialer/gate";
import { dispatchOutboundCall, findPrimaryAgent, getDialBlockReason, resolveProviderOrNull } from "../dialer/dispatch";
import { enqueueDialLead } from "../dialer/queue";
import { last4 } from "../utils/phone";

/**
 * CRM instant calls (POST /service/instant-calls): one call placed now for one CRM lead.
 * The full gate (allowlist outside production, DNC, calling window, concurrency) runs before
 * any provider request. Idempotent on crm_call_id. Quick, Enquiry, and Bulk are
 * entered by hand, so a new request for the same phone places another call.
 * Callback and inbound still return the existing call within DUPLICATE_WINDOW_SECONDS.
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
  call_type: z.enum(["form_submission", "manual_entry", "bulk_call", "callback", "inbound"]).optional().nullable(),
  company_name: z.string().trim().max(255).optional().nullable(),
  concept: z.string().trim().max(32000).optional().nullable(),
  welcome_message: z.string().trim().max(2000).optional().nullable(),
  agent_name: z.string().trim().max(255).optional().nullable(),
  language_mode: z.string().trim().max(50).optional().nullable(),
  from_number: z.string().trim().max(32).optional().nullable(),
  training_spec: z.record(z.string(), z.any()).optional().nullable(),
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

export function resolveCallType(
  explicit?: string | null,
  source?: string | null
): "form_submission" | "manual_entry" | "bulk_call" | "callback" | "inbound" {
  const clean = (explicit || "").trim().toLowerCase();
  if (
    clean === "form_submission" ||
    clean === "manual_entry" ||
    clean === "bulk_call" ||
    clean === "callback" ||
    clean === "inbound"
  ) {
    return clean;
  }
  const src = (source || "").trim().toLowerCase();
  if (src.includes("inbound")) return "inbound";
  if (src.includes("callback")) return "callback";
  if (src.includes("bulk") || src.includes("excel") || src.includes("csv")) return "bulk_call";
  if (src.includes("manual") || src.includes("dialer")) return "manual_entry";
  return "form_submission";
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

  const agent = await findPrimaryAgent(tenantId);
  if (!agent) {
    return { httpStatus: 503, body: { error: "NO_AGENT", message: "No voice agent is configured for this organization." } };
  }

  let trainingConcept = input.concept?.trim() || null;
  let trainingWelcome = input.welcome_message?.trim() || null;
  let trainingAgentName = input.agent_name?.trim() || null;
  let callCompanyName = input.company_name?.trim() || null;
  let callProjectName = input.project_name?.trim() || null;
  const crmProjectId = input.crm_project_id?.trim() || null;
  let trainingSpecJson: Record<string, any> | null =
    input.training_spec && typeof input.training_spec === "object" ? input.training_spec : null;

  if (crmProjectId && !trainingConcept) {
    const ptp = await query<{
      company_name: string;
      project_name: string;
      agent_name: string;
      concept: string;
      welcome_message: string | null;
      training_spec_json: Record<string, any> | null;
    }>(
      `SELECT company_name, project_name, agent_name, concept, welcome_message, training_spec_json
       FROM project_training_profiles
       WHERE tenant_id = $1 AND crm_project_id = $2
       LIMIT 1`,
      [tenantId, crmProjectId]
    );
    if (ptp.rows.length > 0) {
      const profile = ptp.rows[0];
      trainingConcept = profile.concept?.trim() || null;
      trainingWelcome = trainingWelcome || profile.welcome_message?.trim() || null;
      trainingAgentName = trainingAgentName || profile.agent_name?.trim() || null;
      callCompanyName = callCompanyName || profile.company_name?.trim() || null;
      callProjectName = callProjectName || profile.project_name?.trim() || null;
      if (!trainingSpecJson && profile.training_spec_json) {
        trainingSpecJson = profile.training_spec_json;
      }
    }
  }

  const fromNumber = input.from_number?.trim() ? normalizeInstantCallPhone(input.from_number) : null;
  const resolvedCallType = resolveCallType(input.call_type, input.source);
  const trainingSpecParam = trainingSpecJson ? JSON.stringify(trainingSpecJson) : null;

  // Keep local dispatch snapshot only (never overwrite the shared agents row).
  if (callCompanyName) agent.company_name = callCompanyName;
  if (callProjectName) agent.project_name = callProjectName;
  if (trainingAgentName) agent.name = trainingAgentName;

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

    // Quick, Enquiry, and Bulk are typed in by the operator. Each new request calls again.
    // The same crm_call_id is replayed above, so one submit is not placed twice.
    const handPlaced =
      resolvedCallType === "manual_entry" ||
      resolvedCallType === "bulk_call" ||
      resolvedCallType === "form_submission";
    if (config.enforceDuplicateChecks && !handPlaced) {
      const dup = await client.query<{ id: string; status: string }>(
        `SELECT c.id, c.status FROM calls c JOIN leads l ON l.id = c.lead_id
         WHERE c.tenant_id = $1 AND l.phone_e164 = $2 AND c.source = 'crm_instant' AND c.status <> 'blocked'
           AND c.created_at >= NOW() - ($3 || ' seconds')::INTERVAL
         ORDER BY c.created_at DESC LIMIT 1`,
        [tenantId, phone, String(DUPLICATE_WINDOW_SECONDS)]
      );
      if (dup.rows.length > 0) {
        return { result: blocked("duplicate", { voice_call_id: dup.rows[0].id, status: dup.rows[0].status }) };
      }
    }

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
      overrideNow,
      { hasTrainingConcept: Boolean(trainingConcept), crmProjectId }
    );
    if (!gate.allowed && gate.action === "retry_10s") {
      const callRes = await client.query<{ id: string }>(
        `INSERT INTO calls (tenant_id, lead_id, agent_id, status, source, call_type, crm_call_id, language_mode, from_number,
                            training_concept, training_welcome, training_agent_name, crm_project_id, company_name, project_name, training_spec_json)
         VALUES ($1, $2, $3, 'scheduled', 'crm_instant', $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14::jsonb) RETURNING id`,
        [
          tenantId, leadId, agent.id, resolvedCallType, input.crm_call_id, input.language_mode || null, fromNumber,
          trainingConcept, trainingWelcome, trainingAgentName, crmProjectId, callCompanyName, callProjectName, trainingSpecParam,
        ]
      );
      return { callId: callRes.rows[0].id, leadId, deferred: true };
    }
    if (!gate.allowed) {
      const reason = GATE_REASON_MAP[gate.reason] || "not_allowlisted";
      const callRes = await client.query<{ id: string }>(
        `INSERT INTO calls (tenant_id, lead_id, agent_id, status, outcome, source, call_type, crm_call_id, language_mode, from_number, ended_at,
                            training_concept, training_welcome, training_agent_name, crm_project_id, company_name, project_name, training_spec_json)
         VALUES ($1, $2, $3, 'blocked', $4, 'crm_instant', $5, $6, $7, $8, NOW(), $9, $10, $11, $12, $13, $14, $15::jsonb) RETURNING id`,
        [
          tenantId, leadId, agent.id, `blocked_${reason}`, resolvedCallType, input.crm_call_id, input.language_mode || null, fromNumber,
          trainingConcept, trainingWelcome, trainingAgentName, crmProjectId, callCompanyName, callProjectName, trainingSpecParam,
        ]
      );
      await client.query(
        `INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'dial_gate_blocked', $2)`,
        [callRes.rows[0].id, JSON.stringify({ reason: gate.reason, source: "crm_instant" })]
      );
      return { result: blocked(reason, { voice_call_id: callRes.rows[0].id, status: "blocked" }) };
    }

    await client.query("UPDATE leads SET status = 'calling', attempts = attempts + 1 WHERE id = $1", [leadId]);
    const callRes = await client.query<{ id: string }>(
      `INSERT INTO calls (tenant_id, lead_id, agent_id, status, started_at, source, call_type, crm_call_id, language_mode, from_number,
                          training_concept, training_welcome, training_agent_name, crm_project_id, company_name, project_name, training_spec_json)
       VALUES ($1, $2, $3, 'queued', NOW(), 'crm_instant', $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14::jsonb) RETURNING id`,
      [
        tenantId, leadId, agent.id, resolvedCallType, input.crm_call_id, input.language_mode || null, fromNumber,
        trainingConcept, trainingWelcome, trainingAgentName, crmProjectId, callCompanyName, callProjectName, trainingSpecParam,
      ]
    );
    const callId = callRes.rows[0].id;
    await client.query(
      `INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'dial_initiated', $2)`,
      [callId, JSON.stringify({ ...gate.details, phone: undefined, source: "crm_instant" })]
    );
    return { callId, leadId };
  });

  if ("result" in outcome && outcome.result) return outcome.result;
  const { callId, leadId, deferred } = outcome as { callId: string; leadId: string; deferred?: boolean };

  if (deferred) {
    await enqueueDialLead(leadId, tenantId, {
      delayMs: 10000,
      reason: "retry_concurrency",
      customJobId: `instant-${callId}-${Date.now()}`,
      instantCallId: callId,
    });
    return { httpStatus: 202, body: { voice_call_id: callId, status: "queued" } };
  }

  // The provider request runs after the answer so the CRM is never held by the carrier API.
  const dispatch = dispatchOutboundCall({
    provider,
    callId,
    lead: { id: leadId, name: input.name, phone_e164: phone, tenant_id: tenantId },
    agent,
    fromNumber,
  }).catch((err) => {
    console.error(`[InstantCall] call=${callId} dispatch error to ${last4(phone)}: ${err?.message || err}`);
  });
  return { httpStatus: 202, body: { voice_call_id: callId, status: "queued" }, dispatch };
}

const CREDIT_BLOCK_RECHECK_MS = 30 * 60 * 1000;

/** Dial a call that was stored as `scheduled` because MAX_CONCURRENT_CALLS was full. */
export async function resumeScheduledInstantCall(
  callId: string,
  tenantId: string,
  overrideNow?: Date
): Promise<void> {
  if ((await getDialBlockReason()) || !resolveProviderOrNull()) {
    const stillScheduled = await query<{ id: string }>(
      `SELECT id FROM calls WHERE id = $1 AND tenant_id = $2 AND status = 'scheduled'`,
      [callId, tenantId]
    );
    if (stillScheduled.rows.length > 0) {
      await enqueueDialLead(stillScheduled.rows[0].id, tenantId, {
        delayMs: CREDIT_BLOCK_RECHECK_MS,
        reason: "provider_blocked",
        customJobId: `instant-${callId}-${Date.now()}`,
        instantCallId: callId,
      });
    }
    return;
  }

  const outcome = await withTransaction(async (client) => {
    await client.query("SELECT pg_advisory_xact_lock(hashtext($1))", [`instant_call:${tenantId}`]);

    const row = await client.query<{
      id: string;
      lead_id: string;
      agent_id: string;
      status: string;
      from_number: string | null;
      training_concept: string | null;
      name: string;
      phone_e164: string;
      lead_attempts: number;
      lead_status: string;
      agent_name: string;
      voice: string;
      system_prompt: string;
      project_name: string;
      company_name: string;
    }>(
      `SELECT c.id, c.lead_id, c.agent_id, c.status, c.from_number, c.training_concept,
              l.name, l.phone_e164, l.attempts AS lead_attempts, l.status AS lead_status,
              a.name AS agent_name, a.voice, a.system_prompt, a.project_name, a.company_name
       FROM calls c
       JOIN leads l ON l.id = c.lead_id
       JOIN agents a ON a.id = c.agent_id
       WHERE c.id = $1 AND c.tenant_id = $2
       FOR UPDATE OF c`,
      [callId, tenantId]
    );
    const call = row.rows[0];
    if (!call || call.status !== "scheduled") return { action: "noop" as const };

    const gate = await evaluateDialGate(
      tenantId,
      {
        id: call.lead_id,
        tenant_id: tenantId,
        name: call.name,
        phone_e164: call.phone_e164,
        attempts: Number(call.lead_attempts || 0),
        status: call.lead_status || "pending",
      },
      overrideNow,
      { hasTrainingConcept: Boolean(call.training_concept?.trim()) }
    );

    if (!gate.allowed && gate.action === "retry_10s") {
      return { action: "requeue" as const, delayMs: 10000, reason: "retry_concurrency" as const, leadId: call.lead_id };
    }
    if (!gate.allowed && gate.action === "reschedule") {
      const delayMs = Math.max(60_000, Number(gate.details?.delayMs || 60_000));
      return { action: "requeue" as const, delayMs, reason: "reschedule_window" as const, leadId: call.lead_id };
    }
    if (!gate.allowed) {
      const reason = GATE_REASON_MAP[gate.reason] || "not_allowlisted";
      await client.query(
        `UPDATE calls SET status = 'blocked', outcome = $2, ended_at = NOW() WHERE id = $1`,
        [callId, `blocked_${reason}`]
      );
      await client.query(
        `INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'dial_gate_blocked', $2)`,
        [callId, JSON.stringify({ reason: gate.reason, source: "crm_instant_scheduled" })]
      );
      return { action: "blocked" as const };
    }

    await client.query("UPDATE leads SET status = 'calling', attempts = attempts + 1 WHERE id = $1", [call.lead_id]);
    await client.query(
      `UPDATE calls SET status = 'queued', started_at = COALESCE(started_at, NOW()) WHERE id = $1`,
      [callId]
    );
    await client.query(
      `INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'dial_initiated', $2)`,
      [callId, JSON.stringify({ ...gate.details, phone: undefined, source: "crm_instant_scheduled" })]
    );
    return { action: "dispatch" as const, call };
  });

  if (outcome.action === "requeue") {
    await enqueueDialLead(outcome.leadId, tenantId, {
      delayMs: outcome.delayMs,
      reason: outcome.reason,
      customJobId: `instant-${callId}-${Date.now()}`,
      instantCallId: callId,
    });
    return;
  }
  if (outcome.action !== "dispatch") return;

  const provider = resolveProviderOrNull();
  if (!provider) return;
  const { call } = outcome;
  await dispatchOutboundCall({
    provider,
    callId,
    lead: { id: call.lead_id, name: call.name, phone_e164: call.phone_e164, tenant_id: tenantId },
    fromNumber: call.from_number || null,
    agent: {
      id: call.agent_id,
      name: call.agent_name,
      voice: call.voice,
      system_prompt: call.system_prompt,
      project_name: call.project_name,
      company_name: call.company_name,
    },
  });
}
