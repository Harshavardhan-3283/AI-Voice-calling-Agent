import { Router, Request, Response, NextFunction } from "express";
import { requireApiKey, resolveRequestTenant } from "../middleware/auth";
import { WebhookLeadSchema } from "../schemas/index";
import { createLeadAndEnqueueDial } from "../services/leadService";
import telephonyRouter from "./telephony";

const router = Router();

// Mount telephony webhook callbacks under /webhooks/telephony
router.use("/telephony", telephonyRouter);

/**
 * POST /webhooks/leads
 * Secured via x-api-key header.
 * Ingests a new lead, verifies compliance (phone, DNC, 24h deduplication),
 * writes consent log, and enqueues a dial-lead BullMQ job.
 */
router.post(
  "/leads",
  requireApiKey,
  async (req: Request, res: Response, next: NextFunction) => {
    try {
      const tenantId = resolveRequestTenant(req, res);
      const validated = WebhookLeadSchema.parse(req.body);

      const result = await createLeadAndEnqueueDial({
        tenantId,
        name: validated.name,
        phone: validated.phone,
        project: validated.project,
        source: validated.source,
        consentText: validated.consent_text,
      });

      res.status(201).json({
        success: true,
        message: "Lead created and dial job enqueued",
        lead: result.lead,
        jobId: result.jobId,
      });
    } catch (err) {
      next(err);
    }
  }
);

export default router;
