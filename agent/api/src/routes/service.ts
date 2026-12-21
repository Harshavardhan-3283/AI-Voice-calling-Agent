import fs from "fs";
import { Router, Request, Response, NextFunction } from "express";
import { z } from "zod";
import { requireServiceKey } from "../middleware/auth";
import { InstantCallSchema, placeInstantCall } from "../services/instantCallService";
import { deleteRecordingsForCrmCalls, getPlayableRecording, getServiceCallDetail, parseRange } from "../services/callRecordService";
import { query } from "../db/index";
import { config } from "../config";
import { normalizeE164, normalizeIndianPhone } from "../utils/phone";
import { checkCallingWindow } from "../utils/callingWindow";
import { isUuid, paramString } from "../utils/http";
import { isNumberDnc, addDncNumber, removeDncNumber } from "../services/dncService";
import {
  generateProfileDraft,
  checkAndIncrementDraftLimit,
  ProfileDraftInput,
} from "../services/profileDraftService";
import {
  publishBusinessProfile,
  getActiveBusinessProfile,
  PublishBusinessProfileInput,
} from "../services/businessProfileService";
import { saveTrainingConcept } from "../services/trainingConceptService";
import { upsertPhoneNumber } from "../services/phoneNumberService";
import {
  VobizApiError,
  assignVobizNumberToSubaccount,
  assignVobizNumberToTrunk,
  listVobizInventory,
  listVobizOwnedNumbers,
  purchaseVobizNumber,
  releaseVobizNumber,
} from "../services/vobizNumberService";

/**
 * CRM service API (server-to-server; headers X-Service-Key and X-Crm-Org-Id).
 *   POST /service/instant-calls            place one call now (202 | 422/409 {reason})
 *   GET  /service/calls/:id?after_seq=N    status, outcome, costs, score, booking, turns, recording metadata
 *   GET  /service/calls/:id/recording      the recording (HTTP Range supported)
 *   POST /service/profile-drafts           generate Telugu knowledge pack draft using LLM
 *   POST /service/business-profiles        validate and publish a business profile version
 *   GET  /service/business-profiles/active get the active business profile version and projects
 * Every call is read through the tenant of the X-Crm-Org-Id header; another tenant's call is 404.
 */
const router = Router();
router.use(requireServiceKey);

router.post("/instant-calls", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const body = InstantCallSchema.parse(req.body);
    const result = await placeInstantCall(res.locals.serviceTenantId as string, body);
    res.status(result.httpStatus).json(result.body);
  } catch (err) {
    next(err);
  }
});

router.post("/calls/purge", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const raw = Array.isArray(req.body?.crm_call_ids) ? req.body.crm_call_ids : [];
    const ids = raw.map((id: unknown) => String(id || "").trim()).filter(Boolean).slice(0, 5000);
    if (!ids.length) {
      res.status(200).json({ deleted: 0 });
      return;
    }
    const files = await deleteRecordingsForCrmCalls(res.locals.serviceTenantId as string, ids);
    const deleted = await query(
      `DELETE FROM calls WHERE tenant_id = $1 AND crm_call_id = ANY($2::text[])`,
      [res.locals.serviceTenantId, ids]
    );
    res.status(200).json({ deleted: deleted.rowCount ?? 0, files });
  } catch (err) {
    next(err);
  }
});

const InboundTrainingSchema = z.object({
  phone: z.string().trim().min(1).max(32),
  crm_project_id: z.string().trim().max(128).optional().nullable(),
  concept: z.string().max(32000).optional().nullable(),
  welcome_message: z.string().max(2000).optional().nullable(),
  agent_name: z.string().max(255).optional().nullable(),
  training_spec: z.record(z.string(), z.any()).optional().nullable(),
});

router.post("/inbound-training/clear", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const phone = String(req.body?.phone || "").trim();
    const e164 = normalizeE164(phone);
    if (!e164) {
      res.status(422).json({ error: "invalid_number", message: "Enter a valid phone number." });
      return;
    }
    const updated = await query(
      `UPDATE phone_numbers
       SET training_concept = NULL,
           training_welcome = NULL,
           training_agent_name = NULL,
           crm_project_id = NULL,
           training_spec_json = NULL
       WHERE tenant_id = $1 AND e164 = $2`,
      [res.locals.serviceTenantId, e164]
    );
    res.status(200).json({ updated: updated.rowCount ?? 0 });
  } catch (err) {
    next(err);
  }
});

router.post("/inbound-training", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const body = InboundTrainingSchema.parse(req.body);
    const e164 = normalizeE164(body.phone);
    if (!e164) {
      res.status(422).json({ error: "invalid_number", message: "Enter a valid phone number." });
      return;
    }
    const specParam =
      body.training_spec && typeof body.training_spec === "object"
        ? JSON.stringify(body.training_spec)
        : null;
    const updated = await query(
      `UPDATE phone_numbers
       SET training_concept = $3,
           training_welcome = $4,
           training_agent_name = $5,
           crm_project_id = $6,
           training_spec_json = $7::jsonb
       WHERE tenant_id = $1 AND e164 = $2`,
      [
        res.locals.serviceTenantId,
        e164,
        body.concept?.trim() || null,
        body.welcome_message?.trim() || null,
        body.agent_name?.trim() || null,
        body.crm_project_id?.trim() || null,
        specParam,
      ]
    );
    res.status(200).json({ updated: updated.rowCount ?? 0 });
  } catch (err) {
    next(err);
  }
});

router.post("/training-concept", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const tenantId = res.locals.serviceTenantId as string;
    const crmOrgId = res.locals.crmOrgId as string;
    const result = await saveTrainingConcept(tenantId, crmOrgId, req.body);
    res.status(200).json(result);
  } catch (err) {
    next(err);
  }
});

router.post("/transfer-call", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const { call_id, department, urgency, whisper_summary } = req.body || {};
    if (!call_id) {
      res.status(400).json({ error: "MISSING_CALL_ID", message: "call_id is required" });
      return;
    }
    const tenantId = res.locals.serviceTenantId as string;
    const callRes = await query(
      `SELECT id, status, client_phone FROM calls WHERE id = $1 AND tenant_id = $2`,
      [call_id, tenantId]
    );
    if (!callRes.rowCount || callRes.rowCount === 0) {
      res.status(404).json({ error: "CALL_NOT_FOUND", message: "Call not found for tenant." });
      return;
    }

    const payload = {
      department: department || "sales",
      urgency: urgency || "normal",
      whisper_summary: whisper_summary || "",
      requested_at: new Date().toISOString(),
    };

    await query(
      `INSERT INTO call_events (call_id, event_type, payload, created_at)
       VALUES ($1, 'call.transfer_requested', $2, NOW())`,
      [call_id, JSON.stringify(payload)]
    );

    res.status(200).json({
      success: true,
      call_id,
      transferred: true,
      department: payload.department,
      urgency: payload.urgency,
      whisper_summary: payload.whisper_summary,
      destination: "AGENT_TRANSFER_QUEUE",
    });
  } catch (err) {
    next(err);
  }
});

router.get("/calls/:id", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const afterSeq = Math.max(0, parseInt(String(req.query.after_seq ?? "0"), 10) || 0);
    const detail = isUuid(id)
      ? await getServiceCallDetail(res.locals.serviceTenantId as string, id, afterSeq)
      : null;
    if (!detail) {
      res.status(404).json({ error: "CALL_NOT_FOUND", message: "Call not found." });
      return;
    }
    res.status(200).json(detail);
  } catch (err) {
    next(err);
  }
});

router.get("/calls/:id/recording", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const id = paramString(req);
    const rec = isUuid(id) ? await getPlayableRecording(res.locals.serviceTenantId as string, id) : null;
    if (!rec) {
      res.status(404).json({ error: "RECORDING_NOT_FOUND", message: "No recording for this call." });
      return;
    }
    const range = parseRange(req.header("range"), rec.size);
    res.setHeader("Accept-Ranges", "bytes");
    res.setHeader("Content-Type", rec.contentType);
    res.setHeader("Cache-Control", "private, no-store");
    if (range === "invalid") {
      res.setHeader("Content-Range", `bytes */${rec.size}`);
      res.status(416).end();
      return;
    }
    const start = range ? range.start : 0;
    const end = range ? range.end : rec.size - 1;
    res.setHeader("Content-Length", String(end - start + 1));
    if (range) {
      res.setHeader("Content-Range", `bytes ${start}-${end}/${rec.size}`);
      res.status(206);
    } else {
      res.status(200);
    }
    const stream = fs.createReadStream(rec.fullPath, { start, end });
    stream.on("error", (err) => next(err));
    stream.pipe(res);
  } catch (err) {
    next(err);
  }
});

/**
 * POST /service/profile-drafts
 * Generates an approved-format Telugu knowledge pack draft from English source.
 * Enforces rate limit of 20 drafts/org/day.
 */
router.post("/profile-drafts", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const crmOrgId = res.locals.crmOrgId as string;
    const allowed = await checkAndIncrementDraftLimit(crmOrgId);
    if (!allowed) {
      res.status(429).json({
        error: "RATE_LIMITED",
        message: "Daily draft limit of 20 requests per organization exceeded. Please try again tomorrow.",
        retry_after: 86400,
      });
      return;
    }

    const input = req.body as ProfileDraftInput;
    const result = await generateProfileDraft(crmOrgId, input);

    const defaultProj = result.projects.find((p) => p.is_default) || result.projects[0];
    const draftTe = defaultProj ? defaultProj.facts_te : "";
    const lineMapping = defaultProj
      ? defaultProj.facts_te
          .split("\n")
          .filter((l) => l.trim().length > 0)
          .map((teLine, idx) => ({
            line_no: idx + 1,
            en: defaultProj.english_lines[idx] || "",
            te: teLine,
          }))
      : [];
    const validationErrors = defaultProj ? defaultProj.validation.errors : [];

    res.status(200).json({
      ...result,
      draft_te: draftTe,
      line_mapping: lineMapping,
      validation_errors: validationErrors,
      cost: {
        input_tokens: result.usage.input_tokens,
        output_tokens: result.usage.output_tokens,
        total_tokens: result.usage.input_tokens + result.usage.output_tokens,
        cost_paise: Math.round(result.usage.cost_inr * 100),
      },
    });
  } catch (err) {
    next(err);
  }
});

/**
 * POST /service/business-profiles
 * Validates and publishes an approved business profile version.
 */
router.post("/business-profiles", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const tenantId = res.locals.serviceTenantId as string;
    const crmOrgId = res.locals.crmOrgId as string;
    const input = req.body as PublishBusinessProfileInput;

    const result = await publishBusinessProfile(tenantId, crmOrgId, input);
    res.status(result.status).json(result.body);
  } catch (err) {
    next(err);
  }
});

/**
 * GET /service/business-profiles/active
 * Returns the active business profile version and projects for the calling organization.
 */
router.get("/business-profiles/active", async (_req: Request, res: Response, next: NextFunction) => {
  try {
    const tenantId = res.locals.serviceTenantId as string;
    const active = await getActiveBusinessProfile(tenantId);
    if (!active) {
      res.status(404).json({
        error: "NO_ACTIVE_PROFILE",
        message: "No active business profile found for this organization.",
      });
      return;
    }
    res.status(200).json(active);
  } catch (err) {
    next(err);
  }
});

/**
 * POST /service/leads
 * Receives public website lead from the CRM, stores consent proof, and evaluates call gate.
 */
router.post("/leads", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const tenantId = res.locals.serviceTenantId as string;
    const body = req.body || {};

    const rawPhone = String(body.phone || "").trim();
    const normalizedPhone = normalizeIndianPhone(rawPhone);
    if (!normalizedPhone) {
      res.status(422).json({
        error: "INVALID_PHONE",
        message: "Invalid Indian mobile number.",
      });
      return;
    }

    // 1. Record consent in consent_logs
    if (body.consent) {
      const consentTextStr = typeof body.consent === "string"
        ? body.consent
        : (body.consent.consent_text || JSON.stringify(body.consent));
      await query(
        `
        INSERT INTO consent_logs (tenant_id, source, consent_text)
        VALUES ($1, $2, $3)
        `,
        [tenantId, "crm_website", consentTextStr]
      );
    }

    // 2. DNC Check
    const isDnc = await isNumberDnc(tenantId, normalizedPhone);
    if (isDnc) {
      res.status(200).json({
        voice_lead_id: null,
        status: "skipped",
        reason: "dnc",
      });
      return;
    }

    // 3. Business profile check (prefer per-project training if crm_project_id is provided)
    const crmProjectId = typeof body.crm_project_id === "string" ? body.crm_project_id.trim() || null : null;
    const bodyConcept = typeof body.concept === "string" ? body.concept.trim() || null : null;
    let projectProfileFacts = false;
    if (bodyConcept) {
      projectProfileFacts = true;
    } else if (crmProjectId) {
      const ptpRes = await query<{ id: string }>(
        `SELECT id FROM project_training_profiles WHERE tenant_id = $1 AND crm_project_id = $2 LIMIT 1`,
        [tenantId, crmProjectId]
      );
      projectProfileFacts = ptpRes.rows.length > 0;
    }
    const activeProfile = await getActiveBusinessProfile(tenantId);
    if (!projectProfileFacts && (crmProjectId || !activeProfile)) {
      const agentFacts = !crmProjectId
        ? await query<{ project_facts: string | null }>(
            `SELECT project_facts FROM agents WHERE tenant_id = $1 AND LENGTH(TRIM(project_facts)) > 0 LIMIT 1`,
            [tenantId]
          )
        : { rows: [] };
      if (!agentFacts.rows[0]?.project_facts) {
        res.status(200).json({
          voice_lead_id: null,
          status: "skipped",
          reason: "no_business_profile",
        });
        return;
      }
    }

    // 4. Non-production allowlist check
    if (!config.isProduction && config.dialAllowlist.length > 0 && !config.dialAllowlist.includes(normalizedPhone)) {
      res.status(200).json({
        voice_lead_id: null,
        status: "skipped",
        reason: "not_allowlisted",
      });
      return;
    }

    // 5. Calling window check
    const windowCheck = checkCallingWindow(new Date(), config.callWindowStart, config.callWindowEnd);
    if (!windowCheck.isInside) {
      res.status(200).json({
        voice_lead_id: null,
        status: "scheduled",
        reason: "outside_calling_window",
        scheduled_for: windowCheck.nextWindowStart.toISOString(),
      });
      return;
    }

    // 6. Gate passed: Place call
    const instantResult = await placeInstantCall(tenantId, {
      crm_call_id: `call-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      crm_lead_id: body.crm_lead_id || `lead-${Date.now()}`,
      crm_project_id: crmProjectId,
      name: body.name || "Website Lead",
      phone: normalizedPhone,
      company_name: typeof body.company_name === "string" ? body.company_name : null,
      project_name: body.project_name || null,
      concept: bodyConcept,
      welcome_message: typeof body.welcome_message === "string" ? body.welcome_message : null,
      agent_name: typeof body.agent_name === "string" ? body.agent_name : null,
      training_spec: body.training_spec && typeof body.training_spec === "object" ? body.training_spec : null,
      source: "crm_website",
      consent: {
        given: true,
        text: body.consent?.consent_text || "I agree to be called by an AI voice agent.",
        captured_by: body.consent?.user_agent || "crm_website",
      },
    });

    res.status(instantResult.httpStatus).json({
      voice_lead_id: instantResult.body?.voice_call_id || null,
      status: instantResult.body?.status || "queued",
      reason: instantResult.body?.reason || null,
    });
  } catch (err) {
    next(err);
  }
});

/**
 * POST /service/dnc
 * Syncs DNC addition or removal from CRM.
 */
router.post("/dnc", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const tenantId = res.locals.serviceTenantId as string;
    const body = req.body || {};
    const rawPhone = String(body.phone || "").trim();
    const action = String(body.action || "add").toLowerCase();
    const reason = String(body.reason || "Added via CRM").trim();

    if (action === "remove") {
      await removeDncNumber(tenantId, rawPhone);
    } else {
      await addDncNumber(tenantId, rawPhone, reason);
    }

    res.status(200).json({
      success: true,
      phone: rawPhone,
      action,
    });
  } catch (err) {
    next(err);
  }
});

const PurchaseVobizNumberSchema = z.object({
  e164: z.string().trim().min(7).max(32),
  currency: z.string().trim().max(10).optional().default("INR"),
  label: z.string().trim().max(255).optional().nullable(),
  attach_application: z.boolean().optional().default(true),
  trunk_group_id: z.string().trim().max(128).optional().nullable(),
  sub_account_id: z.string().trim().max(128).optional().nullable(),
});

const AssignTrunkSchema = z.object({
  e164: z.string().trim().min(7).max(32),
  trunk_group_id: z.string().trim().max(128).optional().nullable(),
});

const AssignSubaccountSchema = z.object({
  e164: z.string().trim().min(7).max(32),
  sub_account_id: z.string().trim().min(1).max(128),
});

const UpsertPhoneNumberSchema = z.object({
  phone: z.string().trim().min(7).max(32),
  label: z.string().trim().max(255).optional().nullable(),
  inbound_enabled: z.boolean().optional().default(true),
  outbound_enabled: z.boolean().optional().default(true),
});

function handleVobizRouteError(err: unknown, res: Response, next: NextFunction) {
  if (err instanceof VobizApiError) {
    res.status(err.httpStatus).json({ error: err.code, message: err.message });
    return;
  }
  next(err);
}

router.get("/vobiz/inventory", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const country = typeof req.query.country === "string" ? req.query.country : "IN";
    const search = typeof req.query.search === "string" ? req.query.search : "";
    const page = typeof req.query.page === "string" ? Number(req.query.page) : 1;
    const perPage = typeof req.query.per_page === "string" ? Number(req.query.per_page) : 25;
    const data = await listVobizInventory({ country, search, page, perPage });
    res.status(200).json(data);
  } catch (err) {
    handleVobizRouteError(err, res, next);
  }
});

router.get("/vobiz/owned", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const search = typeof req.query.search === "string" ? req.query.search : "";
    const page = typeof req.query.page === "string" ? Number(req.query.page) : 1;
    const perPage = typeof req.query.per_page === "string" ? Number(req.query.per_page) : 50;
    const data = await listVobizOwnedNumbers({ search, page, perPage });
    res.status(200).json(data);
  } catch (err) {
    handleVobizRouteError(err, res, next);
  }
});

router.post("/vobiz/purchase", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const body = PurchaseVobizNumberSchema.parse(req.body);
    const tenantId = res.locals.serviceTenantId as string;
    const result = await purchaseVobizNumber({
      e164: body.e164,
      currency: body.currency,
      tenantId,
      label: body.label || undefined,
      attachApplication: body.attach_application,
      trunkGroupId: body.trunk_group_id || undefined,
      subAccountId: body.sub_account_id || undefined,
    });
    res.status(200).json(result);
  } catch (err) {
    handleVobizRouteError(err, res, next);
  }
});

router.post("/vobiz/numbers/assign-trunk", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const body = AssignTrunkSchema.parse(req.body);
    const data = await assignVobizNumberToTrunk({
      e164: body.e164,
      trunkGroupId: body.trunk_group_id || undefined,
    });
    res.status(200).json(data);
  } catch (err) {
    handleVobizRouteError(err, res, next);
  }
});

router.post("/vobiz/numbers/assign-subaccount", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const body = AssignSubaccountSchema.parse(req.body);
    const data = await assignVobizNumberToSubaccount({
      e164: body.e164,
      subAccountId: body.sub_account_id,
    });
    res.status(200).json(data);
  } catch (err) {
    handleVobizRouteError(err, res, next);
  }
});

router.delete("/vobiz/numbers/:e164", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const rawNumber = decodeURIComponent(paramString(req, "e164"));
    const tenantId = res.locals.serviceTenantId as string;
    const data = await releaseVobizNumber({ e164: rawNumber, tenantId });
    res.status(200).json(data);
  } catch (err) {
    handleVobizRouteError(err, res, next);
  }
});

router.post("/phone-numbers/upsert", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const body = UpsertPhoneNumberSchema.parse(req.body);
    const e164 = normalizeE164(body.phone) || normalizeIndianPhone(body.phone);
    if (!e164) {
      res.status(422).json({ error: "invalid_number", message: "Enter a valid phone number." });
      return;
    }
    const row = await upsertPhoneNumber({
      e164,
      tenantId: res.locals.serviceTenantId as string,
      label: body.label || undefined,
      inboundEnabled: body.inbound_enabled,
      outboundEnabled: body.outbound_enabled,
    });
    res.status(200).json({ phone_number: row });
  } catch (err) {
    next(err);
  }
});

export default router;
