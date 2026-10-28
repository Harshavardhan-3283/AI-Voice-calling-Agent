import express, { Router, Request, Response, NextFunction } from "express";
import { parseMultipartFields } from "../utils/multipart";
import { requireTelephonySecret } from "../middleware/auth";
import { processTelephonyStatus } from "../services/telephonyStatusService";

export { normalizeTelephonyPayload } from "../services/telephonyStatusService";
export type { NormalizedTelephonyStatus } from "../services/telephonyStatusService";

const router = Router();

/** Exotel may post callbacks as multipart/form-data; parse their text fields into req.body. */
const multipartFields = [
  express.raw({ type: "multipart/form-data", limit: "256kb" }),
  (req: Request, _res: Response, next: NextFunction) => {
    if (Buffer.isBuffer(req.body)) {
      req.body = parseMultipartFields(req.body, req.header("content-type") || "");
    }
    next();
  },
];

/**
 * POST /webhooks/telephony/status
 * Callback endpoint invoked by telephony providers (Exotel, LiveKit SIP, MockProvider).
 * Accepts JSON (StatusCallbackContentType=application/json), form-encoded and multipart bodies.
 * Idempotent: repeated callbacks with the same status do not double-process or re-increment attempts.
 */
router.post("/status", ...multipartFields, requireTelephonySecret, async (req: Request, res: Response, next: NextFunction) => {
  try {
    const result = await processTelephonyStatus(req.body);
    res.status(result.httpStatus).json(result.body);
  } catch (err) {
    next(err);
  }
});

export default router;
