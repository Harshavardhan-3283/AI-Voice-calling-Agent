import { identityFromTraining, isPlatformBrand, spokenTrainingFacts } from "./spokenTraining.mjs";
import { addCustomerEnquiryAsData, separateCustomerEnquiry } from "./customerEnquiryPrompt";
import { query, withTransaction } from "../db/index";
import { AppError } from "../middleware/errorHandler";
import { addDncNumber } from "./dncService";
import { talkSeconds } from "./telephonyStatusService";
import { transliterateToTelugu } from "./transliterationService";
import { config } from "../config";
import { enqueueCallback, removeCallbackJob } from "../dialer/queue";
import { checkCallingWindow } from "../utils/callingWindow";
import { normalizeLanguageCode } from "../utils/language";
import {
  DEMO_AGENT,
  DEMO_TENANT,
  DEFAULT_GREETING_TEMPLATES,
  VENNELA_HEIGHTS_PROJECT_FACTS,
  buildProfileSystemPrompt,
  formatGreetingTemplates,
} from "../prompts/real_estate_prompt";
import {
  computeFactsHash,
  seedDemoBusinessProfile,
  StoredBusinessProfileVersion,
  StoredProfileProject,
} from "./businessProfileService";
import {
  buildDynamicBusinessSystemPrompt,
  buildDynamicGreetingTemplates,
} from "../prompts/dynamic_business_prompt";


export interface CallDetail {
  id: string;
  tenant_id: string;
  lead_id: string;
  agent_id: string | null;
  provider_call_id: string | null;
  direction?: string;
  status: string;
  started_at: string | null;
  answered_at: string | null;
  ended_at: string | null;
  duration_seconds: number;
  outcome: string | null;
  transcript_json: any;
  recording_url: string | null;
  cost_stt: string;
  cost_llm: string;
  cost_tts: string;
  cost_telephony: string;
  created_at: string;
  lead_name?: string;
  lead_phone?: string;
  agent_name?: string;
  events?: CallEvent[];
}

export interface CallEvent {
  id: string;
  call_id: string;
  type: string;
  payload_json: any;
  created_at: string;
}

const CALL_DETAIL_SELECT = `
  SELECT
    c.*,
    l.name AS lead_name,
    l.phone_e164 AS lead_phone,
    a.name AS agent_name
  FROM calls c
  LEFT JOIN leads l ON c.lead_id = l.id
  LEFT JOIN agents a ON c.agent_id = a.id
`;

async function requireCallSummary(callId: string): Promise<{ id: string; tenant_id: string; lead_id: string }> {
  const callRes = await query<{ id: string; tenant_id: string; lead_id: string }>(
    "SELECT id, tenant_id, lead_id FROM calls WHERE id = $1",
    [callId]
  );
  if (callRes.rows.length === 0) {
    throw new AppError("Call not found", 404, "CALL_NOT_FOUND");
  }
  return callRes.rows[0];
}

async function cancelScheduledCallbacks(
  runQuery: (text: string, params?: any[]) => Promise<{ rows: any[] }>,
  leadId: string,
  reason: string
): Promise<void> {
  const scheduledCbs = await runQuery(
    "SELECT id FROM callbacks WHERE lead_id = $1 AND status = 'scheduled'",
    [leadId]
  );
  for (const sc of scheduledCbs.rows) {
    await runQuery(
      "UPDATE callbacks SET status = 'cancelled', reason = $1 WHERE id = $2",
      [reason, sc.id]
    );
    await removeCallbackJob(sc.id);
  }
}

function buildCallContextPayload(
  row: any,
  leadName: string,
  fields: Pick<
    CallContext,
    "project" | "company_name" | "agent_name" | "system_prompt" | "project_facts" | "greeting_templates"
  > &
    Partial<
      Pick<
        CallContext,
        | "call_type"
        | "profile_version_id"
        | "profile_project_id"
        | "facts_hash"
        | "crm_project_id"
        | "training_spec"
        | "training_version"
      >
    >
): CallContext {
  return {
    call_id: row.call_id,
    tenant_id: row.tenant_id,
    lead_id: row.lead_id,
    lead_name: leadName,
    phone: row.phone,
    lead_source: row.lead_source,
    direction: row.direction || "outbound",
    voice: row.voice || "kavitha_te_conversation",
    language_mode: row.language_mode || "te-IN",
    visit_hours: {
      start: process.env.SITE_VISIT_START_HOUR || "06:00",
      end: process.env.SITE_VISIT_END_HOUR || "21:00",
    },
    channel: row.provider_call_id?.startsWith("browser_test_") ? "browser" : "telephony",
    ...fields,
  };
}

/**
 * Lists calls for a tenant with pagination and optional status filter.
 */
export async function listCalls(params: {
  tenantId: string;
  page?: number;
  limit?: number;
  status?: string;
  outcome?: string;
}): Promise<{ calls: CallDetail[]; total: number; page: number; limit: number }> {
  const page = Math.max(1, params.page || 1);
  const limit = Math.min(100, Math.max(1, params.limit || 20));
  const offset = (page - 1) * limit;

  const conditions: string[] = ["c.tenant_id = $1"];
  const values: any[] = [params.tenantId];

  if (params.status) {
    values.push(params.status);
    conditions.push(`c.status = $${values.length}`);
  }

  if (params.outcome) {
    values.push(params.outcome);
    conditions.push(`c.outcome = $${values.length}`);
  }

  const whereClause = conditions.join(" AND ");

  // Count total matching
  const countRes = await query<{ count: string }>(
    `SELECT COUNT(*) AS count FROM calls c WHERE ${whereClause}`,
    values
  );
  const total = parseInt(countRes.rows[0]?.count || "0", 10);

  // Fetch paginated calls with lead and agent info
  values.push(limit, offset);
  const callsRes = await query<CallDetail>(
    `
    ${CALL_DETAIL_SELECT}
    WHERE ${whereClause}
    ORDER BY c.created_at DESC
    LIMIT $${values.length - 1} OFFSET $${values.length}
    `,
    values
  );

  return {
    calls: callsRes.rows,
    total,
    page,
    limit,
  };
}

/**
 * Retrieves a single call by ID including lead, agent, and chronological call events.
 */
export async function getCallById(tenantId: string, callId: string): Promise<CallDetail> {
  const callRes = await query<CallDetail>(
    `
    ${CALL_DETAIL_SELECT}
    WHERE c.id = $1 AND c.tenant_id = $2
    `,
    [callId, tenantId]
  );

  if (callRes.rows.length === 0) {
    throw new AppError("Call not found", 404, "CALL_NOT_FOUND");
  }

  const call = callRes.rows[0];

  // Fetch events for this call
  const eventsRes = await query<CallEvent>(
    `
    SELECT id, call_id, type, payload_json, created_at
    FROM call_events
    WHERE call_id = $1
    ORDER BY created_at ASC
    `,
    [callId]
  );

  call.events = eventsRes.rows;
  return call;
}

/**
 * Records an internal call event (e.g. speech start, turn latency, end of speech).
 */
export async function logCallEvent(
  callId: string,
  type: string,
  payload: Record<string, any>
): Promise<CallEvent> {
  // Verify call exists
  const callCheck = await query<{ id: string }>("SELECT id FROM calls WHERE id = $1", [callId]);
  if (callCheck.rows.length === 0) {
    throw new AppError("Call not found", 404, "CALL_NOT_FOUND");
  }

  const res = await query<CallEvent>(
    `
    INSERT INTO call_events (call_id, type, payload_json)
    VALUES ($1, $2, $3)
    RETURNING *
    `,
    [callId, type, JSON.stringify(payload)]
  );

  return res.rows[0];
}

/**
 * Updates call outcome, transcript, metrics, and duration upon call completion.
 */
export async function updateCallOutcome(
  callId: string,
  data: {
    status?: string;
    outcome: string;
    duration_seconds?: number;
    transcript?: any;
    recording_url?: string;
    cost_stt?: number;
    cost_llm?: number;
    cost_tts?: number;
    cost_telephony?: number | null;
  }
): Promise<CallDetail> {
  const callRes = await query<{ id: string; tenant_id: string; lead_id: string; duration_seconds: number | null }>(
    "SELECT id, tenant_id, lead_id, duration_seconds FROM calls WHERE id = $1",
    [callId]
  );

  if (callRes.rows.length === 0) {
    throw new AppError("Call not found", 404, "CALL_NOT_FOUND");
  }

  const currentCall = callRes.rows[0];

  return withTransaction(async (client) => {
    const updatedRes = await client.query<CallDetail>(
      `
      UPDATE calls
      SET
        status = COALESCE($1, status),
        outcome = $2,
        duration_seconds = COALESCE($3, duration_seconds),
        transcript_json = COALESCE($4, transcript_json),
        recording_url = COALESCE($5, recording_url),
        cost_stt = COALESCE($6, cost_stt),
        cost_llm = COALESCE($7, cost_llm),
        cost_tts = COALESCE($8, cost_tts),
        -- the provider's billed value (status callback) wins over the agent's clock estimate
        cost_telephony = CASE
          WHEN EXISTS (SELECT 1 FROM call_events WHERE call_id = $10 AND type = 'call_telephony_summary')
            THEN cost_telephony
          ELSE COALESCE($9, cost_telephony)
        END,
        ended_at = COALESCE(ended_at, NOW())
      WHERE id = $10
      RETURNING *
      `,
      [
        data.status || "completed",
        data.outcome,
        talkSeconds(Number(currentCall.duration_seconds) || 0, data.duration_seconds || 0),
        data.transcript ? JSON.stringify(data.transcript) : null,
        data.recording_url || null,
        data.cost_stt || 0,
        data.cost_llm || 0,
        data.cost_tts || 0,
        data.cost_telephony !== undefined ? data.cost_telephony : null,
        callId,
      ]
    );

    // Update lead status based on outcome (attempts are incremented only at dial start)
    await client.query(
      `
      UPDATE leads
      SET status = $1
      WHERE id = $2
      `,
      [
        data.outcome === "dnc"
          ? "dnc"
          : data.outcome === "transfer_initiated"
            ? "transfer_accepted"
            : data.outcome === "transfer_failed"
              ? "transfer_failed"
              : "completed",
        currentCall.lead_id,
      ]
    );

    const outcomeData = data as any;
    if (
      outcomeData.profile !== undefined ||
      outcomeData.score !== undefined ||
      outcomeData.score_reasons !== undefined ||
      outcomeData.last_summary !== undefined ||
      outcomeData.summary !== undefined
    ) {
      await client.query(
        `
        UPDATE leads
        SET
          profile = COALESCE($1, profile),
          score = COALESCE($2, score),
          score_reasons = COALESCE($3, score_reasons),
          last_summary = COALESCE($4, last_summary),
          updated_at = NOW()
        WHERE id = $5
        `,
        [
          outcomeData.profile ? JSON.stringify(outcomeData.profile) : null,
          outcomeData.score || null,
          outcomeData.score_reasons ? JSON.stringify(outcomeData.score_reasons) : null,
          outcomeData.last_summary || outcomeData.summary || null,
          currentCall.lead_id,
        ]
      );
    }

    // If caller requested DNC, automatically register their phone in DNC numbers
    if (data.outcome.toLowerCase().includes("dnc")) {
      const leadPhoneRes = await client.query<{ phone_e164: string }>(
        "SELECT phone_e164 FROM leads WHERE id = $1",
        [currentCall.lead_id]
      );
      if (leadPhoneRes.rows.length > 0) {
        await addDncNumber(
          currentCall.tenant_id,
          leadPhoneRes.rows[0].phone_e164,
          "Caller opted out during voice call"
        );
      }
    }

    // R8: Cancel scheduled callbacks when lead is added to DNC or marked not interested
    const outcomeLower = data.outcome.toLowerCase();
    if (outcomeLower.includes("dnc") || outcomeLower.includes("not_interested") || outcomeLower.includes("lost")) {
      await cancelScheduledCallbacks(
        (sql, params) => client.query(sql, params),
        currentCall.lead_id,
        outcomeLower.includes("dnc") ? "lead_added_to_dnc" : "lead_not_interested"
      );
    }

    // If this call was a callback call and outcome is completed, mark callback as 'done'
    if (data.status === "completed" || outcomeLower.includes("booked") || outcomeLower.includes("completed")) {
      await client.query(
        // Only the callback this call was placed for ('dialing'); a callback this call just
        // requested is 'scheduled' with call_id = this call and must stay scheduled.
        "UPDATE callbacks SET status = 'done' WHERE call_id = $1 AND status = 'dialing'",
        [callId]
      );
    }

    return updatedRes.rows[0];
  });
}

/**
 * Updates lead profile, score, and summary by call id.
 */
export async function updateCallLeadProfile(
  callId: string,
  data: {
    profile?: Record<string, any>;
    score?: string;
    score_reasons?: any;
    last_summary?: string;
    summary?: string;
  }
): Promise<any> {
  const call = await requireCallSummary(callId);
  return updateLeadProfile(call.lead_id, data);
}

/**
 * Updates lead profile, score, and summary by lead id.
 */
export async function updateLeadProfile(
  leadId: string,
  data: {
    profile?: Record<string, any>;
    score?: string;
    score_reasons?: any;
    last_summary?: string;
    summary?: string;
  }
): Promise<any> {
  const summaryText = data.last_summary || data.summary || null;
  const res = await query(
    `
    UPDATE leads
    SET
      profile = COALESCE($1, profile),
      score = COALESCE($2, score),
      score_reasons = COALESCE($3, score_reasons),
      last_summary = COALESCE($4, last_summary),
      updated_at = NOW()
    WHERE id = $5
    RETURNING id, name, phone_e164, status, profile, score, score_reasons, last_summary, updated_at
    `,
    [
      data.profile ? JSON.stringify(data.profile) : null,
      data.score || null,
      data.score_reasons ? JSON.stringify(data.score_reasons) : null,
      summaryText,
      leadId,
    ]
  );

  if (res.rows.length === 0) {
    throw new AppError("Lead not found", 404, "LEAD_NOT_FOUND");
  }
  return res.rows[0];
}

/**
 * Retrieves lead profile, score, and summary by lead id.
 */
export async function getLeadProfile(leadId: string): Promise<any> {
  const res = await query(
    `
    SELECT id, name, phone_e164, status, profile, score, score_reasons, last_summary, updated_at
    FROM leads
    WHERE id = $1
    `,
    [leadId]
  );

  if (res.rows.length === 0) {
    throw new AppError("Lead not found", 404, "LEAD_NOT_FOUND");
  }
  return res.rows[0];
}

/**
 * Retrieves lead profile, score, and summary by call id.
 */
export async function getLeadProfileByCallId(callId: string): Promise<any> {
  const call = await requireCallSummary(callId);
  return getLeadProfile(call.lead_id);
}

/**
 * Updates call status (e.g. to 'answered' when agent joins).
 */
export async function updateCallStatus(callId: string, status: string): Promise<CallDetail> {
  const isAnswered = status === "answered";
  const res = await query<CallDetail>(
    `
    UPDATE calls
    SET
      status = $1,
      answered_at = CASE WHEN $2 = true THEN COALESCE(answered_at, NOW()) ELSE answered_at END
    WHERE id = $3
    RETURNING *
    `,
    [status, isAnswered, callId]
  );

  if (res.rows.length === 0) {
    throw new AppError("Call not found", 404, "CALL_NOT_FOUND");
  }

  return res.rows[0];
}

export interface CallContext {
  call_id: string;
  tenant_id?: string;
  lead_id: string;
  lead_name: string;
  phone: string;
  lead_source: string;
  call_type?: string;
  direction?: string;
  project: string;
  company_name: string;
  agent_name: string;
  voice: string;
  language_mode: string;
  system_prompt: string;
  project_facts: string;
  greeting_templates: Record<string, string>;
  visit_hours: { start: string; end: string };
  channel?: string;
  crm_project_id?: string | null;
  training_spec?: Record<string, any> | null;
  training_version?: number | string | null;
  profile_version_id?: string;
  profile_project_id?: string;
  facts_hash?: string;
}

/**
 * Returns everything the voice agent needs for one call:
 * lead name, lead source, project, company name, agent name, voice, language_mode,
 * system_prompt, project_facts, greeting_templates, and frozen context snapshot.
 * Returns null if the tenant has no active business profile.
 */
export async function getCallContext(callId: string): Promise<CallContext | null> {
  const res = await query<any>(
    `
    SELECT
      c.id AS call_id,
      c.tenant_id,
      c.status,
      c.direction,
      c.call_type,
      c.source,
      c.provider_call_id,
      c.profile_version_id,
      c.profile_project_id,
      c.facts_hash,
      l.id AS lead_id,
      l.name AS lead_name,
      l.name_telugu,
      l.phone_e164 AS phone,
      l.crm_project_id,
      CASE WHEN cb.id IS NOT NULL THEN 'callback' ELSE COALESCE(l.source, 'website') END AS lead_source,
      COALESCE(a.name, 'మాయ') AS agent_name,
      CASE WHEN a.voice IN ('bulbul-v3', 'bulbul:v3', 'bulbul', 'bulbul:v4', 'bulbul:v4-flash') THEN 'kavitha_te_conversation' ELSE COALESCE(a.voice, 'kavitha_te_conversation') END AS voice,
      COALESCE(c.language_mode, l.preferred_language, a.language_mode, 'te-IN') AS language_mode,
      a.system_prompt,
      a.greeting_templates,
      a.id AS agent_id,
      a.project_facts,
      a.company_name AS agent_company_name,
      a.project_name AS agent_project_name,
      l.project_interest,
      c.training_concept,
      c.training_welcome,
      c.training_agent_name,
      c.crm_project_id AS call_crm_project_id,
      c.company_name AS call_company_name,
      c.project_name AS call_project_name,
      c.training_spec_json AS call_training_spec_json
    FROM calls c
    JOIN leads l ON c.lead_id = l.id
    LEFT JOIN agents a ON a.id = COALESCE(c.agent_id, (SELECT id FROM agents WHERE tenant_id = c.tenant_id ORDER BY created_at ASC LIMIT 1))
    LEFT JOIN callbacks cb ON cb.call_id = c.id
    WHERE c.id = $1
    `,
    [callId]
  );

  if (res.rows.length === 0) {
    throw new AppError("Call not found", 404, "CALL_NOT_FOUND");
  }

  const row = res.rows[0];
  // The CRM may send a label ("English", "Telugu (తెలుగు)"); prompts, greetings and the worker need a code.
  row.language_mode = normalizeLanguageCode(row.language_mode);

  // For browser test calls, when agent joins, transition queued or ringing call to 'answered'.
  // Telephony calls transition to 'answered' only when the stream actually connects (streamStartService).
  if (row.source === "browser_test" && (row.status === "queued" || row.status === "ringing")) {
    await query(
      "UPDATE calls SET status = 'answered', answered_at = COALESCE(answered_at, NOW()) WHERE id = $1",
      [callId]
    );
  }

  // Transliterate English name to Telugu script only for Telugu calls
  let leadNameTelugu = row.name_telugu;
  const isTeluguCall = !row.language_mode || row.language_mode === "te-IN";
  if (!leadNameTelugu && row.lead_name && isTeluguCall) {
    leadNameTelugu = await transliterateToTelugu(row.lead_name);
    if (leadNameTelugu) {
      await query("UPDATE leads SET name_telugu = $1 WHERE id = $2", [leadNameTelugu, row.lead_id]);
    }
  }

  // Resolve per-project training profile first when call or lead has a concrete crm_project_id
  const effectiveCrmProjectId =
    (row.call_crm_project_id || "").trim() || (row.crm_project_id || "").trim() || null;
  let effectiveTrainingConcept = row.training_concept;
  let effectiveTrainingWelcome = row.training_welcome;
  let effectiveTrainingAgentName = row.training_agent_name;
  let callCompanyName = (row.call_company_name || "").trim();
  let callProjectName = (row.call_project_name || "").trim();
  let trainingSpec =
    row.call_training_spec_json && typeof row.call_training_spec_json === "object"
      ? row.call_training_spec_json
      : null;

  if (effectiveCrmProjectId && !String(effectiveTrainingConcept || "").trim()) {
    const ptpRes = await query<{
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
      [row.tenant_id, effectiveCrmProjectId]
    );
    if (ptpRes.rows.length > 0) {
      const ptp = ptpRes.rows[0];
      effectiveTrainingConcept = ptp.concept;
      effectiveTrainingWelcome = effectiveTrainingWelcome || ptp.welcome_message;
      effectiveTrainingAgentName = effectiveTrainingAgentName || ptp.agent_name;
      callCompanyName = callCompanyName || (ptp.company_name || "").trim();
      callProjectName = callProjectName || (ptp.project_name || "").trim();
      if (!trainingSpec && ptp.training_spec_json) {
        trainingSpec = ptp.training_spec_json;
      }
    }
  }

  // This call's Training Room snapshot wins over the shared agent row, so two projects
  // dialed at the same time do not speak each other's concept.
  // Also prevent a project-scoped call missing its own concept from reading another project's shared agents row.
  const { trainingConcept, customerEnquiry } = separateCustomerEnquiry(effectiveTrainingConcept);
  const allowSharedAgentFacts = !effectiveCrmProjectId || effectiveCrmProjectId === "default";
  const spoken = spokenTrainingFacts(
    trainingConcept,
    allowSharedAgentFacts ? row.project_facts : null,
    VENNELA_HEIGHTS_PROJECT_FACTS
  );
  const hasCustomTrainingConcept = Boolean(spoken);

  // Determine effective call_type (form_submission vs manual_entry vs bulk_call vs callback vs inbound)
  const rawSource = String(row.lead_source || "").toLowerCase();
  const rawDirection = String(row.direction || "outbound").toLowerCase();
  const callType: string =
    (row.call_type || "").trim().toLowerCase() ||
    (rawDirection === "inbound" || rawSource === "inbound"
      ? "inbound"
      : rawSource.includes("callback")
        ? "callback"
        : rawSource.includes("bulk") || rawSource.includes("excel") || rawSource.includes("csv")
          ? "bulk_call"
          : rawSource.includes("manual") || rawSource.includes("dialer")
            ? "manual_entry"
            : "form_submission");

  if (hasCustomTrainingConcept) {
    const facts = spoken?.facts || "";
    const fromTraining = identityFromTraining(facts);
    const explicitCallCompany = isPlatformBrand(callCompanyName) ? "" : callCompanyName;
    const explicitCallProject = isPlatformBrand(callProjectName) ? "" : callProjectName;
    const storedCompany =
      allowSharedAgentFacts && !isPlatformBrand(row.agent_company_name)
        ? String(row.agent_company_name || "").trim()
        : "";
    const storedProject = allowSharedAgentFacts
      ? [row.project_interest, row.agent_project_name]
          .map((value) => String(value || "").trim())
          .find((value) => value && !isPlatformBrand(value)) || ""
      : "";
    const companyName = explicitCallCompany || fromTraining.company || storedCompany;
    if (!companyName) {
      return null;
    }
    const projectName = explicitCallProject || fromTraining.project || storedProject || companyName;
    const agentName = (effectiveTrainingAgentName || "").trim() || row.agent_name || "మాయ";
    const factsHash = row.facts_hash || computeFactsHash(facts);
    const bookingEnabled =
      typeof trainingSpec?.appointment_booking_enabled === "boolean"
        ? trainingSpec.appointment_booking_enabled
        : !/Appointment Booking\s+Disabled/i.test(facts);
    const callbackEnabled =
      typeof trainingSpec?.callback_scheduling_enabled === "boolean"
        ? trainingSpec.callback_scheduling_enabled
        : !/Callback Scheduling\s+Disabled/i.test(facts);

    const systemPrompt = buildDynamicBusinessSystemPrompt({
      companyName,
      agentName,
      concept: facts,
      languageMode: row.language_mode,
      callType,
      appointmentBookingEnabled: bookingEnabled,
      callbackSchedulingEnabled: callbackEnabled,
      industryVertical: trainingSpec?.industry,
    });

    const rawTemplates = buildDynamicGreetingTemplates(row.language_mode);

    const greetingTemplates = formatGreetingTemplates(rawTemplates, companyName, projectName, agentName);
    const welcome = (effectiveTrainingWelcome || "").trim();
    if (welcome) greetingTemplates.training_welcome = welcome;

    return buildCallContextPayload(row, isTeluguCall ? (leadNameTelugu || row.lead_name) : row.lead_name, {
      call_type: callType,
      project: projectName,
      company_name: companyName,
      agent_name: agentName,
      system_prompt: addCustomerEnquiryAsData(systemPrompt, customerEnquiry),
      project_facts: facts,
      greeting_templates: greetingTemplates,
      crm_project_id: effectiveCrmProjectId,
      training_spec: trainingSpec,
      training_version: trainingSpec?.training_version ?? null,
      facts_hash: factsHash,
    });
  }

  // 1. Business Profile Resolution & Snapshot Freezing
  let version: StoredBusinessProfileVersion | null = null;
  let selectedProject: StoredProfileProject | null = null;
  let factsHash: string = row.facts_hash || "";

  if (row.profile_version_id && row.profile_project_id) {
    // Call context already frozen
    const verRes = await query<StoredBusinessProfileVersion>(
      "SELECT * FROM business_profile_versions WHERE id = $1",
      [row.profile_version_id]
    );
    if (verRes.rows.length > 0) {
      version = verRes.rows[0];
    }
    const projRes = await query<StoredProfileProject>(
      "SELECT * FROM profile_projects WHERE id = $1",
      [row.profile_project_id]
    );
    if (projRes.rows.length > 0) {
      selectedProject = projRes.rows[0];
    }
  }

  if (!version || !selectedProject) {
    // Context not yet frozen: read tenant's active profile version
    let activeVerRes = await query<{ active_profile_version_id: string | null }>(
      "SELECT active_profile_version_id FROM tenants WHERE id = $1",
      [row.tenant_id]
    );

    let activeVersionId = activeVerRes.rows[0]?.active_profile_version_id;

    // If demo tenant and no profile version active, auto-seed demo profile
    if (!activeVersionId && row.tenant_id === DEMO_TENANT.id) {
      await seedDemoBusinessProfile();
      activeVerRes = await query<{ active_profile_version_id: string | null }>(
        "SELECT active_profile_version_id FROM tenants WHERE id = $1",
        [row.tenant_id]
      );
      activeVersionId = activeVerRes.rows[0]?.active_profile_version_id;
    }

    if (activeVersionId) {
      const verRes = await query<StoredBusinessProfileVersion>(
        "SELECT * FROM business_profile_versions WHERE id = $1",
        [activeVersionId]
      );
      if (verRes.rows.length > 0) {
        version = verRes.rows[0];
        const projRes = await query<StoredProfileProject>(
          "SELECT * FROM profile_projects WHERE version_id = $1 ORDER BY is_default DESC, name_en ASC",
          [version.id]
        );
        const projects = projRes.rows;

        if (projects.length > 0) {
          // Select project strictly when effectiveCrmProjectId is set; fail closed on missing or foreign project IDs
          // rather than falling back to another project or organization default.
          if (effectiveCrmProjectId) {
            selectedProject = projects.find((p) => p.crm_project_id === effectiveCrmProjectId) || null;
          } else {
            // Tenant-wide call with no project ID: load ONLY an explicit default project (fail closed if none)
            selectedProject = projects.find((p) => p.is_default) || null;
          }

          if (selectedProject) {
            factsHash = computeFactsHash(selectedProject.facts_te);

            // Freeze call snapshot in DB
            await query(
              "UPDATE calls SET profile_version_id = $1, profile_project_id = $2, facts_hash = $3 WHERE id = $4",
              [version.id, selectedProject.id, factsHash, callId]
            );
          }
        }
      }
    }
  }

  // If no active business profile exists for this tenant / project
  if (!version || !selectedProject) {
    // Allow legacy tenant-level agents.project_facts only when no project_id was requested
    // and facts are not the stock demo text (unless this is DEMO_TENANT).
    if (
      allowSharedAgentFacts &&
      row.project_facts &&
      row.project_facts.trim() &&
      (row.tenant_id === DEMO_TENANT.id || row.project_facts.trim() !== VENNELA_HEIGHTS_PROJECT_FACTS)
    ) {
      const legacyCompany =
        row.tenant_id === DEMO_TENANT.id
          ? row.agent_company_name || "ఆరుణ్య డెవలపర్స్"
          : (row.agent_company_name || "").trim();
      const legacyProject =
        row.tenant_id === DEMO_TENANT.id
          ? row.agent_project_name || "వెన్నెల హైట్స్"
          : (row.agent_project_name || "").trim() || legacyCompany;
      if (!legacyCompany) {
        return null;
      }
      return buildCallContextPayload(row, leadNameTelugu || row.lead_name, {
        call_type: callType,
        project: legacyProject,
        company_name: legacyCompany,
        agent_name: row.agent_name || "మాయ",
        system_prompt: addCustomerEnquiryAsData(
          row.system_prompt ||
            buildDynamicBusinessSystemPrompt({
              companyName: legacyCompany,
              agentName: row.agent_name || "మాయ",
              concept: row.project_facts,
              languageMode: row.language_mode,
              callType,
            }),
          customerEnquiry
        ),
        project_facts: row.project_facts,
        greeting_templates: row.greeting_templates || DEFAULT_GREETING_TEMPLATES,
      });
    }
    // Organization or project has no active profile version (fail closed)
    return null;
  }

  const companyNameTe =
    version.company_name_te ||
    (row.tenant_id === DEMO_TENANT.id ? "ఆరుణ్య డెవలపర్స్" : "");
  const projectNameTe =
    selectedProject.name_te ||
    (row.tenant_id === DEMO_TENANT.id ? "వెన్నెల హైట్స్" : companyNameTe);
  if (!companyNameTe) {
    return null;
  }
  const agentName = version.agent_name || row.agent_name || "మాయ";
  const factsTe = selectedProject.facts_te;

  const systemPrompt = buildProfileSystemPrompt({
    companyNameTe,
    projectNameTe,
    agentName,
    callGoal: version.call_goal,
    qualifyingQuestionsTe: version.qualifying_questions_te,
    neverSayTe: version.never_say_te,
    visitHoursTe: version.visit_hours_te,
    shareContact: version.share_contact,
    contactTe: version.contact_te,
  });

  let greetingTemplates =
    row.greeting_templates && typeof row.greeting_templates === "object" && Object.keys(row.greeting_templates).length > 0
      ? row.greeting_templates
      : DEFAULT_GREETING_TEMPLATES;

  if (!greetingTemplates.callback) {
    greetingTemplates = { ...greetingTemplates, callback: DEFAULT_GREETING_TEMPLATES.callback };
  }

  return buildCallContextPayload(row, isTeluguCall ? (leadNameTelugu || row.lead_name) : row.lead_name, {
    call_type: callType,
    project: projectNameTe,
    company_name: companyNameTe,
    agent_name: agentName,
    system_prompt: addCustomerEnquiryAsData(systemPrompt, customerEnquiry),
    project_facts: factsTe,
    greeting_templates: greetingTemplates,
    profile_version_id: version.id,
    profile_project_id: selectedProject.id,
    facts_hash: factsHash,
  });
}

/**
 * Records a tool action (site_visit_booked, site_visit_updated, callback_requested, not_interested, dnc_requested)
 * as a call_event and updates the lead status.
 * If dnc_requested, also adds the number to dnc_numbers immediately.
 */
export async function recordCallAction(
  callId: string,
  action: string,
  payload: Record<string, any>
): Promise<{ success: boolean; action: string; event: CallEvent }> {
  const callMetaRes = await query<{
    id: string;
    tenant_id: string;
    lead_id: string;
    training_spec_json: Record<string, any> | null;
  }>(
    "SELECT id, tenant_id, lead_id, training_spec_json FROM calls WHERE id = $1",
    [callId]
  );
  if (callMetaRes.rows.length === 0) {
    throw new AppError("Call not found", 404, "CALL_NOT_FOUND");
  }
  const { tenant_id, lead_id, training_spec_json: trainingSpec } = callMetaRes.rows[0];

  // Server-side tool authorization check against frozen per-call Training Room policy
  const isBookingAction =
    action === "site_visit_booked" ||
    action === "site_visit_updated" ||
    action === "appointment_booked" ||
    action === "appointment_updated";
  if (isBookingAction && trainingSpec && trainingSpec.appointment_booking_enabled === false) {
    throw new AppError(
      "Appointment booking is disabled for this project.",
      403,
      "TOOL_NOT_ALLOWED"
    );
  }
  if (action === "callback_requested" && trainingSpec && trainingSpec.callback_scheduling_enabled === false) {
    throw new AppError(
      "Callback scheduling is disabled for this project.",
      403,
      "TOOL_NOT_ALLOWED"
    );
  }

  // 1. Log the call event
  const event = await logCallEvent(callId, action, payload);

  // 2. Update lead status based on the action
  let leadStatus: string | null = "contacted";
  if (
    action === "site_visit_booked" ||
    action === "site_visit_updated" ||
    action === "appointment_booked" ||
    action === "appointment_updated"
  ) {
    leadStatus = "converted";
  } else if (action === "transfer_accepted") {
    leadStatus = "transfer_accepted";
  } else if (action === "transfer_completed") {
    leadStatus = "transferred";
  } else if (action === "transfer_requested") {
    leadStatus = "transfer_requested";
  } else if (action === "callback_requested") {
    leadStatus = "callback_requested";

    const requestedForStr = payload.requested_for || payload.datetime;
    if (!requestedForStr) {
      throw new AppError("requested_for datetime is required for callback", 400, "INVALID_CALLBACK_DATETIME");
    }

    const requestedForDate = new Date(requestedForStr);
    if (isNaN(requestedForDate.getTime())) {
      throw new AppError("Invalid requested_for datetime", 400, "INVALID_CALLBACK_DATETIME");
    }

    // Window Check (09:00 - 21:00 Asia/Kolkata) (R3); off with ENFORCE_CALLING_HOURS=false
    const windowCheck = checkCallingWindow(requestedForDate, config.callWindowStart, config.callWindowEnd);
    if (!windowCheck.isInside) {
      throw new AppError(
        "Callback time must be within calling window (09:00 to 21:00 Asia/Kolkata)",
        400,
        "OUTSIDE_CALLING_HOURS_WINDOW"
      );
    }

    // Active Callbacks Check (R4):
    // Allow at most 2 active callbacks per lead. A new request replaces the earlier scheduled one.
    const activeRes = await query<{ id: string; status: string }>(
      "SELECT id, status FROM callbacks WHERE lead_id = $1 AND status IN ('scheduled', 'dialing')",
      [lead_id]
    );

    // Cancel earlier scheduled callback(s) (R4, 9.5)
    for (const cb of activeRes.rows) {
      if (cb.status === "scheduled") {
        await query(
          "UPDATE callbacks SET status = 'cancelled', reason = 'replaced_by_new_request' WHERE id = $1",
          [cb.id]
        );
        await removeCallbackJob(cb.id);
      }
    }

    // Re-check count of non-scheduled active callbacks (e.g. dialing)
    const remainingActive = activeRes.rows.filter((cb) => cb.status !== "scheduled");
    if (remainingActive.length >= 2) {
      throw new AppError("Maximum 2 active callbacks allowed per lead", 400, "MAX_ACTIVE_CALLBACKS_REACHED");
    }

    // Insert new callback (R1)
    const cbInsertRes = await query<{ id: string; requested_for: string }>(
      `INSERT INTO callbacks (lead_id, call_id, requested_for, status, attempts, created_at)
       VALUES ($1, $2, $3, 'scheduled', 0, NOW())
       RETURNING id, requested_for`,
      [lead_id, callId, requestedForDate.toISOString()]
    );
    const newCallback = cbInsertRes.rows[0];

    // Create a delayed BullMQ job at requested_for with job id callback:<id> (R5)
    const delayMs = Math.max(0, requestedForDate.getTime() - Date.now());
    await enqueueCallback(newCallback.id, lead_id, tenant_id, {
      delayMs,
    });
  } else if (action === "not_interested") {
    leadStatus = "lost";
    // R8: Cancel scheduled callbacks when lead is marked not interested
    await cancelScheduledCallbacks(query, lead_id, "lead_not_interested");
  } else if (action === "dnc_requested") {
    leadStatus = "dnc";
    // R8: Cancel scheduled callbacks when lead is added to DNC
    await cancelScheduledCallbacks(query, lead_id, "lead_added_to_dnc");
  } else if (action === "whatsapp_requested") {
    leadStatus = null;
  }

  if (leadStatus !== null) {
    await query(`UPDATE leads SET status = $1 WHERE id = $2`, [leadStatus, lead_id]);
  }

  // 3. If DNC requested, add number immediately to dnc_numbers table
  if (action === "dnc_requested") {
    const leadPhoneRes = await query<{ phone_e164: string }>(
      "SELECT phone_e164 FROM leads WHERE id = $1",
      [lead_id]
    );
    if (leadPhoneRes.rows.length > 0) {
      await addDncNumber(
        tenant_id,
        leadPhoneRes.rows[0].phone_e164,
        payload.reason || "Caller requested DNC via voice agent action"
      );
    }
  }

  return { success: true, action, event };
}

/**
 * Creates a test lead + call row for a browser test and returns the call id
 * and a LiveKit room name with the call id in the room metadata.
 * Disabled when NODE_ENV === 'production'.
 */
export async function createTestCall(input: {
  lead_name?: string;
  name?: string;
  phone?: string;
  project_interest?: string;
  project?: string;
  source?: string;
}): Promise<{
  call_id: string;
  room_name: string;
  livekit_url: string;
  access_token: string;
}> {
  if (config.isProduction) {
    throw new AppError(
      "Test calls are disabled in production environment",
      403,
      "FORBIDDEN_IN_PRODUCTION"
    );
  }

  // 1. Create a test lead (respect lead_name or name)
  const testPhone = input.phone || "+919999999999";
  const rawName = input.lead_name || input.name || "Suresh Reddy";
  const testNameTelugu = await transliterateToTelugu(rawName);
  const testProject = input.project_interest || input.project || "వెన్నెల హైట్స్";
  const testSource = input.source || "website";

  const leadRes = await query<{ id: string }>(
    `
    INSERT INTO leads (tenant_id, name, name_telugu, phone_e164, project_interest, source, status, attempts)
    VALUES ($1, $2, $3, $4, $5, $6, 'calling', 1)
    RETURNING id
    `,
    [config.defaultTenantId, rawName, testNameTelugu, testPhone, testProject, testSource]
  );
  const leadId = leadRes.rows[0].id;

  // 2. Create a test call row
  const callRes = await query<{ id: string }>(
    `
    INSERT INTO calls (tenant_id, lead_id, agent_id, status, provider_call_id, started_at)
    VALUES ($1, $2, $3, 'queued', $4, NOW())
    RETURNING id
    `,
    [config.defaultTenantId, leadId, DEMO_AGENT.id, `browser_test_${Date.now()}`]
  );
  const callId = callRes.rows[0].id;

  const roomName = `room-${callId}`;
  let accessToken = "";

  // 3. Create LiveKit room with metadata containing call_id
  if (config.livekitUrl && config.livekitApiKey && config.livekitApiSecret) {
    try {
      const { RoomServiceClient, AccessToken } = await import("livekit-server-sdk");
      const roomService = new RoomServiceClient(
        config.livekitUrl,
        config.livekitApiKey,
        config.livekitApiSecret
      );

      await roomService.createRoom({
        name: roomName,
        emptyTimeout: 300,
        metadata: JSON.stringify({ call_id: callId }),
      });

      const at = new AccessToken(config.livekitApiKey, config.livekitApiSecret, {
        identity: `browser-user-${Date.now()}`,
      });
      at.addGrant({ roomJoin: true, room: roomName, canPublish: true, canSubscribe: true });
      accessToken = await at.toJwt();
    } catch (err: any) {
      console.warn("[Test Call] LiveKit roomService createRoom warning:", err.message);
    }
  }

  return {
    call_id: callId,
    room_name: roomName,
    livekit_url: config.livekitUrl,
    access_token: accessToken,
  };
}

export interface CallbackItem {
  id: string;
  lead_id: string;
  call_id: string | null;
  requested_for: string;
  status: string;
  attempts: number;
  reason: string | null;
  created_at: string;
  lead_name?: string;
  lead_phone?: string;
}

/**
 * Lists callbacks with optional filtering by status and date.
 * R10: Add GET /callbacks (list, filter by status and date) behind the existing internal token.
 */
export async function listCallbacks(filter: {
  status?: string;
  date?: string;
}): Promise<CallbackItem[]> {
  const params: any[] = [];
  let whereClauses = "WHERE 1=1";

  if (filter.status) {
    params.push(filter.status);
    whereClauses += ` AND cb.status = $${params.length}`;
  }

  if (filter.date) {
    params.push(filter.date);
    whereClauses += ` AND TO_CHAR(cb.requested_for AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD') = $${params.length}`;
  }

  const res = await query<CallbackItem>(
    `
    SELECT
      cb.id,
      cb.lead_id,
      cb.call_id,
      cb.requested_for,
      cb.status,
      cb.attempts,
      cb.reason,
      cb.created_at,
      l.name AS lead_name,
      l.phone_e164 AS lead_phone
    FROM callbacks cb
    JOIN leads l ON cb.lead_id = l.id
    ${whereClauses}
    ORDER BY cb.requested_for ASC
    `,
    params
  );

  return res.rows;
}
