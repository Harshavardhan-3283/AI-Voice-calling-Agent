import fs from "fs";
import { Router, Request, Response, NextFunction } from "express";
import { z } from "zod";
import { requireServiceKey } from "../middleware/auth";
import { InstantCallSchema, placeInstantCall } from "../services/instantCallService";
import { deleteRecordingsForCrmCalls, getPlayableRecording, getServiceCallDetail, parseRange } from "../services/callRecordService";
import { query } from "../db/index";
import { normalizeE164, normalizeIndianPhone } from "../utils/phone";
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

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function idParam(req: Request): string {
  const id = Array.isArray(req.params.id) ? req.params.id[0] : req.params.id;
  return String(id || "");
}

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
  concept: z.string().max(32000).optional().nullable(),
  welcome_message: z.string().max(2000).optional().nullable(),
  agent_name: z.string().max(255).optional().nullable(),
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
       SET training_concept = NULL, training_welcome = NULL, training_agent_name = NULL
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
    const updated = await query(
      `UPDATE phone_numbers
       SET training_concept = $3, training_welcome = $4, training_agent_name = $5
       WHERE tenant_id = $1 AND e164 = $2`,
      [
        res.locals.serviceTenantId,
        e164,
        body.concept?.trim() || null,
        body.welcome_message?.trim() || null,
        body.agent_name?.trim() || null,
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
    const id = idParam(req);
    const afterSeq = Math.max(0, parseInt(String(req.query.after_seq ?? "0"), 10) || 0);
    const detail = UUID_PATTERN.test(id)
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
    const id = idParam(req);
    const rec = UUID_PATTERN.test(id) ? await getPlayableRecording(res.locals.serviceTenantId as string, id) : null;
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
router.get("/business-profiles/active", async (req: Request, res: Response, next: NextFunction) => {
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

    // 3. Business profile check
    const activeProfile = await getActiveBusinessProfile(tenantId);
    if (!activeProfile) {
      const agentFacts = await query<{ project_facts: string | null }>(
        `SELECT project_facts FROM agents WHERE tenant_id = $1 AND LENGTH(TRIM(project_facts)) > 0 LIMIT 1`,
        [tenantId]
      );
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
    const isProd = process.env.NODE_ENV === "production";
    const allowlistRaw = (process.env.DIAL_ALLOWLIST || "").trim();
    if (!isProd && allowlistRaw.length > 0) {
      const allowedNumbers = allowlistRaw
        .split(",")
        .map((n) => normalizeIndianPhone(n.trim()))
        .filter(Boolean);
      if (!allowedNumbers.includes(normalizedPhone)) {
        res.status(200).json({
          voice_lead_id: null,
          status: "skipped",
          reason: "not_allowlisted",
        });
        return;
      }
    }

    // 5. Calling window check (09:00 to 21:00 IST = UTC+5:30)
    const nowUtc = new Date();
    const istMs = nowUtc.getTime() + 5.5 * 3600 * 1000;
    const istDate = new Date(istMs);
    const istHour = istDate.getUTCHours();
    const istMin = istDate.getUTCMinutes();
    const currentMin = istHour * 60 + istMin;
    const startMin = 9 * 60; // 09:00
    const endMin = 21 * 60;  // 21:00

    if (currentMin < startMin || currentMin >= endMin) {
      const nextMorningIst = new Date(istDate);
      if (currentMin >= endMin) {
        nextMorningIst.setUTCDate(nextMorningIst.getUTCDate() + 1);
      }
      nextMorningIst.setUTCHours(9, 0, 0, 0);
      const nextMorningUtc = new Date(nextMorningIst.getTime() - 5.5 * 3600 * 1000);
      res.status(200).json({
        voice_lead_id: null,
        status: "scheduled",
        reason: "outside_calling_window",
        scheduled_for: nextMorningUtc.toISOString(),
      });
      return;
    }

    // 6. Gate passed: Place call
    const instantResult = await placeInstantCall(tenantId, {
      crm_call_id: `call-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      crm_lead_id: body.crm_lead_id || `lead-${Date.now()}`,
      name: body.name || "Website Lead",
      phone: normalizedPhone,
      project_name: body.project_name || null,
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

export default router;
