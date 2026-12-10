import { Router, Request, Response, NextFunction } from "express";
import { query } from "../db/index";
import { config } from "../config";
import { recordCreditFailure, recordPermanentFailure } from "../dialer/dispatch";
import { findInboundNumber } from "../services/phoneNumberService";
import { getCallContext } from "../services/callService";
import {
  isEarlierNonTerminalStatus,
  isTerminalStatus,
  processTelephonyStatus,
} from "../services/telephonyStatusService";
import { getTelephonyProvider } from "../telephony/index";
import {
  NonceCache,
  checkVobizSignature,
  isValidVobizToken,
  safeEqual,
  vobizHangupXml,
  vobizStreamToken,
  vobizStreamXml,
} from "../telephony/vobizAuth";
import { last4 } from "../utils/phone";

/**
 * Vobiz webhooks (docs/telephony/vobiz-stream.md). Authentication, in order:
 * 1. X-Vobiz-Signature-V3/-V2 (HMAC-SHA256 over PUBLIC_API_URL + path + nonce): when present it must match;
 *    VOBIZ_REQUIRE_SIGNATURE=1 also rejects requests without one.
 * 2. Outbound calls: the per-call token in the query (call_id + token) must match, always.
 *    Inbound calls (URLs set in the Vobiz application): a valid signature, or ?key=VOBIZ_WEBHOOK_SECRET.
 * Failure: HTTP 403 and no data change. A replayed signature nonce is acknowledged and ignored.
 *
 *   POST /webhooks/vobiz/answer   answer_url -> <Stream> XML (or a short apology and <Hangup/>)
 *   POST /webhooks/vobiz/status   ring_url and hangup_url (Event=Ring, Event=Hangup)
 */
const router = Router();
const nonces = new NonceCache();

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const UNKNOWN_NUMBER_MESSAGE = "Sorry, this number is not in service. Goodbye.";

/** Hangup cause codes (docs: Hangup Causes) that are not a call outcome but an account or routing refusal. */
export const VOBIZ_CREDIT_CAUSE_CODES = new Set([1010]); // Canceled (Out Of Credits)
export const VOBIZ_NOT_PERMITTED_CAUSE_CODES = new Set([2030, 2040, 2050]); // country / number / prefix barred

/** CallStatus (docs: XML request, Call status) -> internal status; null = not tracked. */
export const VOBIZ_STATUS_MAP: Record<string, string | null> = {
  ringing: "ringing",
  "in-progress": "answered",
  completed: "completed",
  busy: "busy",
  "no-answer": "no-answer",
  timeout: "no-answer",
  cancel: "no-answer", // canceled before answer (hangup_on_ring reached or our cancel)
  failed: "failed",
};
// HangupCause (SIP names) of a call that ended without an answer, when CallStatus says 'completed'
const UNANSWERED_CAUSES: Record<string, string> = {
  USER_BUSY: "busy",
  NO_ANSWER: "no-answer",
  ORIGINATOR_CANCEL: "no-answer",
  CALL_REJECTED: "busy",
};

interface AuthResult {
  ok: boolean;
  replay: boolean;
  signature: boolean | null;
  callId: string; // outbound: our call id from the query; inbound: ""
}

function authenticate(req: Request): AuthResult {
  const token = (process.env.VOBIZ_AUTH_TOKEN || "").trim();
  const base = (process.env.PUBLIC_API_URL || "").trim().replace(/\/+$/, "");
  const url = base + req.originalUrl.split("?")[0];
  const signature = base ? checkVobizSignature(url, req.headers, token) : false;
  const requireSig = ["1", "true", "yes"].includes((process.env.VOBIZ_REQUIRE_SIGNATURE || "0").toLowerCase());
  const callIdParam = typeof req.query.call_id === "string" ? req.query.call_id : "";
  const callId = UUID_PATTERN.test(callIdParam) ? callIdParam.toLowerCase() : "";
  const provided = typeof req.query.token === "string" ? req.query.token : "";
  const key = typeof req.query.key === "string" ? req.query.key : "";
  const secret = (process.env.VOBIZ_WEBHOOK_SECRET || "").trim();

  let ok = signature !== false && !(signature === null && requireSig);
  if (ok) {
    if (callId) ok = isValidVobizToken(token, callId, "outbound", provided);
    else ok = signature === true || (Boolean(secret) && safeEqual(key, secret));
  }
  const nonce = req.header("x-vobiz-signature-v3-nonce") || req.header("x-vobiz-signature-v2-nonce") || "";
  const replay = ok && signature === true && nonces.seenBefore(nonce);
  return { ok, replay, signature, callId };
}

function reject(req: Request, res: Response, auth: AuthResult): void {
  const sig = auth.signature === null ? "absent" : auth.signature ? "valid" : "invalid";
  console.warn(`[Vobiz Webhook] WARN rejected ${req.path}: signature ${sig}, per-call token or key not valid`);
  res.status(403).json({ error: "FORBIDDEN", message: "Invalid Vobiz webhook authentication" });
}

function sendXml(res: Response, xml: string): void {
  res.status(200).type("application/xml").send(xml);
}

router.post("/answer", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const auth = authenticate(req);
    if (!auth.ok) return reject(req, res, auth);
    if (auth.replay) return sendXml(res, vobizHangupXml());

    const body = req.body || {};
    const callUuid = String(body.CallUUID || "");
    const from = String(body.From || "");
    const to = String(body.To || "");
    const streamUrl = (process.env.PUBLIC_STREAM_URL || "").trim();
    const token = (process.env.VOBIZ_AUTH_TOKEN || "").trim();
    if (!streamUrl || !callUuid) {
      console.error("[Vobiz Webhook] ERROR answer without PUBLIC_STREAM_URL or CallUUID: hang-up");
      return sendXml(res, vobizHangupXml());
    }

    if (auth.callId) {
      // Outbound: the call row exists (created before the API request) and is not finished.
      const r = await query<{ id: string; status: string; phone_e164: string }>(
        `SELECT c.id, c.status, l.phone_e164 FROM calls c JOIN leads l ON l.id = c.lead_id
         WHERE c.id = $1 AND c.direction = 'outbound'`,
        [auth.callId]
      );
      const call = r.rows[0];
      if (!call || isTerminalStatus(call.status)) {
        console.warn(`[Vobiz Webhook] WARN answer for ${call ? "finished" : "unknown"} call ${auth.callId}: hang-up`);
        return sendXml(res, vobizHangupXml());
      }
      // 'answered' is set at stream start: a stream that never connects ends 'answered_no_stream'.
      await query("UPDATE calls SET provider_call_id = $1 WHERE id = $2 AND provider_call_id IS NULL", [callUuid, call.id]);
      return sendXml(
        res,
        vobizStreamXml(streamUrl, {
          direction: "outbound",
          callId: call.id,
          token: vobizStreamToken(token, call.id, "outbound"),
          from: call.phone_e164,
          to: from,
        })
      );
    }

    // Inbound: no calling-hours or allowlist rule. Unknown "to" number: short apology and hang-up.
    if (!(await findInboundNumber(to))) {
      console.warn(`[Vobiz Webhook] WARN inbound call to unknown number ${last4(to)}: apology and hang-up`);
      return sendXml(res, vobizHangupXml(UNKNOWN_NUMBER_MESSAGE));
    }
    console.log(`[Vobiz Webhook] inbound call from ${last4(from)} to ${last4(to)}: connecting stream`);
    // Mapping, DNC and capacity run at stream start (agent/call_stream/session.py).
    return sendXml(
      res,
      vobizStreamXml(streamUrl, { direction: "inbound", token: vobizStreamToken(token, callUuid, "inbound"), from, to })
    );
  } catch (err) {
    next(err);
  }
});

router.post("/status", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const auth = authenticate(req);
    if (!auth.ok) return reject(req, res, auth);
    if (auth.replay) {
      res.status(200).json({ success: true, ignored: true, reason: "replayed_nonce" });
      return;
    }

    const body = req.body || {};
    const callUuid = String(body.CallUUID || "");
    const event = String(body.Event || "");
    const rawStatus = String(body.CallStatus || "").toLowerCase();
    const causeCode = Number(body.HangupCauseCode) || 0;

    const r = await query<{ id: string; lead_id: string; status: string }>(
      `SELECT id, lead_id, status FROM calls
       WHERE ($1 <> '' AND id::text = $1) OR ($2 <> '' AND provider_call_id = $2)
       ORDER BY (id::text = $1) DESC LIMIT 1`,
      [auth.callId, callUuid]
    );
    const call = r.rows[0];

    // Account or routing refusals reported at hang-up (only for a call that is not finished yet)
    if (call && !isTerminalStatus(call.status) && (VOBIZ_CREDIT_CAUSE_CODES.has(causeCode) || VOBIZ_NOT_PERMITTED_CAUSE_CODES.has(causeCode))) {
      const cb = await query<{ id: string }>("SELECT id FROM callbacks WHERE call_id = $1 AND status = 'dialing' LIMIT 1", [
        call.id,
      ]);
      const callbackId = cb.rows[0]?.id;
      if (VOBIZ_CREDIT_CAUSE_CODES.has(causeCode)) {
        await recordCreditFailure({ callId: call.id, leadId: call.lead_id, provider: "vobiz_stream", httpStatus: 402, callbackId });
      } else {
        await recordPermanentFailure({
          callId: call.id,
          leadId: call.lead_id,
          provider: "vobiz_stream",
          reason: "vobiz_destination_not_permitted",
          callbackId,
        });
      }
      res.status(200).json({ success: true, call_id: call.id, cause_code: causeCode });
      return;
    }
    if (causeCode === 2070) {
      console.error(`[Vobiz Webhook] ERROR call ${call?.id || callUuid}: 'Violates Media Anchoring' (2070), see docs/telephony/vobiz-test-call.md`);
    }

    let mapped = event === "Ring" ? "ringing" : VOBIZ_STATUS_MAP[rawStatus];

    // Pre-warm call context as soon as phone starts ringing so pickup has 0ms context delay
    if (call && !isTerminalStatus(call.status) && (event.toLowerCase() === "ring" || rawStatus === "ringing" || mapped === "ringing")) {
      prewarmStreamContext(call.id, callUuid).catch((err) =>
        console.warn(`[Vobiz Webhook] pre-warm on Ring failed: ${err.message || err}`)
      );
    }
    if (mapped === "completed" && !body.AnswerTime && UNANSWERED_CAUSES[String(body.HangupCause || "")]) {
      mapped = UNANSWERED_CAUSES[String(body.HangupCause)];
    }
    if (mapped === undefined) {
      // Unknown value: processTelephonyStatus logs it (WARN) without changing the call
      const u = await processTelephonyStatus({ CallSid: callUuid, CustomField: auth.callId, Status: rawStatus });
      res.status(u.httpStatus).json(u.body);
      return;
    }
    if (mapped === null) {
      res.status(200).json({ success: true, ignored: true, reason: `status '${rawStatus}' not tracked` });
      return;
    }
    if (call && isEarlierNonTerminalStatus(call.status, mapped)) {
      res.status(200).json({ success: true, ignored: true, reason: "out_of_order", status: call.status });
      return;
    }
    // Only the fields we use; no phone numbers are stored
    const result = await processTelephonyStatus({
      CallSid: callUuid,
      CustomField: auth.callId || call?.id || "",
      Status: mapped,
      // Duration is the seconds the line was open. BillDuration is the next full minute on the bill.
      ConversationDuration: body.Duration,
    });
    res.status(result.httpStatus).json(result.body);
  } catch (err) {
    next(err);
  }
});

export const VOBIZ_HANGUP_BACKUP_DELAY_MS = 3000;
const LIVE_STATUSES = new Set(["queued", "ringing", "in-progress"]);

/**
 * After the agent ended a Vobiz call (not the caller): the stream's stop message ends the call (no XML after
 * <Stream>: hang-up 4010). As a backup for a lost stop, VOBIZ_HANGUP_BACKUP_DELAY_MS later the call is read
 * (GET .../Call/{uuid}/?status=live) and, if still live, hung up (DELETE .../Call/{uuid}/). Never throws.
 */
export async function hangupAfterAgentEnd(
  callId: string,
  outcome: string,
  delayMs = VOBIZ_HANGUP_BACKUP_DELAY_MS
): Promise<void> {
  if (config.telephonyProvider !== "vobiz_stream" || outcome === "caller_hung_up") return;
  await new Promise((r) => setTimeout(r, delayMs).unref());
  try {
    const r = await query<{ provider_call_id: string | null }>("SELECT provider_call_id FROM calls WHERE id = $1", [callId]);
    const providerCallId = r.rows[0]?.provider_call_id;
    if (!providerCallId) return;
    const provider = getTelephonyProvider();
    const details = provider.getCallDetails ? await provider.getCallDetails(providerCallId) : null;
    if (details && !LIVE_STATUSES.has(details.status.toLowerCase())) return;
    console.warn(`[Vobiz] call ${callId} still live ${delayMs} ms after the agent ended it: hanging up through the API`);
    await provider.hangup(providerCallId);
  } catch (err: any) {
    console.warn(`[Vobiz] hangup after agent end skipped for call ${callId}: ${err?.name || "error"}`);
  }
}

async function prewarmStreamContext(callId: string, callUuid: string): Promise<void> {
  const context = await getCallContext(callId);
  if (!context) return;
  const streamPort = process.env.STREAM_SERVER_PORT || "8765";
  const res = await fetch(`http://127.0.0.1:${streamPort}/internal/prewarm`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      call_sid: callUuid,
      call_id: callId,
      action: "accept",
      direction: "outbound",
      is_dnc: false,
      context,
    }),
    signal: AbortSignal.timeout(1500),
  });
  if (res.ok) {
    console.log(`[Vobiz Webhook] pre-warmed context for call ${callId} (${callUuid}) on Ring`);
  }
}

export default router;
