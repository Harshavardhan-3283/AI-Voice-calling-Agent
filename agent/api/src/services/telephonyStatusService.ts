import { query, withTransaction } from "../db/index";
import { checkCallingWindow } from "../utils/callingWindow";
import { enqueueDialLead, enqueueCallback } from "../dialer/queue";
import { config } from "../config";
import { CALL_STATUSES } from "../types/call";
import { last4 } from "../utils/phone";
import { isUuid } from "../utils/http";
import { enqueueCrmEvent, deliverPendingCrmEvents } from "./crmOutboxService";
import { getPlayableRecording } from "./callRecordService";

function scheduleTwoHourRetry(): { nextAttemptAt: Date; delayMs: number } {
  const twoHoursLater = new Date(Date.now() + 2 * 60 * 60 * 1000);
  const windowCheck = checkCallingWindow(twoHoursLater, config.callWindowStart, config.callWindowEnd);
  const nextAttemptAt = windowCheck.isInside ? twoHoursLater : windowCheck.nextWindowStart;
  return {
    nextAttemptAt,
    delayMs: Math.max(0, nextAttemptAt.getTime() - Date.now()),
  };
}

export interface NormalizedTelephonyStatus {
  provider_call_id: string;
  custom_field?: string;
  status: (typeof CALL_STATUSES)[number] | "unknown";
  raw_status: string;
  duration_seconds?: number;
  recording_url?: string;
  raw: any;
}

const TERMINAL_STATUSES = ["completed", "failed", "busy", "no-answer"];
const NON_TERMINAL_RANK: Record<string, number> = { queued: 0, unknown: 0, ringing: 1, answered: 2 };

/** True when a non-terminal status arrives after a later one (e.g. 'ringing' after 'answered'). */
export function isEarlierNonTerminalStatus(current: string | undefined, next: string): boolean {
  return Boolean(current) && current! in NON_TERMINAL_RANK && next in NON_TERMINAL_RANK
    ? NON_TERMINAL_RANK[next] < NON_TERMINAL_RANK[current!]
    : false;
}

/** The seconds the line was open. A later bill often rounds that up to the next minute. */
export function talkSeconds(current: number, incoming: number): number {
  const cur = Math.max(0, Math.trunc(Number(current) || 0));
  const inc = Math.max(0, Math.trunc(Number(incoming) || 0));
  if (inc <= 0) return cur;
  if (cur <= 0) return inc;
  const ceil60 = (n: number) => Math.ceil(n / 60) * 60;
  if (inc % 60 === 0 && inc === ceil60(cur) && inc > cur) return cur;
  if (cur % 60 === 0 && cur === ceil60(inc) && cur > inc) return inc;
  return Math.min(cur, inc);
}

export function isTerminalStatus(status: string | undefined): boolean {
  return Boolean(status) && TERMINAL_STATUSES.includes(status!);
}
const PHONE_FIELDS = ["From", "To", "from", "to"];

/** Copy of a provider payload with phone numbers reduced to their last 4 digits. */
export function redactPhoneFields(body: any): any {
  if (!body || typeof body !== "object") return body;
  const copy: Record<string, any> = { ...body };
  for (const key of PHONE_FIELDS) {
    if (typeof copy[key] === "string") {
      copy[key] = last4(copy[key]);
    }
  }
  delete copy.secret;
  return copy;
}

/**
 * Normalizes provider status callbacks and internal webhook payloads into one structure.
 *
 * Field names: CallSid, Status, RecordingUrl, Duration and similar (MockProvider and the
 * sweeper post these; Vobiz callbacks are mapped in routes/vobiz.ts).
 */
export function normalizeTelephonyPayload(body: any): NormalizedTelephonyStatus {
  const customField =
    body?.CustomField !== undefined && body?.CustomField !== null ? String(body.CustomField) : undefined;
  const providerCallId =
    body?.provider_call_id || body?.CallSid || body?.call_sid || body?.CallUUID || customField || "";

  const rawStatus = (body?.status || body?.Status || body?.CallStatus || "").toString().toLowerCase().trim();
  let status: (typeof CALL_STATUSES)[number] | "unknown";

  switch (rawStatus) {
    // in-progress is an active answered call, NOT ringing.
    case "in-progress":
    case "in_progress":
    case "answered":
      status = "answered";
      break;
    case "ringing":
      status = "ringing";
      break;
    case "completed":
      status = "completed";
      break;
    case "busy":
      status = "busy";
      break;
    case "no-answer":
    case "no_answer":
    case "noanswer":
    case "timeout":
      status = "no-answer";
      break;
    case "failed":
    case "canceled":
    case "cancelled":
      status = "failed";
      break;
    case "queued":
      status = "queued";
      break;
    default:
      if (CALL_STATUSES.includes(rawStatus as any)) {
        status = rawStatus as any;
      } else {
        status = "unknown";
      }
  }

  const pick = (...vals: any[]) => vals.find((v) => v !== undefined && v !== null && v !== "");
  const rawDuration = pick(body?.duration_seconds, body?.ConversationDuration, body?.Duration);
  const durationSec = rawDuration !== undefined ? Number(rawDuration) : undefined;
  const recordingUrl = body?.recording_url || body?.RecordingUrl || undefined;

  return {
    provider_call_id: String(providerCallId),
    custom_field: customField,
    status,
    raw_status: rawStatus || "unknown",
    duration_seconds: durationSec !== undefined && !isNaN(durationSec) ? durationSec : undefined,
    recording_url: recordingUrl ? String(recordingUrl) : undefined,
    raw: body,
  };
}

/**
 * Telephony cost from billed pulses: ceil(duration / pulse) * pulse / 60 * rate.
 * Returns null when TELEPHONY_RATE_PER_MINUTE is unset.
 */
export function computeTelephonyCost(durationSeconds: number): {
  billedSeconds: number;
  costTelephony: number | null;
} {
  const pulse = config.telephonyBillingPulseSeconds;
  const billedSeconds = Math.ceil(Math.max(0, durationSeconds) / pulse) * pulse;
  if (config.telephonyRatePerMinute === null || isNaN(config.telephonyRatePerMinute)) {
    return { billedSeconds, costTelephony: null };
  }
  return {
    billedSeconds,
    costTelephony: Number(((billedSeconds / 60) * config.telephonyRatePerMinute).toFixed(4)),
  };
}

export interface TelephonyStatusResult {
  httpStatus: number;
  body: Record<string, any>;
}

/**
 * Applies one provider status update to the calls table. Idempotent and protected against
 * out-of-order delivery (terminal states are locked). Used by the status webhook and the reconciler.
 */
export async function processTelephonyStatus(rawBody: any): Promise<TelephonyStatusResult> {
  const normalized = normalizeTelephonyPayload(rawBody);

  if (!normalized.provider_call_id) {
    return {
      httpStatus: 400,
      body: { error: "INVALID_PAYLOAD", message: "Could not resolve provider_call_id from webhook body" },
    };
  }

  // Match on CallSid, or on our call id (CustomField / internal callers) so a callback that
  // arrives before the API response (or after an API timeout) still finds the row created first.
  const idCandidate = [normalized.custom_field, normalized.provider_call_id].find(
    (v) => v && isUuid(v)
  );
  const callRes = await query<{
    id: string;
    tenant_id: string;
    lead_id: string;
    status: string;
    direction: string;
    provider_call_id: string | null;
    started_at: string | null;
    answered_at: string | null;
    attempts: number;
    source: string;
    cost_stt: string | number;
    cost_llm: string | number;
    cost_tts: string | number;
    duration_seconds: number | null;
  }>(
    `
    SELECT c.id, c.tenant_id, c.lead_id, c.status, c.direction, c.provider_call_id, c.started_at,
           c.answered_at, c.cost_stt, c.cost_llm, c.cost_tts, c.duration_seconds, l.attempts, c.source
    FROM calls c
    JOIN leads l ON c.lead_id = l.id
    WHERE c.provider_call_id = $1 OR ($2::uuid IS NOT NULL AND c.id = $2::uuid)
    ORDER BY (c.provider_call_id = $1) DESC NULLS LAST
    LIMIT 1
    `,
    [normalized.provider_call_id, idCandidate || null]
  );

  if (callRes.rows.length === 0) {
    return {
      httpStatus: 404,
      body: {
        error: "CALL_NOT_FOUND",
        message: `No call found for provider call ID: ${normalized.provider_call_id}`,
      },
    };
  }

  const call = callRes.rows[0];

  // Attach the provider Call Sid when the row was matched by our call id.
  if (
    !call.provider_call_id &&
    normalized.provider_call_id &&
    normalized.provider_call_id !== call.id &&
    normalized.provider_call_id !== normalized.custom_field
  ) {
    await query("UPDATE calls SET provider_call_id = $1 WHERE id = $2 AND provider_call_id IS NULL", [
      normalized.provider_call_id,
      call.id,
    ]);
  }

  // Unknown status value: log at WARN, store raw value in call_events, do not change call status
  if (normalized.status === "unknown") {
    console.warn(
      `[Telephony Webhook] WARN: Unknown status value '${normalized.raw_status}' for call ${call.id}`
    );
    await query(
      `INSERT INTO call_events (call_id, type, payload_json)
       VALUES ($1, 'telephony_unknown_status', $2)`,
      [
        call.id,
        JSON.stringify({
          raw_status: normalized.raw_status,
          provider_call_id: normalized.provider_call_id,
          payload: redactPhoneFields(rawBody),
        }),
      ]
    );
    return {
      httpStatus: 200,
      body: {
        success: true,
        message: `Unknown status '${normalized.raw_status}' logged in call_events; call status unchanged.`,
        call_id: call.id,
        status: call.status,
        internalStatus: call.status,
        ignored: true,
        reason: "unknown_status",
      },
    };
  }

  // A 'completed' callback after the stream already set 'completed' still carries billing data.
  let billingOnly = false;
  if (call.status === normalized.status) {
    if (normalized.status === "completed") {
      const summary = await query(
        "SELECT 1 FROM call_events WHERE call_id = $1 AND type = 'call_telephony_summary' LIMIT 1",
        [call.id]
      );
      billingOnly = summary.rows.length === 0;
    }
    if (!billingOnly) {
      return {
        httpStatus: 200,
        body: {
          success: true,
          message: "Duplicate status update ignored",
          call_id: call.id,
          status: call.status,
          internalStatus: call.status,
          ignored: true,
          reason: "idempotent",
        },
      };
    }
  }

  // Out-of-order: once terminal, ignore earlier (non-terminal) statuses
  if (!billingOnly && TERMINAL_STATUSES.includes(call.status) && !TERMINAL_STATUSES.includes(normalized.status)) {
    return {
      httpStatus: 200,
      body: {
        success: true,
        message: `Call is already in terminal state '${call.status}', ignoring '${normalized.status}'`,
        call_id: call.id,
        status: call.status,
        internalStatus: call.status,
        ignored: true,
        reason: "terminal_state_locked",
      },
    };
  }

  const now = new Date();
  let costTelephony: number | null = null;

  await withTransaction(async (client) => {
    let callStatusUpdateSql = "UPDATE calls SET status = $1 WHERE id = $2";
    let callStatusParams: any[] = [normalized.status, call.id];

    if (normalized.status === "ringing") {
      const dialToRingingMs = call.started_at
        ? Math.max(0, now.getTime() - new Date(call.started_at).getTime())
        : null;
      callStatusUpdateSql = "UPDATE calls SET status = 'ringing' WHERE id = $1";
      callStatusParams = [call.id];
      await client.query(
        `INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'call_ringing', $2)`,
        [call.id, JSON.stringify({ dial_to_ringing_ms: dialToRingingMs, timestamp: now.toISOString() })]
      );
    } else if (normalized.status === "answered") {
      const timeToAnswerMs = call.started_at
        ? Math.max(0, now.getTime() - new Date(call.started_at).getTime())
        : null;
      let ringingDurationMs: number | null = null;
      const ringingEvt = await client.query<{ created_at: string }>(
        `SELECT created_at FROM call_events
         WHERE call_id = $1 AND type = 'call_ringing'
         ORDER BY created_at DESC LIMIT 1`,
        [call.id]
      );
      if (ringingEvt.rows.length > 0) {
        ringingDurationMs = Math.max(0, now.getTime() - new Date(ringingEvt.rows[0].created_at).getTime());
      }
      callStatusUpdateSql =
        "UPDATE calls SET status = 'answered', answered_at = COALESCE(answered_at, NOW()) WHERE id = $1";
      callStatusParams = [call.id];
      await client.query(
        `INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'call_answered', $2)`,
        [
          call.id,
          JSON.stringify({
            time_to_answer_ms: timeToAnswerMs,
            ringing_duration_ms: ringingDurationMs,
            timestamp: now.toISOString(),
          }),
        ]
      );
    } else if (normalized.status === "completed") {
      const durationSeconds = talkSeconds(Number(call.duration_seconds) || 0, normalized.duration_seconds || 0);
      const billing = computeTelephonyCost(durationSeconds);
      costTelephony = billing.costTelephony;
      if (costTelephony === null) {
        console.warn("TELEPHONY_RATE_PER_MINUTE not set");
      }

      // Outbound call completed without ever being answered by the stream (e.g. stream failed).
      const noStreamOutcome = call.direction === "outbound" && !call.answered_at ? "answered_no_stream" : null;

      callStatusUpdateSql = `UPDATE calls SET status = 'completed', ended_at = COALESCE(ended_at, NOW()),
           duration_seconds = $1,
           recording_url = COALESCE($2, recording_url), cost_telephony = $3,
           outcome = COALESCE(outcome, $4)
         WHERE id = $5`;
      callStatusParams = [durationSeconds, normalized.recording_url || null, costTelephony, noStreamOutcome, call.id];

      if (!billingOnly) {
        await client.query("UPDATE leads SET status = 'completed' WHERE id = $1", [call.lead_id]);
        // only the callback this call was placed for; a callback requested during it stays scheduled
        await client.query("UPDATE callbacks SET status = 'done' WHERE call_id = $1 AND status = 'dialing'", [call.id]);
      }

      const costStt = Number(call.cost_stt) || 0;
      const costLlm = Number(call.cost_llm) || 0;
      const costTts = Number(call.cost_tts) || 0;
      const totalCost = Number((costStt + costLlm + costTts + (costTelephony ?? 0)).toFixed(4));
      const connectedMinutes = Math.max(durationSeconds / 60, 1 / 60);

      await client.query(
        `INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'call_telephony_summary', $2)`,
        [
          call.id,
          JSON.stringify({
            duration_seconds: durationSeconds,
            billed_seconds: billing.billedSeconds,
            billed_minutes: Math.ceil(billing.billedSeconds / 60),
            provider_billed_seconds: durationSeconds,
            billing_pulse_seconds: config.telephonyBillingPulseSeconds,
            telephony_rate_per_minute: config.telephonyRatePerMinute,
            cost_telephony: costTelephony,
            cost_stt: costStt,
            cost_llm: costLlm,
            cost_tts: costTts,
            total_cost: totalCost,
            cost_per_connected_minute: Number((totalCost / connectedMinutes).toFixed(4)),
            breakdown_per_minute: {
              stt: Number((costStt / connectedMinutes).toFixed(4)),
              llm: Number((costLlm / connectedMinutes).toFixed(4)),
              tts: Number((costTts / connectedMinutes).toFixed(4)),
              telephony: config.telephonyRatePerMinute,
            },
            billing_only: billingOnly,
          }),
        ]
      );
    } else if (["no-answer", "busy", "failed"].includes(normalized.status)) {
      callStatusUpdateSql =
        "UPDATE calls SET status = $1, outcome = $1, ended_at = NOW() WHERE id = $2";
      callStatusParams = [normalized.status, call.id];

      // Callback not answered: retry once after 2 hours inside the window, then mark it failed.
      const cbRes = await client.query<{ id: string; attempts: number }>(
        "SELECT id, attempts FROM callbacks WHERE call_id = $1",
        [call.id]
      );

      if (cbRes.rows.length > 0) {
        const cb = cbRes.rows[0];
        if (cb.attempts < 2) {
          const { nextAttemptAt, delayMs } = scheduleTwoHourRetry();

          await client.query(
            "UPDATE callbacks SET status = 'scheduled', requested_for = $1, reason = 'retry_unanswered' WHERE id = $2",
            [nextAttemptAt.toISOString(), cb.id]
          );
          await enqueueCallback(cb.id, call.lead_id, call.tenant_id, {
            delayMs,
            attempt: cb.attempts + 1,
          });
        } else {
          await client.query(
            "UPDATE callbacks SET status = 'failed', reason = 'MAX_CALLBACK_ATTEMPTS_EXHAUSTED' WHERE id = $1",
            [cb.id]
          );
        }
      } else if (call.source === "crm_instant") {
        // A CRM instant call is one click by a CRM user: no automatic redial.
        await client.query("UPDATE leads SET status = 'completed' WHERE id = $1", [call.lead_id]);
      } else if (call.attempts < 3) {
        // First-dial lead retry logic (DO NOT CHANGE)
        const { nextAttemptAt, delayMs } = scheduleTwoHourRetry();

        await client.query("UPDATE leads SET status = 'pending', next_attempt_at = $1 WHERE id = $2", [
          nextAttemptAt.toISOString(),
          call.lead_id,
        ]);
        await enqueueDialLead(call.lead_id, call.tenant_id, {
          delayMs,
          attempt: call.attempts + 1,
          reason: "retry_attempt",
        });
      } else {
        await client.query("UPDATE leads SET status = 'exhausted' WHERE id = $1", [call.lead_id]);
      }
    }

    await client.query(callStatusUpdateSql, callStatusParams);

    // Log the normalized event without the raw body (it contains full phone numbers)
    await client.query(
      `INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'telephony_status_changed', $2)`,
      [
        call.id,
        JSON.stringify({
          provider_call_id: normalized.provider_call_id,
          status: normalized.status,
          raw_status: normalized.raw_status,
          duration_seconds: normalized.duration_seconds,
          billing_only: billingOnly,
        }),
      ]
    );
  });

  if (normalized.status === "completed") {
    try {
      const link = await query<{ crm_org_id: string }>(
        "SELECT crm_org_id FROM crm_links WHERE tenant_id = $1 LIMIT 1",
        [call.tenant_id]
      );
      if (link.rows.length > 0) {
        const crmOrgId = link.rows[0].crm_org_id;
        const leadRes = await query<{ crm_lead_id: string }>(
          "SELECT crm_lead_id FROM leads WHERE id = $1",
          [call.lead_id]
        );
        const crmLeadId = leadRes.rows[0]?.crm_lead_id || null;

        // A carrier hangup can beat the worker's final transcript, recording and outcome.
        // Bound the wait so disconnected workers cannot stall the webhook indefinitely.
        if (call.answered_at) {
          for (const delay of [50, 100, 200, 400]) {
            const finalized = await query(
              "SELECT 1 FROM call_events WHERE call_id = $1 AND type = 'session_finalized' LIMIT 1",
              [call.id]
            );
            if (finalized.rows.length) break;
            await new Promise(resolve => setTimeout(resolve, delay));
          }
        }

        const turnsRes = await query<{ speaker: string; text: string }>(
          "SELECT speaker, text FROM call_transcript_turns WHERE call_id = $1 ORDER BY seq ASC",
          [call.id]
        );
        const transcript: Array<{ role: string; text: string }> = [];
        for (const t of turnsRes.rows) {
          const role = t.speaker === "agent" ? "agent" : "user";
          const trimmed = (t.text || "").trim();
          if (!trimmed) continue;
          if (
            transcript.length === 0 ||
            transcript[transcript.length - 1].role !== role ||
            transcript[transcript.length - 1].text !== trimmed
          ) {
            transcript.push({ role, text: trimmed });
          }
        }

        const bookingEvt = await query<{ payload_json: any }>(
          "SELECT payload_json FROM call_events WHERE call_id = $1 AND type IN ('site_visit_booked', 'site_visit_updated', 'appointment_booked') ORDER BY created_at DESC LIMIT 1",
          [call.id]
        );
        const bookingData = bookingEvt.rows[0]?.payload_json || null;
        const callback = await query<{ requested_for: Date }>(
          "SELECT requested_for FROM callbacks WHERE call_id = $1 AND status = 'scheduled' ORDER BY created_at DESC LIMIT 1",
          [call.id]
        );
        const slot = callback.rows[0]?.requested_for;

        const waEvents = await query<{ payload_json: any }>(
          "SELECT payload_json FROM call_events WHERE call_id = $1 AND type = 'whatsapp_requested' ORDER BY created_at ASC",
          [call.id]
        );
        const whatsappRequests = Array.from(
          new Set(
            waEvents.rows
              .map((r) => String(r.payload_json?.item || "").toLowerCase().trim())
              .map((item) =>
                item === "details" || item === "packages" || item === "package_details" || item === "enquiry" || item === "inquiry"
                  ? "brochure"
                  : item === "address" || item === "directions" || item === "map" || item === "maps"
                    ? "location"
                    : item
              )
              .filter((item) => item === "brochure" || item === "location")
          )
        );

        const callMetaRes = await query<{ outcome: string | null; score: string | null; duration_seconds: number }>(
          "SELECT c.outcome, c.duration_seconds, l.score FROM calls c LEFT JOIN leads l ON l.id = c.lead_id WHERE c.id = $1",
          [call.id]
        );
        const realOutcome = callMetaRes.rows[0]?.outcome || "completed";
        const rawScore = (callMetaRes.rows[0]?.score || "").trim().toUpperCase();
        const scoreMap: Record<string, number> = { HOT: 9, WARM: 6, COLD: 3 };
        const parsedScore = rawScore in scoreMap ? scoreMap[rawScore] : Number(rawScore);
        const realScore = Number.isFinite(parsedScore) ? parsedScore : 0;

        const finalDuration = talkSeconds(Number(callMetaRes.rows[0]?.duration_seconds) || 0, normalized.duration_seconds || 0);
        // A call can end before the recording notice. The worker then stores
        // a null path, which must not create a broken CRM playback link.
        const recording = await getPlayableRecording(call.tenant_id, call.id);
        await enqueueCrmEvent(call.tenant_id, crmOrgId, "call.completed", {
          crm_lead_id: crmLeadId,
          crm_org_id: crmOrgId,
          voice_call_id: call.id,
          status: "COMPLETED",
          outcome: realOutcome,
          call_score: Number.isFinite(realScore) ? realScore : 0,
          transcript,
          ...(recording && recording.size > 0 ? {
            recording_url: `/service/calls/${call.id}/recording`,
            recording_bytes: recording.size,
          } : {}),
          summary: `Call completed (${finalDuration}s)`,
          duration_seconds: finalDuration,
          booking: bookingData,
          ...(slot && ["appointment_booked", "callback_requested"].includes(realOutcome)
            ? { callback: { datetime: new Date(slot).toISOString() } } : {}),
          whatsapp_requests: whatsappRequests,
        });

        deliverPendingCrmEvents().catch(() => {});
      }
    } catch (crmErr) {
      console.warn("[crm-outbox] Error enqueuing call.completed event:", crmErr);
    }
  }

  return {
    httpStatus: 200,
    body: {
      success: true,
      message: billingOnly ? "Billing recorded for completed call" : `Call status updated to ${normalized.status}`,
      call_id: call.id,
      provider_call_id: normalized.provider_call_id,
      status: normalized.status,
      internalStatus: normalized.status,
      telephonyCostINR: costTelephony,
      billing_only: billingOnly,
    },
  };
}
