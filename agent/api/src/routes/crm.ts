import { Router, Request, Response, NextFunction } from "express";
import { z } from "zod";
import { requireCrmToken } from "../middleware/auth";
import { query } from "../db/index";
import { AppError } from "../middleware/errorHandler";
import { createLeadAndEnqueueDial } from "../services/leadService";
import { getTenantConfig, getTenantIdByRef, upsertTenantByRef } from "../services/tenantService";
import { paramString } from "../utils/http";

/**
 * CRM integration API (I1 + onboarding). Service-to-service, 'Authorization: Bearer <CRM_API_TOKEN>'.
 *   PUT  /crm/v1/tenants/:ref   create/update the tenant for a CRM organization and its agent settings
 *   GET  /crm/v1/tenants/:ref   read them back
 *   POST /crm/v1/dial           create a lead for a CRM lead and queue the dial (gate: allowlist, DNC,
 *                               calling window, attempts, concurrency - applied by the dialer)
 */
const router = Router();
router.use(requireCrmToken);

const TenantSchema = z.object({
  name: z.string().min(1).max(255),
  agent: z.object({
    agent_name: z.string().max(64).optional(),
    company_name: z.string().min(1).max(128),
    project_name: z.string().min(1).max(128),
    voice: z.string().max(32).optional(),
    language_mode: z.string().max(50).optional(),
    project_facts: z.string().max(8000).optional(),
  }),
});

const DialSchema = z.object({
  organization_ref: z.string().min(1).max(128),
  crm_lead_id: z.string().min(1).max(128),
  name: z.string().min(1).max(255),
  phone: z.string().min(1).max(32),
  project: z.string().max(255).optional(),
  source: z.string().max(100).optional(),
  consent_text: z.string().min(5).max(2000),
  preferred_language: z.string().max(50).optional(),
  language_mode: z.string().max(50).optional(),
  concept: z.string().max(32000).optional(),
  welcome_message: z.string().max(2000).optional(),
  agent_name: z.string().max(255).optional(),
  crm_project_id: z.string().max(128).optional(),
  training_spec: z.record(z.string(), z.any()).optional(),
});

router.put("/tenants/:ref", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const body = TenantSchema.parse(req.body);
    const cfg = await upsertTenantByRef(paramString(req, "ref"), body.name, body.agent);
    res.status(200).json(cfg);
  } catch (err) {
    next(err);
  }
});

router.get("/tenants/:ref", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const cfg = await getTenantConfig(paramString(req, "ref"));
    if (!cfg) {
      res.status(404).json({ error: "TENANT_NOT_ONBOARDED", message: "No tenant for this organization ref." });
      return;
    }
    res.status(200).json(cfg);
  } catch (err) {
    next(err);
  }
});

router.post("/dial", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const body = DialSchema.parse(req.body);
    const tenantId = await getTenantIdByRef(body.organization_ref);
    if (!tenantId) {
      res.status(404).json({
        error: "TENANT_NOT_ONBOARDED",
        message: "Onboard the organization first (PUT /crm/v1/tenants/:ref).",
      });
      return;
    }

    // Idempotent per CRM lead: a repeat within 24 h returns the existing lead.
    const existing = await query<{ id: string; status: string }>(
      `SELECT id, status FROM leads
       WHERE tenant_id = $1 AND external_ref = $2 AND created_at >= NOW() - INTERVAL '24 hours'
       ORDER BY created_at DESC LIMIT 1`,
      [tenantId, body.crm_lead_id]
    );
    if (existing.rows.length > 0) {
      res.status(200).json({
        status: "already_queued",
        duplicate: true,
        lead_id: existing.rows[0].id,
        lead_status: existing.rows[0].status,
      });
      return;
    }

    try {
      const result = await createLeadAndEnqueueDial({
        tenantId,
        name: body.name,
        phone: body.phone,
        project: body.project,
        source: body.source || "crm",
        consentText: body.consent_text,
        consentSource: "crm",
        externalRef: body.crm_lead_id,
        preferredLanguage: body.preferred_language || body.language_mode,
        trainingConcept: body.concept,
        trainingWelcome: body.welcome_message,
        trainingAgentName: body.agent_name,
        crmProjectId: body.crm_project_id,
        trainingSpec: body.training_spec,
      });
      res.status(202).json({ status: "queued", duplicate: false, lead_id: result.lead.id, job_id: result.jobId });
    } catch (err) {
      if (err instanceof AppError && err.errorCode === "DNC_REJECTED") {
        res.status(403).json({ error: "DNC_BLOCKED", message: "Number is on the Do Not Call list." });
        return;
      }
      throw err;
    }
  } catch (err) {
    next(err);
  }
});

export default router;
