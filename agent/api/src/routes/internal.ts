import { Router, Request, Response, NextFunction } from "express";
import { z } from "zod";
import {
  CallEventSchema,
  CallOutcomeSchema,
  CallActionSchema,
  CreateTestCallSchema,
  LeadProfileSchema,
  ListCallbacksQuerySchema,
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
  listCallbacks,
} from "../services/callService";
import { startStreamCall } from "../services/streamStartService";
import { clearProviderCreditBlock, isProviderCreditBlocked } from "../dialer/providerHealth";
import { query } from "../db/index";
import { config } from "../config";
import { normalizeE164 } from "../utils/phone";
import { missingExotelStreamConfig } from "../telephony/exotel_stream.provider";
import { missingVobizConfig } from "../telephony/vobiz_stream.provider";
import { hangupAfterAgentEnd } from "./vobiz";
import { requireInternalToken } from "../middleware/auth";
import { saveCallRecording, saveTranscriptTurns } from "../services/callRecordService";

const router = Router();

// Protect all internal endpoints with internal worker token
router.use(requireInternalToken);

/**
 * POST /internal/calls/:id/status
 * Updates call status (e.g. 'answered' when agent joins).
 */
router.post("/calls/:id/status", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = Array.isArray(req.params.id) ? req.params.id[0] : req.params.id;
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
    const id = Array.isArray(req.params.id) ? req.params.id[0] : req.params.id;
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
 * POST /internal/calls/:id/actions
 * Records a tool action (site_visit_booked, callback_requested, not_interested, dnc_requested)
 * as a call_event and updates the lead status.
 * dnc_requested also adds the number to dnc_numbers immediately.
 */
router.post("/calls/:id/actions", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = Array.isArray(req.params.id) ? req.params.id[0] : req.params.id;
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
 * Called by the Exotel stream server on the start event. Links an outbound stream to its call row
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
    const callerId = normalizeE164(process.env.EXOTEL_CALLER_ID || "");
    let callerIdInPhoneNumbers = false;
    if (callerId) {
      const r = await query(
        "SELECT 1 FROM phone_numbers WHERE e164 = $1 AND tenant_id = $2 AND outbound_enabled = TRUE",
        [callerId, config.defaultTenantId]
      );
      callerIdInPhoneNumbers = r.rows.length > 0;
    }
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
      caller_id_in_phone_numbers: callerIdInPhoneNumbers,
      vobiz_from_in_phone_numbers: vobizFromInPhoneNumbers,
      exotel_stream_missing: missingExotelStreamConfig(process.env),
      vobiz_missing: missingVobizConfig(process.env),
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
    const id = Array.isArray(req.params.id) ? req.params.id[0] : req.params.id;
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
    const id = Array.isArray(req.params.id) ? req.params.id[0] : req.params.id;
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
    const id = Array.isArray(req.params.id) ? req.params.id[0] : req.params.id;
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
    const id = Array.isArray(req.params.id) ? req.params.id[0] : req.params.id;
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
    const id = Array.isArray(req.params.id) ? req.params.id[0] : req.params.id;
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
    const id = Array.isArray(req.params.id) ? req.params.id[0] : req.params.id;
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
    const id = Array.isArray(req.params.id) ? req.params.id[0] : req.params.id;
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
    const id = Array.isArray(req.params.id) ? req.params.id[0] : req.params.id;
    const validated = CallRecordingSchema.parse(req.body);
    await saveCallRecording(id, validated);
    res.status(201).json({ success: true });
  } catch (err) {
    next(err);
  }
});

/**
 * GET /internal/callbacks
 * R10: Add GET /callbacks (list, filter by status and date) behind the existing internal token.
 */
router.get("/callbacks", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const validated = ListCallbacksQuerySchema.parse(req.query);
    const callbacks = await listCallbacks({
      status: validated.status,
      date: validated.date,
    });
    res.status(200).json({
      success: true,
      callbacks,
      count: callbacks.length,
    });
  } catch (err) {
    next(err);
  }
});

export default router;

