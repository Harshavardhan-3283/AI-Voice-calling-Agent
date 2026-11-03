import { query, withTransaction } from "../db/index";
import { AppError } from "../middleware/errorHandler";
import {
  DEFAULT_GREETING_TEMPLATES,
  REAL_ESTATE_SYSTEM_PROMPT,
} from "../prompts/real_estate_prompt";

/** Sarvam Bulbul v3 and v4-flash voices tested for this product (agent/scripts/voice_test.py). */
export const ALLOWED_VOICES = [
  "roopa",
  "kavitha",
  "priya",
  "shreya",
  "rahul",
  "aditya",
  "kavitha_te_conversation",
  "pooja_te_conversation",
  "kavitha_te_narration",
  "tarun_te_narration",
] as const;

export const MAX_PROJECT_FACTS_CHARS = 8000;

/**
 * What a client (via the CRM) may configure. The system prompt, greeting templates (AI disclosure)
 * and calling rules are ours and are not client-editable.
 */
export interface ClientAgentConfig {
  agent_name?: string;
  company_name: string;
  project_name: string;
  voice?: string;
  language_mode?: string;
  project_facts?: string;
}

export interface TenantConfig {
  tenant_id: string;
  external_ref: string;
  name: string;
  agent: {
    id: string;
    agent_name: string;
    company_name: string;
    project_name: string;
    voice: string;
    language_mode: string;
    project_facts: string;
    updated_at: string;
  };
}

/** Removes control characters (keeps newlines/tabs) and trims. */
function cleanText(value: string | undefined | null, max: number): string {
  // eslint-disable-next-line no-control-regex
  const cleaned = (value || "").replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "").trim();
  if (cleaned.length > max) {
    throw new AppError(`Text longer than ${max} characters`, 400, "TEXT_TOO_LONG");
  }
  return cleaned;
}

export function validateClientAgentConfig(input: ClientAgentConfig): Required<ClientAgentConfig> {
  const companyName = cleanText(input.company_name, 128);
  const projectName = cleanText(input.project_name, 128);
  if (!companyName || !projectName) {
    throw new AppError("company_name and project_name are required", 400, "INVALID_AGENT_CONFIG");
  }
  const agentName = cleanText(input.agent_name, 64) || "మాయ";
  if (/[{}]/.test(agentName + companyName + projectName)) {
    throw new AppError("Names must not contain { or }", 400, "INVALID_AGENT_CONFIG");
  }
  const voice = (input.voice || "kavitha_te_conversation").trim().toLowerCase();
  if (!(ALLOWED_VOICES as readonly string[]).includes(voice)) {
    throw new AppError(`voice must be one of: ${ALLOWED_VOICES.join(", ")}`, 400, "INVALID_VOICE");
  }
  const languageMode = cleanText(input.language_mode, 50) || "te-IN";
  const projectFacts = cleanText(input.project_facts, MAX_PROJECT_FACTS_CHARS);
  return {
    agent_name: agentName,
    company_name: companyName,
    project_name: projectName,
    voice,
    language_mode: languageMode,
    project_facts: projectFacts,
  };
}

export async function getTenantIdByRef(externalRef: string): Promise<string | null> {
  const res = await query<{ id: string }>("SELECT id FROM tenants WHERE external_ref = $1", [externalRef]);
  return res.rows[0]?.id || null;
}

export async function getTenantConfig(externalRef: string): Promise<TenantConfig | null> {
  const res = await query<any>(
    `SELECT t.id AS tenant_id, t.external_ref, t.name,
            a.id AS agent_id, a.name AS agent_name, a.company_name, a.project_name, a.voice,
            COALESCE(a.language_mode, 'te-IN') AS language_mode,
            COALESCE(a.project_facts, '') AS project_facts, a.updated_at
     FROM tenants t
     LEFT JOIN LATERAL (
       SELECT * FROM agents WHERE tenant_id = t.id ORDER BY created_at ASC LIMIT 1
     ) a ON TRUE
     WHERE t.external_ref = $1`,
    [externalRef]
  );
  const row = res.rows[0];
  if (!row) return null;
  return {
    tenant_id: row.tenant_id,
    external_ref: row.external_ref,
    name: row.name,
    agent: {
      id: row.agent_id,
      agent_name: row.agent_name,
      company_name: row.company_name,
      project_name: row.project_name,
      voice: row.voice,
      language_mode: row.language_mode || "te-IN",
      project_facts: row.project_facts,
      updated_at: row.updated_at,
    },
  };
}

/**
 * Creates or updates the tenant for a CRM organization and its primary agent.
 * Idempotent on external_ref. Returns the stored configuration.
 */
export async function upsertTenantByRef(
  externalRef: string,
  tenantName: string,
  agentInput: ClientAgentConfig
): Promise<TenantConfig> {
  const ref = cleanText(externalRef, 128);
  if (!ref) {
    throw new AppError("organization ref is required", 400, "INVALID_TENANT_REF");
  }
  const name = cleanText(tenantName, 255) || ref;
  const agent = validateClientAgentConfig(agentInput);

  await withTransaction(async (client) => {
    const t = await client.query<{ id: string }>(
      `INSERT INTO tenants (name, external_ref) VALUES ($1, $2)
       ON CONFLICT (external_ref) WHERE external_ref IS NOT NULL DO UPDATE SET name = EXCLUDED.name
       RETURNING id`,
      [name, ref]
    );
    const tenantId = t.rows[0].id;
    const existing = await client.query<{ id: string }>(
      "SELECT id FROM agents WHERE tenant_id = $1 ORDER BY created_at ASC LIMIT 1",
      [tenantId]
    );
    if (existing.rows.length > 0) {
      await client.query(
        `UPDATE agents SET name = $1, company_name = $2, project_name = $3, voice = $4,
                language_mode = $5, project_facts = $6, updated_at = NOW()
         WHERE id = $7`,
        [agent.agent_name, agent.company_name, agent.project_name, agent.voice, agent.language_mode, agent.project_facts, existing.rows[0].id]
      );
    } else {
      await client.query(
        `INSERT INTO agents (tenant_id, name, language_mode, voice, system_prompt, project_name, company_name,
                             greeting_templates, project_facts)
         VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)`,
        [
          tenantId,
          agent.agent_name,
          agent.language_mode,
          agent.voice,
          REAL_ESTATE_SYSTEM_PROMPT,
          agent.project_name,
          agent.company_name,
          JSON.stringify(DEFAULT_GREETING_TEMPLATES),
          agent.project_facts,
        ]
      );
    }
  });

  const cfg = await getTenantConfig(ref);
  if (!cfg) {
    throw new AppError("Tenant upsert failed", 500, "TENANT_UPSERT_FAILED");
  }
  return cfg;
}
