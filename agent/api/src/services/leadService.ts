import { query, withTransaction } from "../db/index";
import { config } from "../config";
import { normalizeIndianPhone } from "../utils/phone";
import { isNumberDnc } from "./dncService";
import { AppError } from "../middleware/errorHandler";
import { parse } from "csv-parse/sync";
import { enqueueDialLead } from "../dialer/queue";

export interface Lead {
  id: string;
  tenant_id: string;
  name: string;
  phone_e164: string;
  source: string;
  project_interest: string | null;
  status: string;
  attempts: number;
  next_attempt_at: string | null;
  preferred_language?: string | null;
  created_at: string;
}

export interface CreateLeadResult {
  lead: Lead;
  jobId: string;
  consentLogged: boolean;
}

export interface CsvUploadSummary {
  total: number;
  created: number;
  skipped: number;
  leads: Lead[];
  errors: Array<{
    row: number;
    name?: string;
    phone?: string;
    reason: string;
  }>;
}

/**
 * Checks whether a lead with the given phone number was created within the last 24 hours.
 */
export async function isDuplicateLead(
  tenantId: string,
  phoneE164: string
): Promise<{ isDuplicate: boolean; lastCreatedAt?: string }> {
  const res = await query<{ id: string; created_at: string }>(
    `
    SELECT id, created_at
    FROM leads
    WHERE tenant_id = $1
      AND phone_e164 = $2
      AND created_at >= NOW() - INTERVAL '24 hours'
    ORDER BY created_at DESC
    LIMIT 1
    `,
    [tenantId, phoneE164]
  );

  if (res.rows.length > 0) {
    return {
      isDuplicate: true,
      lastCreatedAt: res.rows[0].created_at,
    };
  }

  return { isDuplicate: false };
}

/**
 * Creates a lead, records consent log, and enqueues a dial-lead job in BullMQ.
 * Note: Calls are NOT created directly here; only the BullMQ worker starts calls.
 */
export async function createLeadAndEnqueueDial(params: {
  tenantId: string;
  name: string;
  phone: string;
  project?: string;
  source?: string;
  consentText?: string;
  consentSource?: string;
  externalRef?: string;
  preferredLanguage?: string;
  trainingConcept?: string;
  trainingWelcome?: string;
  trainingAgentName?: string;
  crmProjectId?: string;
  trainingSpec?: Record<string, any> | null;
}): Promise<CreateLeadResult> {
  const {
    tenantId,
    name,
    phone,
    project,
    source = "webhook",
    consentText,
    consentSource,
    externalRef,
    preferredLanguage,
    trainingConcept,
    trainingWelcome,
    trainingAgentName,
    crmProjectId,
    trainingSpec,
  } = params;

  // 1. Phone number validation & normalization
  const normalizedPhone = normalizeIndianPhone(phone);
  if (!normalizedPhone) {
    throw new AppError(
      "Invalid Indian mobile number. Must be a 10-digit number starting with 6-9.",
      400,
      "INVALID_PHONE_NUMBER"
    );
  }

  // 2. DNC Compliance Check at intake
  const onDnc = await isNumberDnc(tenantId, normalizedPhone);
  if (onDnc) {
    throw new AppError(
      `Phone number ${normalizedPhone} is on the Do Not Call (DNC) registry.`,
      400,
      "DNC_REJECTED"
    );
  }

  // 3. 24-Hour Duplicate Rule Check (off with ENFORCE_DUPLICATE_CHECKS=false, for the owner's repeated tests)
  if (config.enforceDuplicateChecks) {
    const dupCheck = await isDuplicateLead(tenantId, normalizedPhone);
    if (dupCheck.isDuplicate) {
      throw new AppError(
        `Duplicate lead: A lead for ${normalizedPhone} was already registered within the last 24 hours (at ${dupCheck.lastCreatedAt}).`,
        409,
        "DUPLICATE_LEAD_24H"
      );
    }
  }

  const effectiveConsentSource = consentSource || source;
  const effectiveConsentText =
    consentText ||
    `Explicit consent logged for outbound real-estate consultation from source '${effectiveConsentSource}'.`;

  const lead = await withTransaction(async (client) => {
    // Insert Lead
    const leadRes = await client.query<Lead>(
      `
      INSERT INTO leads (tenant_id, name, phone_e164, source, project_interest, status, external_ref, preferred_language, crm_project_id)
      VALUES ($1, $2, $3, $4, $5, 'pending', $6, $7, $8)
      RETURNING *
      `,
      [tenantId, name.trim(), normalizedPhone, source, project || null, externalRef || null, preferredLanguage || null, crmProjectId || null]
    );
    const createdLead = leadRes.rows[0];

    // Insert Consent Log
    await client.query(
      `
      INSERT INTO consent_logs (tenant_id, lead_id, source, consent_text)
      VALUES ($1, $2, $3, $4)
      `,
      [tenantId, createdLead.id, effectiveConsentSource, effectiveConsentText]
    );

    return createdLead;
  });

  // 4. Enqueue BullMQ dial-lead job (uses lead ID as job ID for uniqueness)
  const job = await enqueueDialLead(lead.id, tenantId, {
    trainingConcept: trainingConcept || null,
    trainingWelcome: trainingWelcome || null,
    trainingAgentName: trainingAgentName || null,
    crmProjectId: crmProjectId || null,
    trainingSpec: trainingSpec || null,
  });

  return {
    lead,
    jobId: String(job.id),
    consentLogged: true,
  };
}

/**
 * Parses and processes a CSV string containing leads (name, phone, project, consent_source).
 * If consent_source column is missing, stores consent_logs.source as 'tenant_claimed_csv'.
 */
export async function processCsvLeads(
  tenantId: string,
  csvContent: string
): Promise<CsvUploadSummary> {
  const records = parse(csvContent, {
    skip_empty_lines: true,
    trim: true,
  }) as string[][];

  if (records.length === 0) {
    throw new AppError("CSV file is empty", 400, "EMPTY_CSV");
  }

  // Header detection
  let startIndex = 0;
  const firstRow = records[0].map((c) => c.toLowerCase());
  const nameIndex = firstRow.findIndex((col) => col.includes("name"));
  const phoneIndex = firstRow.findIndex((col) => col.includes("phone") || col.includes("mobile"));
  const projectIndex = firstRow.findIndex((col) => col.includes("project"));
  const consentIndex = firstRow.findIndex((col) => col.includes("consent"));

  const hasHeader = phoneIndex !== -1 || nameIndex !== -1;
  if (hasHeader) {
    startIndex = 1;
  }

  const createdLeads: Lead[] = [];
  const errors: CsvUploadSummary["errors"] = [];
  let skipped = 0;

  for (let i = startIndex; i < records.length; i++) {
    const rowNumber = i + 1;
    const row = records[i];

    if (!row || row.length === 0) continue;

    const name = (hasHeader && nameIndex !== -1 ? row[nameIndex] : row[0]) || "Prospective Buyer";
    const rawPhone = (hasHeader && phoneIndex !== -1 ? row[phoneIndex] : row[1]) || "";
    const project = (hasHeader && projectIndex !== -1 ? row[projectIndex] : row[2]) || "Aparna Cyber Heights";

    // Rule: Require consent_source column in CSV. If missing or empty, use 'tenant_claimed_csv'
    let rawConsentSource = hasHeader && consentIndex !== -1 ? row[consentIndex] : row[3];
    if (!rawConsentSource || !rawConsentSource.trim()) {
      rawConsentSource = "tenant_claimed_csv";
    }

    if (!rawPhone) {
      errors.push({
        row: rowNumber,
        name,
        reason: "Missing phone number",
      });
      skipped++;
      continue;
    }

    try {
      const result = await createLeadAndEnqueueDial({
        tenantId,
        name,
        phone: rawPhone,
        project,
        source: "csv_upload",
        consentSource: rawConsentSource.trim(),
        consentText: `Consent claimed via CSV upload (source: ${rawConsentSource.trim()})`,
      });
      createdLeads.push(result.lead);
    } catch (err: any) {
      skipped++;
      errors.push({
        row: rowNumber,
        name,
        phone: rawPhone,
        reason: err.message || "Failed to create lead",
      });
    }
  }

  return {
    total: records.length - (hasHeader ? 1 : 0),
    created: createdLeads.length,
    skipped,
    leads: createdLeads,
    errors,
  };
}
