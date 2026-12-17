import { Router, Request, Response, NextFunction } from "express";
import { z } from "zod";
import {
  CallEventSchema,
  CallOutcomeSchema,
  CallActionSchema,
  CreateTestCallSchema,
  LeadProfileSchema,
  CreateInboundCallSchema,
} from "../schemas/index";
import {
  logCallEvent,
  updateCallOutcome,
  getCallContext,
  recordCallAction,
  createTestCall,
  updateCallStatus,
  updateCallLeadProfile,
  updateLeadProfile,
  getLeadProfile,
  getLeadProfileByCallId,
} from "../services/callService";
import { startStreamCall } from "../services/streamStartService";
import { getTelephonyProvider } from "../telephony/index";
import { last4 } from "../utils/phone";
import { isTerminalStatus } from "../services/telephonyStatusService";
import { clearProviderCreditBlock, isProviderCreditBlocked } from "../dialer/providerHealth";
import { query } from "../db/index";
import { config } from "../config";
import { normalizeE164 } from "../utils/phone";
import { missingVobizConfig } from "../telephony/vobiz_stream.provider";
import { hangupAfterAgentEnd } from "./vobiz";
import { requireInternalToken } from "../middleware/auth";
import { saveCallRecording, saveTranscriptTurns } from "../services/callRecordService";
import { paramString } from "../utils/http";

const router = Router();

// Protect all internal endpoints with internal worker token
router.use(requireInternalToken);

/**
 * POST /internal/calls/:id/status
 * Updates call status (e.g. 'answered' when agent joins).
 */
router.post("/calls/:id/status", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const { status } = req.body;
    const updatedCall = await updateCallStatus(id, status || "answered");
    res.status(200).json({
      success: true,
      message: `Call status updated to ${status || "answered"}`,
      call: updatedCall,
    });
  } catch (err) {
    next(err);
  }
});

/**
 * GET /internal/calls/:id/context
 * Returns everything the voice agent needs for one call:
 * lead name, project, company name, agent name, voice, language_mode,
 * system_prompt from the agents table, and project_facts.
 */
router.get("/calls/:id/context", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const context = await getCallContext(id);
    if (!context) {
      res.status(404).json({ error: "NO_BUSINESS_PROFILE", message: "Call has no active business profile." });
      return;
    }
    res.status(200).json(context);
  } catch (err) {
    next(err);
  }
});

/**
 * POST /internal/calls/:id/transfer
 * Executes carrier-side live call transfer after validating authorization and E.164 destination.
 */
const TransferCallSchema = z.object({
  target_number: z.string().max(32).optional().nullable(),
  department: z.string().max(64).optional(),
  urgency: z.string().max(32).optional(),
  whisper_summary: z.string().max(500).optional(),
});

router.post("/calls/:id/transfer", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const body = TransferCallSchema.parse(req.body || {});
    const callRes = await query<{
      id: string;
      tenant_id: string;
      lead_id: string;
      status: string;
      provider_call_id: string | null;
      from_number: string | null;
      crm_project_id: string | null;
      training_spec_json: Record<string, any> | null;
    }>(
      `SELECT id, tenant_id, lead_id, status, provider_call_id, from_number, crm_project_id, training_spec_json
       FROM calls WHERE id = $1`,
      [id]
    );
    if (callRes.rows.length === 0) {
      res.status(404).json({ ok: false, reason: "call_not_found" });
      return;
    }
    const call = callRes.rows[0];
    if (isTerminalStatus(call.status)) {
      res.status(409).json({ ok: false, reason: "call_already_ended" });
      return;
    }

    let spec = call.training_spec_json && typeof call.training_spec_json === "object" ? call.training_spec_json : null;
    if (!spec && call.crm_project_id) {
      const ptpRes = await query<{ training_spec_json: Record<string, any> | null }>(
        `SELECT training_spec_json FROM project_training_profiles WHERE tenant_id = $1 AND crm_project_id = $2 LIMIT 1`,
        [call.tenant_id, call.crm_project_id]
      );
      spec = ptpRes.rows[0]?.training_spec_json || null;
    }

    if (!spec || spec.human_transfer_enabled !== true) {
      await logCallEvent(id, "transfer_rejected", { reason: "human_transfer_not_enabled" });
      res.status(422).json({ ok: false, reason: "human_transfer_not_enabled" });
      return;
    }

    const destination = String(body.target_number || spec.human_transfer_number || "").trim();
    if (!/^\+[1-9]\d{6,14}$/.test(destination)) {
      await logCallEvent(id, "transfer_failed", { reason: "invalid_transfer_destination" });
      res.status(422).json({ ok: false, reason: "invalid_transfer_destination" });
      return;
    }

    const provider = getTelephonyProvider();
    if (!provider.transferCall) {
      await logCallEvent(id, "transfer_failed", { reason: "provider_transfer_unsupported", provider: provider.name });
      res.status(501).json({ ok: false, reason: "provider_transfer_unsupported" });
      return;
    }

    const providerCallId = String(call.provider_call_id || "").trim();
    if (!providerCallId && provider.name === "vobiz_stream") {
      await logCallEvent(id, "transfer_failed", { reason: "missing_provider_call_id" });
      res.status(422).json({ ok: false, reason: "missing_provider_call_id" });
      return;
    }

    await logCallEvent(id, "transfer_requested", {
      department: body.department || "sales",
      urgency: body.urgency || "normal",
      whisper_summary: body.whisper_summary || "",
      target_last4: last4(destination),
    });

    const txResult = await provider.transferCall({
      callId: id,
      providerCallId: providerCallId || id,
      targetNumber: destination,
      callerId: call.from_number,
    });

    if (!txResult.ok) {
      await logCallEvent(id, "transfer_failed", {
        reason: txResult.reason || "carrier_rejected",
        target_last4: last4(destination),
      });
      const status = txResult.reason === "carrier_timeout" ? 504 : 502;
      res.status(status).json({ ok: false, state: "transfer_failed", reason: txResult.reason || "carrier_rejected" });
      return;
    }

    await recordCallAction(id, "transfer_accepted", {
      department: body.department || "sales",
      urgency: body.urgency || "normal",
      whisper_summary: body.whisper_summary || "",
      target_last4: last4(destination),
      carrier_accepted: true,
    });
    res.status(200).json({ ok: true, state: "transfer_accepted", transferred_to_last4: last4(destination) });
  } catch (err) {
    next(err);
  }
});

/**
 * POST /internal/calls/:id/actions
 * Records a tool action (site_visit_booked, callback_requested, not_interested, dnc_requested)
 * as a call_event and updates the lead status.
 * dnc_requested also adds the number to dnc_numbers immediately.
 */
router.post("/calls/:id/actions", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const validated = CallActionSchema.parse(req.body);
    const result = await recordCallAction(id, validated.action, validated.payload);
    res.status(200).json(result);
  } catch (err) {
    next(err);
  }
});

/**
 * POST /internal/test-calls
 * Creates a test lead + call row for a browser test and returns
 * the call id and a LiveKit room name with the call id in the room metadata.
 * Disabled when NODE_ENV=production.
 */
router.post("/test-calls", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const validated = CreateTestCallSchema.parse(req.body || {});
    const result = await createTestCall(validated);
    res.status(201).json(result);
  } catch (err) {
    next(err);
  }
});

/**
 * POST /internal/calls/stream-start (alias: POST /internal/calls/inbound)
 * Called by the stream server (agent/call_stream) on the Vobiz stream start event. Links an outbound stream to its call row
 * by call_sid, or runs the inbound steps (number mapping, lead, consent, DNC, concurrency).
 * Returns { action, direction, call_id, lead_id, is_dnc, context }.
 */
const handleStreamStart = async (req: Request, res: Response, next: NextFunction) => {
  try {
    const validated = CreateInboundCallSchema.parse(req.body);
    const result = await startStreamCall({
      call_sid: validated.call_sid,
      stream_sid: validated.stream_sid || undefined,
      from: validated.from,
      to: validated.to,
      custom_parameters: validated.custom_parameters,
    });
    res.status(201).json(result);
  } catch (err) {
    next(err);
  }
};
router.post("/calls/stream-start", handleStreamStart);
router.post("/calls/inbound", handleStreamStart);

/**
 * GET /internal/telephony/credit-block  -> { blocked }
 * POST /internal/telephony/credit-block/clear -> resumes dialing after the owner tops up credit.
 */
router.get("/telephony/credit-block", async (_req: Request, res: Response, next: NextFunction) => {
  try {
    res.status(200).json({ blocked: await isProviderCreditBlocked() });
  } catch (err) {
    next(err);
  }
});
/**
 * GET /internal/telephony/readiness
 * Used by scripts/live_readiness.py. Returns booleans and variable names only (no values).
 */
router.get("/telephony/readiness", async (_req: Request, res: Response, next: NextFunction) => {
  try {
    const vobizFrom = normalizeE164(process.env.VOBIZ_FROM_NUMBER || "");
    let vobizFromInPhoneNumbers = false;
    if (vobizFrom) {
      const r = await query(
        "SELECT 1 FROM phone_numbers WHERE e164 = $1 AND tenant_id = $2 AND outbound_enabled = TRUE AND inbound_enabled = TRUE",
        [vobizFrom, config.defaultTenantId]
      );
      vobizFromInPhoneNumbers = r.rows.length > 0;
    }
    res.status(200).json({
      telephony_provider: config.telephonyProvider,
      vobiz_from_in_phone_numbers: vobizFromInPhoneNumbers,
      vobiz_missing: missingVobizConfig(process.env),
      crm_event_signing_secret_configured: Boolean(process.env.VOICE_WEBHOOK_SECRET || process.env.VOICE_SERVICE_KEY),
      internal_api_token_configured: Boolean(config.internalApiToken),
      platform_webhook_api_key_configured: Boolean(config.webhookApiKey),
      telephony_webhook_secret_configured: Boolean(config.telephonyWebhookSecret),
      crm_service_api_configured: Boolean(config.voiceServiceKey),
      crm_integration_api_configured: Boolean(config.crmApiToken),
      credit_blocked: await isProviderCreditBlocked(),
    });
  } catch (err) {
    next(err);
  }
});

router.post("/telephony/credit-block/clear", async (_req: Request, res: Response, next: NextFunction) => {
  try {
    await clearProviderCreditBlock();
    res.status(200).json({ success: true, blocked: false });
  } catch (err) {
    next(err);
  }
});

/**
 * POST /internal/calls/:id/events
 * Used by the voice worker to log turn latency, audio streaming milestones, and errors.
 */
router.post("/calls/:id/events", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const validated = CallEventSchema.parse(req.body);
    const event = await logCallEvent(id, validated.type, validated.payload);

    res.status(201).json({
      success: true,
      message: "Call event logged",
      event,
    });
  } catch (err) {
    next(err);
  }
});

/**
 * POST /internal/calls/:id/outcome
 * Used by the voice worker when a call ends to save outcome, duration, transcripts, and costs.
 */
router.post("/calls/:id/outcome", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const validated = CallOutcomeSchema.parse(req.body);
    const updatedCall = await updateCallOutcome(id, validated);
    void hangupAfterAgentEnd(id, validated.outcome);

    res.status(200).json({
      success: true,
      message: "Call outcome updated",
      call: updatedCall,
    });
  } catch (err) {
    next(err);
  }
});

/**
 * POST /internal/calls/:id/profile
 * Stores profile, score, score_reasons, and summary for a call's lead.
 */
router.post("/calls/:id/profile", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const validated = LeadProfileSchema.parse(req.body);
    const updatedLead = await updateCallLeadProfile(id, validated);
    res.status(200).json({
      success: true,
      message: "Lead profile updated",
      lead: updatedLead,
    });
  } catch (err) {
    next(err);
  }
});

/**
 * POST /internal/leads/:id/profile
 * Stores profile, score, score_reasons, and summary for a lead directly.
 */
router.post("/leads/:id/profile", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const validated = LeadProfileSchema.parse(req.body);
    const updatedLead = await updateLeadProfile(id, validated);
    res.status(200).json({
      success: true,
      message: "Lead profile updated",
      lead: updatedLead,
    });
  } catch (err) {
    next(err);
  }
});

/**
 * GET /internal/leads/:id/profile
 * Retrieves lead profile, score, and summary by lead id.
 */
router.get("/leads/:id/profile", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const lead = await getLeadProfile(id);
    res.status(200).json({
      success: true,
      lead,
    });
  } catch (err) {
    next(err);
  }
});

/**
 * GET /internal/calls/:id/profile
 * Retrieves lead profile, score, and summary by call id.
 */
router.get("/calls/:id/profile", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const lead = await getLeadProfileByCallId(id);
    res.status(200).json({
      success: true,
      lead,
    });
  } catch (err) {
    next(err);
  }
});

const TranscriptTurnsSchema = z.object({
  turns: z
    .array(
      z.object({
        seq: z.number().int().min(1),
        speaker: z.enum(["agent", "customer"]),
        text: z.string().min(1).max(8000),
        started_ms: z.number().int().min(0).nullable().optional(),
        ended_ms: z.number().int().min(0).nullable().optional(),
        interrupted: z.boolean().optional(),
      })
    )
    .min(1)
    .max(200),
});

const CallRecordingSchema = z.object({
  path: z.string().max(512).nullable(),
  format: z.enum(["wav", "mp3"]).nullable(),
  duration_ms: z.number().int().min(0).nullable(),
  size_bytes: z.number().int().min(0).nullable(),
  channels: z.number().int().min(1).max(2).nullable(),
  notice_played: z.boolean(),
});

/**
 * POST /internal/calls/:id/turns
 * Live transcript: completed turns from the voice session (idempotent on call id + seq).
 */
router.post("/calls/:id/turns", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const validated = TranscriptTurnsSchema.parse(req.body);
    const inserted = await saveTranscriptTurns(id, validated.turns);
    res.status(201).json({ success: true, inserted });
  } catch (err) {
    next(err);
  }
});

/**
 * POST /internal/calls/:id/recording
 * Recording metadata at the end of a call (path relative to RECORDINGS_DIR).
 */
router.post("/calls/:id/recording", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const validated = CallRecordingSchema.parse(req.body);
    await saveCallRecording(id, validated);
    res.status(201).json({ success: true });
  } catch (err) {
    next(err);
  }
});

export default router;

