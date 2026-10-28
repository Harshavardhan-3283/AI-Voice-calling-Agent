import { Router, Request, Response, NextFunction } from "express";
import { query } from "../db/index";
import { processTelephonyStatus } from "../services/telephonyStatusService";
import {
  connectStreamTwiml,
  isValidTwilioSignature,
  twilioStreamSecret,
  twilioStreamWssUrl,
} from "../telephony/twilioAuth";
import { last4 } from "../utils/phone";

/**
 * Twilio webhooks (docs/telephony/twilio-stream.md). Every request must carry a valid X-Twilio-Signature computed
 * over PUBLIC_API_URL + the request path and query (the URL Twilio was given), so a tunnel's local Host
 * header does not matter. Invalid or missing signature: HTTP 403 and no data change.
 *
 *   POST /webhooks/twilio/status   call progress callbacks (StatusCallback of the Calls API)
 *   POST /webhooks/twilio/voice    incoming call to the Twilio number -> TwiML <Connect><Stream>
 */
const router = Router();

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Twilio CallStatus -> internal status (null = ignore: no internal state for it). */
export const TWILIO_STATUS_MAP: Record<string, string | null> = {
  queued: null,
  initiated: null,
  ringing: "ringing",
  "in-progress": "answered",
  completed: "completed",
  busy: "busy",
  "no-answer": "no-answer",
  failed: "failed",
  canceled: "failed",
};

const RANK: Record<string, number> = { queued: 0, unknown: 0, ringing: 1, answered: 2 };

function requireTwilioSignature(req: Request, res: Response, next: NextFunction): void {
  const token = (process.env.TWILIO_AUTH_TOKEN || "").trim();
  const base = (process.env.PUBLIC_API_URL || "").trim().replace(/\/+$/, "");
  const url = base + req.originalUrl;
  const params = req.body && typeof req.body === "object" ? (req.body as Record<string, unknown>) : {};
  if (!token || !base || !isValidTwilioSignature(token, req.header("x-twilio-signature"), url, params)) {
    console.warn(`[Twilio Webhook] WARN rejected ${req.path}: missing or invalid X-Twilio-Signature`);
    res.status(403).json({ error: "FORBIDDEN", message: "Invalid Twilio signature" });
    return;
  }
  next();
}

router.post("/status", requireTwilioSignature, async (req: Request, res: Response, next: NextFunction) => {
  try {
    const body = req.body || {};
    const callSid = String(body.CallSid || "");
    const twilioStatus = String(body.CallStatus || "").toLowerCase();
    const callIdParam = typeof req.query.call_id === "string" ? req.query.call_id : "";
    const callId = UUID_PATTERN.test(callIdParam) ? callIdParam : "";
    const mapped = TWILIO_STATUS_MAP[twilioStatus];

    if (mapped === undefined) {
      // Unknown value: processTelephonyStatus logs it (WARN) without changing the call
      const r = await processTelephonyStatus({ CallSid: callSid, CustomField: callId, Status: twilioStatus });
      res.status(r.httpStatus).json(r.body);
      return;
    }
    if (mapped === null) {
      res.status(200).json({ success: true, ignored: true, reason: `status '${twilioStatus}' not tracked` });
      return;
    }

    // Out-of-order protection for non-terminal events (callbacks may arrive out of order)
    const current = await query<{ status: string }>(
      `SELECT status FROM calls WHERE (provider_call_id = $1 AND $1 <> '') OR ($2 <> '' AND id::text = $2) LIMIT 1`,
      [callSid, callId]
    );
    const currentStatus = current.rows[0]?.status;
    if (currentStatus && mapped in RANK && currentStatus in RANK && RANK[mapped] < RANK[currentStatus]) {
      res.status(200).json({ success: true, ignored: true, reason: "out_of_order", status: currentStatus });
      return;
    }

    // Only the fields we use; no phone numbers are stored
    const r = await processTelephonyStatus({
      CallSid: callSid,
      CustomField: callId,
      Status: mapped,
      ConversationDuration: body.CallDuration,
    });
    res.status(r.httpStatus).json(r.body);
  } catch (err) {
    next(err);
  }
});

router.post("/voice", requireTwilioSignature, (req: Request, res: Response) => {
  const body = req.body || {};
  const callSid = String(body.CallSid || "");
  const from = String(body.From || "");
  const to = String(body.To || "");
  const token = (process.env.TWILIO_AUTH_TOKEN || "").trim();
  const streamUrl = (process.env.PUBLIC_STREAM_URL || "").trim();
  if (!callSid || !streamUrl) {
    res.status(200).type("text/xml").send(`<?xml version="1.0" encoding="UTF-8"?><Response><Hangup/></Response>`);
    return;
  }
  console.log(`[Twilio Webhook] inbound call ${callSid} from ${last4(from)} to ${last4(to)}: connecting stream`);
  // No calling-hours or allowlist rules for inbound calls; mapping, DNC and capacity run at stream start.
  const twiml = connectStreamTwiml(twilioStreamWssUrl(streamUrl), {
    direction: "inbound",
    from,
    to,
    secret: twilioStreamSecret(token, callSid, "inbound"),
  });
  res.status(200).type("text/xml").send(twiml);
});

export default router;
