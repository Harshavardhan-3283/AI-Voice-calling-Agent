import { query } from "../db/index";
import { AppError } from "../middleware/errorHandler";
import { config } from "../config";
import { isNumberDnc } from "./dncService";
import { findInboundNumber } from "./phoneNumberService";
import { CallContext, getCallContext } from "./callService";
import { normalizeE164, last4 } from "../utils/phone";
import { isUuid } from "../utils/http";

export type StreamStartAction =
  | "accept"
  | "reject_unknown_number"
  | "reject_dnc"
  | "reject_busy"
  | "reject_ended"
  | "reject_no_profile";

export interface StreamStartInput {
  call_sid: string;
  stream_sid?: string;
  from: string;
  to: string;
  custom_parameters?: Record<string, string>;
}

export interface StreamStartResult {
  action: StreamStartAction;
  direction: "inbound" | "outbound";
  call_id: string | null;
  lead_id: string | null;
  is_dnc: boolean;
  context: CallContext | null;
}

const TERMINAL_STATUSES = ["completed", "failed", "busy", "no-answer"];
const ACTIVE_STATUSES = ["queued", "ringing", "answered", "unknown"];

async function logEvent(callId: string, type: string, payload: Record<string, any>): Promise<void> {
  await query(`INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, $2, $3)`, [
    callId,
    type,
    JSON.stringify(payload),
  ]);
}

/**
 * Handles the start event of one Vobiz stream.
 *
 * Outbound (R6.3): the stream is linked to its call row by our call id (stream parameter) or by the
 * provider call id stored when the call was placed. Never linked by phone number.
 * If the flow marks the stream as outbound (custom parameter direction=outbound) and no row is
 * linked yet, a 404 STREAM_LINK_NOT_FOUND is returned so the stream server can retry briefly.
 *
 * Inbound (R5), in order: map "to" to tenant/agent; normalize "from"; find or create the lead
 * (source 'inbound'); create the call row; consent_logs 'inbound_call'; DNC check; concurrency check.
 * Inbound calls are allowed outside the calling window.
 */
export async function startStreamCall(input: StreamStartInput): Promise<StreamStartResult> {
  const params = input.custom_parameters || {};

  // --- Outbound link ---
  // Our call id arrives as a stream parameter (the stream server forwards parameters only after the
  // per-call token matched); otherwise link by the provider call id stored when the call was placed.
  const paramCallId = (params.call_id || "").trim();
  if (paramCallId && isUuid(paramCallId) && (params.direction || "").toLowerCase() === "outbound") {
    await query(
      `UPDATE calls SET provider_call_id = COALESCE(provider_call_id, $2)
       WHERE id = $1 AND direction = 'outbound' AND $2 <> ''`,
      [paramCallId, input.call_sid || ""]
    );
  }
  if (input.call_sid || paramCallId) {
    const linked = await query<{ id: string; lead_id: string; status: string }>(
      `SELECT id, lead_id, status FROM calls
       WHERE direction = 'outbound'
         AND ((provider_call_id = $1 AND $1 <> '') OR ($2::text <> '' AND id::text = $2))
       ORDER BY created_at DESC LIMIT 1`,
      [input.call_sid || "", paramCallId && isUuid(paramCallId) ? paramCallId : ""]
    );
    if (linked.rows.length > 0) {
      const call = linked.rows[0];
      if (TERMINAL_STATUSES.includes(call.status)) {
        await logEvent(call.id, "stream_rejected", { reason: "call_already_ended", status: call.status });
        return { action: "reject_ended", direction: "outbound", call_id: call.id, lead_id: call.lead_id, is_dnc: false, context: null };
      }
      await query(
        `UPDATE calls SET status = 'answered', answered_at = COALESCE(answered_at, NOW())
         WHERE id = $1 AND status IN ('queued', 'ringing', 'unknown', 'answered')`,
        [call.id]
      );
      await logEvent(call.id, "stream_started", {
        direction: "outbound",
        linked_by: paramCallId ? "call_id_parameter" : "call_sid",
        stream_sid: input.stream_sid || null,
      });
      const context = await getCallContext(call.id);
      return { action: "accept", direction: "outbound", call_id: call.id, lead_id: call.lead_id, is_dnc: false, context };
    }
  }

  if ((params.direction || "").toLowerCase() === "outbound") {
    throw new AppError(
      "No outbound call row is linked to this stream's call_sid yet",
      404,
      "STREAM_LINK_NOT_FOUND"
    );
  }

  // --- Inbound ---
  // 1. Map "to" to tenant and agent
  const number = await findInboundNumber(input.to);
  if (!number) {
    console.warn(`[Inbound] WARN unknown or inbound-disabled number ${last4(input.to)} (call_sid=${input.call_sid})`);
    return { action: "reject_unknown_number", direction: "inbound", call_id: null, lead_id: null, is_dnc: false, context: null };
  }
  const tenantId = number.tenant_id;
  let agentId = number.agent_id;
  if (!agentId) {
    const agentRes = await query<{ id: string; project_name: string }>(
      "SELECT id FROM agents WHERE tenant_id = $1 ORDER BY created_at ASC LIMIT 1",
      [tenantId]
    );
    agentId = agentRes.rows[0]?.id || null;
  }
  const agentRow = agentId
    ? await query<{ project_name: string }>("SELECT project_name FROM agents WHERE id = $1", [agentId])
    : null;
  const project = agentRow?.rows[0]?.project_name || null;

  // 2. Normalize "from" to E.164
  const fromE164 = normalizeE164(input.from);
  if (!fromE164) {
    throw new AppError("Invalid E.164 phone number", 400, "INVALID_PHONE_NUMBER");
  }

  // 3. Find or create the lead (source 'inbound')
  const trained = await query<{
    crm_project_id: string | null;
    training_concept: string | null;
    training_welcome: string | null;
    training_agent_name: string | null;
    training_spec_json: Record<string, any> | null;
  }>(
    `SELECT crm_project_id, training_concept, training_welcome, training_agent_name, training_spec_json
     FROM phone_numbers WHERE id = $1`,
    [number.id]
  );
  const snapshot = trained.rows[0] || null;
  const crmProjectId = snapshot?.crm_project_id?.trim() || null;
  let resolvedConcept = snapshot?.training_concept?.trim() || null;
  let resolvedWelcome = snapshot?.training_welcome?.trim() || null;
  let resolvedAgentName = snapshot?.training_agent_name?.trim() || null;
  let resolvedSpecJson = snapshot?.training_spec_json || null;
  let resolvedCompanyName: string | null = null;
  let resolvedProjectName: string | null = (number.label || "").trim() || null;

  if (crmProjectId && !resolvedConcept) {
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
      const p = ptp.rows[0];
      resolvedConcept = p.concept?.trim() || null;
      resolvedWelcome = resolvedWelcome || p.welcome_message?.trim() || null;
      resolvedAgentName = resolvedAgentName || p.agent_name?.trim() || null;
      resolvedCompanyName = p.company_name?.trim() || null;
      resolvedProjectName = resolvedProjectName || p.project_name?.trim() || null;
      if (!resolvedSpecJson && p.training_spec_json) {
        resolvedSpecJson = p.training_spec_json;
      }
    }
  }

  const leadProjectLabel = resolvedProjectName || project;
  let leadId: string;
  const leadRes = await query<{ id: string }>(
    `SELECT id FROM leads WHERE tenant_id = $1 AND phone_e164 = $2 ORDER BY created_at DESC LIMIT 1`,
    [tenantId, fromE164]
  );
  if (leadRes.rows.length > 0) {
    leadId = leadRes.rows[0].id;
    if (crmProjectId || leadProjectLabel) {
      await query(
        `UPDATE leads
         SET crm_project_id = COALESCE($1, crm_project_id),
             project_interest = COALESCE($2, project_interest),
             updated_at = NOW()
         WHERE id = $3`,
        [crmProjectId, leadProjectLabel, leadId]
      );
    }
  } else {
    const newLead = await query<{ id: string }>(
      `INSERT INTO leads (tenant_id, name, name_telugu, phone_e164, project_interest, crm_project_id, source, status, attempts)
       VALUES ($1, $2, $3, $4, $5, $6, 'inbound', 'calling', 0)
       RETURNING id`,
      [tenantId, "Inbound Caller", "ఇన్‌బౌండ్ కాలర్", fromE164, leadProjectLabel, crmProjectId]
    );
    leadId = newLead.rows[0].id;
  }

  // Call row (re-used if the provider reconnects the same call)
  const existing = await query<{ id: string }>(
    `SELECT id FROM calls WHERE provider_call_id = $1 AND direction = 'inbound' LIMIT 1`,
    [input.call_sid]
  );
  let callId: string;
  if (existing.rows.length > 0) {
    callId = existing.rows[0].id;
  } else {
    const callRes = await query<{ id: string }>(
      `INSERT INTO calls (
         tenant_id, lead_id, agent_id, status, direction, provider_call_id, started_at, answered_at,
         training_concept, training_welcome, training_agent_name,
         crm_project_id, company_name, project_name, training_spec_json
       )
       VALUES ($1, $2, $3, 'answered', 'inbound', $4, NOW(), NOW(), $5, $6, $7, $8, $9, $10, $11::jsonb)
       RETURNING id`,
      [
        tenantId,
        leadId,
        agentId,
        input.call_sid,
        resolvedConcept,
        resolvedWelcome,
        resolvedAgentName,
        crmProjectId,
        resolvedCompanyName,
        resolvedProjectName,
        resolvedSpecJson ? JSON.stringify(resolvedSpecJson) : null,
      ]
    );
    callId = callRes.rows[0].id;
  }

  // 4. Consent log
  await query(
    `INSERT INTO consent_logs (tenant_id, lead_id, source, consent_text)
     VALUES ($1, $2, 'inbound_call', $3)`,
    [tenantId, leadId, `caller dialed inbound number ending ${last4(number.e164)}`]
  );
  await logEvent(callId, "stream_started", { direction: "inbound", stream_sid: input.stream_sid || null });

  // 5. DNC check
  if (await isNumberDnc(tenantId, fromE164)) {
    await query(
      `UPDATE calls SET status = 'completed', outcome = 'dnc', ended_at = NOW() WHERE id = $1`,
      [callId]
    );
    await query("UPDATE leads SET status = 'dnc' WHERE id = $1", [leadId]);
    await logEvent(callId, "inbound_rejected", { reason: "dnc" });
    return { action: "reject_dnc", direction: "inbound", call_id: callId, lead_id: leadId, is_dnc: true, context: null };
  }

  // 6. Concurrency (counts this call)
  const activeRes = await query<{ count: string }>(
    `SELECT COUNT(*) AS count FROM calls WHERE tenant_id = $1 AND id <> $2 AND status = ANY($3::text[])`,
    [tenantId, callId, ACTIVE_STATUSES]
  );
  const otherActive = parseInt(activeRes.rows[0]?.count || "0", 10);
  if (otherActive >= config.maxConcurrentCalls) {
    await query(
      `UPDATE calls SET status = 'completed', outcome = 'rejected_concurrency', ended_at = NOW() WHERE id = $1`,
      [callId]
    );
    await logEvent(callId, "inbound_rejected", {
      reason: "concurrency_full",
      active_calls: otherActive,
      max_concurrent_calls: config.maxConcurrentCalls,
    });
    return { action: "reject_busy", direction: "inbound", call_id: callId, lead_id: leadId, is_dnc: false, context: null };
  }

  const context = await getCallContext(callId);
  if (!context) {
    await query(
      `UPDATE calls SET status = 'completed', outcome = 'no_business_profile', ended_at = NOW() WHERE id = $1`,
      [callId]
    );
    await logEvent(callId, "inbound_rejected", { reason: "no_business_profile" });
    return { action: "reject_no_profile", direction: "inbound", call_id: callId, lead_id: leadId, is_dnc: false, context: null };
  }
  return { action: "accept", direction: "inbound", call_id: callId, lead_id: leadId, is_dnc: false, context };
}
