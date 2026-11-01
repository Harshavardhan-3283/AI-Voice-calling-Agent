import { Router, Request, Response, NextFunction } from "express";
import { requireTelephonySecret } from "../middleware/auth";
import { processTelephonyStatus } from "../services/telephonyStatusService";

export { normalizeTelephonyPayload } from "../services/telephonyStatusService";
export type { NormalizedTelephonyStatus } from "../services/telephonyStatusService";

const router = Router();

/**
 * POST /webhooks/telephony/status
 * Generic status callback (MockProvider, LiveKit SIP and the sweeper's reconciliation). Vobiz has
 * its own routes (routes/vobiz.ts). Accepts JSON and form-encoded bodies.
 * Idempotent: repeated callbacks with the same status do not double-process or re-increment attempts.
 */
router.post("/status", requireTelephonySecret, async (req: Request, res: Response, next: NextFunction) => {
  try {
    const result = await processTelephonyStatus(req.body);
    res.status(result.httpStatus).json(result.body);
  } catch (err) {
    next(err);
  }
});

export default router;
