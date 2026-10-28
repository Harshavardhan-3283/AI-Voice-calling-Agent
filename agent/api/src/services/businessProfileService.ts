import crypto from "crypto";
import { query, withTransaction } from "../db/index";
import { validateProjectFacts, ValidationResult } from "./businessProfileValidation";
import { VENNELA_HEIGHTS_PROJECT_FACTS, DEMO_TENANT } from "../prompts/real_estate_prompt";

export interface PublishProjectInput {
  crm_project_id?: string;
  project_name_en: string;
  project_name_te: string;
  facts_te: string;
  is_default?: boolean;
}

export interface PublishBusinessProfileInput {
  version: number;
  business_name_en: string;
  business_name_te: string;
  about_en?: string;
  service_areas?: string;
  agent_name?: string;
  call_goal?: "site_visit" | "callback" | "both";
  visit_hours_text?: string;
  free_pickup_text?: string;
  qualifying_questions_en?: string[];
  qualifying_questions_te?: string[];
  never_say_en?: string[];
  never_say_te?: string[];
  share_contact?: boolean;
  sales_contact_name?: string;
  sales_contact_phone?: string;
  contact_te?: string;
  published_by?: string;
  projects: PublishProjectInput[];
}

export interface StoredProfileProject {
  id: string;
  version_id: string;
  crm_project_id: string;
  name_en: string;
  name_te: string;
  facts_te: string;
  is_default: boolean;
  facts_hash: string;
}

export interface StoredBusinessProfileVersion {
  id: string;
  tenant_id: string;
  crm_org_id: string;
  version: number;
  company_name_en: string;
  company_name_te: string;
  agent_name: string;
  call_goal: string;
  qualifying_questions_te: string[];
  never_say_te: string[];
  visit_hours_te: string | null;
  share_contact: boolean;
  contact_te: string | null;
  published_by: string | null;
  created_at: string;
  projects?: StoredProfileProject[];
}

export function computeFactsHash(facts: string): string {
  return crypto.createHash("sha256").update(facts.trim(), "utf8").digest("hex");
}

/**
 * Validates facts and publishes a new business profile version.
 * If (crm_org_id, version) exists with identical content, returns 200 (idempotent).
 * If (crm_org_id, version) exists with different content, returns 409.
 * If facts validation fails, returns 422 with line errors.
 * On success, inserts version + projects and sets tenants.active_profile_version_id in one transaction.
 */
export async function publishBusinessProfile(
  tenantId: string,
  crmOrgId: string,
  input: PublishBusinessProfileInput
): Promise<
  | { status: 201 | 200; body: { version: number; published_at: string; facts_hash: string } }
  | { status: 422; body: { error: string; message: string; projects: Array<{ crm_project_id: string; validation: ValidationResult }> } }
  | { status: 409; body: { error: string; message: string } }
> {
  if (!input.projects || input.projects.length === 0) {
    return {
      status: 422,
      body: {
        error: "VALIDATION_FAILED",
        message: "At least one project is required.",
        projects: [],
      },
    };
  }

  // 1. Server-side validation of facts_te for all projects (Rule 3.3)
  const projectValidationResults: Array<{ crm_project_id: string; validation: ValidationResult }> = [];
  let allValid = true;

  for (let i = 0; i < input.projects.length; i++) {
    const proj = input.projects[i];
    const projId = proj.crm_project_id || `proj_${i + 1}`;
    const val = validateProjectFacts(proj.facts_te || "");
    projectValidationResults.push({ crm_project_id: projId, validation: val });
    if (!val.valid) {
      allValid = false;
    }
  }

  if (!allValid) {
    return {
      status: 422,
      body: {
        error: "VALIDATION_FAILED",
        message: "Project facts validation failed.",
        projects: projectValidationResults,
      },
    };
  }

  // Ensure exactly one project is default
  let hasDefault = false;
  for (const proj of input.projects) {
    if (proj.is_default) {
      if (hasDefault) {
        // More than one default
        proj.is_default = false;
      } else {
        hasDefault = true;
      }
    }
  }
  if (!hasDefault && input.projects.length > 0) {
    input.projects[0].is_default = true;
  }

  const defaultProject = input.projects.find((p) => p.is_default) || input.projects[0];
  const defaultFactsHash = computeFactsHash(defaultProject.facts_te);

  // Normalize contact info
  let contactTe = input.contact_te || null;
  if (!contactTe && input.sales_contact_name && input.sales_contact_phone) {
    contactTe = `${input.sales_contact_name} (${input.sales_contact_phone})`;
  }

  const qualifyingQuestions = input.qualifying_questions_te || input.qualifying_questions_en || [];
  const neverSay = input.never_say_te || input.never_say_en || [];
  const agentName = (input.agent_name || "మాయ").trim();
  const callGoal = input.call_goal || "both";
  const visitHours = input.visit_hours_text || null;
  const shareContact = Boolean(input.share_contact);

  // 2. Check idempotency: does (crm_org_id, version) already exist?
  const existingVer = await query<StoredBusinessProfileVersion>(
    `SELECT * FROM business_profile_versions WHERE crm_org_id = $1 AND version = $2`,
    [crmOrgId, input.version]
  );

  if (existingVer.rows.length > 0) {
    const ex = existingVer.rows[0];
    const existingProjects = await query<StoredProfileProject>(
      `SELECT * FROM profile_projects WHERE version_id = $1 ORDER BY id ASC`,
      [ex.id]
    );

    // Compare fields
    const isCompanyEnSame = ex.company_name_en === input.business_name_en;
    const isCompanyTeSame = ex.company_name_te === input.business_name_te;
    const isAgentSame = ex.agent_name === agentName;
    const isGoalSame = ex.call_goal === callGoal;
    const isProjectsCountSame = existingProjects.rows.length === input.projects.length;

    let isProjectsSame = isProjectsCountSame;
    if (isProjectsSame) {
      for (let i = 0; i < input.projects.length; i++) {
        const inpProj = input.projects[i];
        const match = existingProjects.rows.find(
          (ep) => (ep.crm_project_id === inpProj.crm_project_id || ep.name_en === inpProj.project_name_en)
        );
        if (!match || match.facts_te.trim() !== inpProj.facts_te.trim()) {
          isProjectsSame = false;
          break;
        }
      }
    }

    if (isCompanyEnSame && isCompanyTeSame && isAgentSame && isGoalSame && isProjectsSame) {
      // Identical content: return 200 with existing record
      return {
        status: 200,
        body: {
          version: ex.version,
          published_at: ex.created_at,
          facts_hash: defaultFactsHash,
        },
      };
    } else {
      // Content differs: return 409 Conflict
      return {
        status: 409,
        body: {
          error: "VERSION_EXISTS",
          message: `Business profile version ${input.version} already exists with different content.`,
        },
      };
    }
  }

  // 3. New version: insert version + projects and update active_profile_version_id in one transaction
  const result = await withTransaction(async (client) => {
    const verRes = await client.query<{ id: string; created_at: string }>(
      `INSERT INTO business_profile_versions (
         tenant_id, crm_org_id, version, company_name_en, company_name_te,
         agent_name, call_goal, qualifying_questions_te, never_say_te,
         visit_hours_te, share_contact, contact_te, published_by
       ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
       RETURNING id, created_at`,
      [
        tenantId,
        crmOrgId,
        input.version,
        input.business_name_en,
        input.business_name_te,
        agentName,
        callGoal,
        JSON.stringify(qualifyingQuestions),
        JSON.stringify(neverSay),
        visitHours,
        shareContact,
        contactTe,
        input.published_by || "crm_admin",
      ]
    );

    const versionId = verRes.rows[0].id;
    const createdAt = verRes.rows[0].created_at;

    for (let i = 0; i < input.projects.length; i++) {
      const p = input.projects[i];
      const projId = p.crm_project_id || `proj_${i + 1}`;
      await client.query(
        `INSERT INTO profile_projects (
           version_id, crm_project_id, name_en, name_te, facts_te, is_default
         ) VALUES ($1, $2, $3, $4, $5, $6)`,
        [versionId, projId, p.project_name_en, p.project_name_te, p.facts_te.trim(), Boolean(p.is_default)]
      );
    }

    // Set active profile version on tenant
    await client.query(
      `UPDATE tenants SET active_profile_version_id = $1 WHERE id = $2`,
      [versionId, tenantId]
    );

    return {
      version: input.version,
      published_at: createdAt,
      facts_hash: defaultFactsHash,
    };
  });

  return {
    status: 201,
    body: result,
  };
}

/**
 * Retrieves the currently active business profile version and projects for a tenant.
 */
export async function getActiveBusinessProfile(tenantId: string): Promise<StoredBusinessProfileVersion | null> {
  const tenantRes = await query<{ active_profile_version_id: string | null }>(
    `SELECT active_profile_version_id FROM tenants WHERE id = $1`,
    [tenantId]
  );

  const activeId = tenantRes.rows[0]?.active_profile_version_id;
  if (!activeId) {
    return null;
  }

  const verRes = await query<StoredBusinessProfileVersion>(
    `SELECT * FROM business_profile_versions WHERE id = $1`,
    [activeId]
  );
  if (verRes.rows.length === 0) {
    return null;
  }

  const version = verRes.rows[0];
  const projRes = await query<StoredProfileProject>(
    `SELECT * FROM profile_projects WHERE version_id = $1 ORDER BY is_default DESC, name_en ASC`,
    [version.id]
  );

  version.projects = projRes.rows.map((p) => ({
    ...p,
    facts_hash: computeFactsHash(p.facts_te),
  }));

  return version;
}

/**
 * Seeds the demo organization (tenant 00000000-0000-0000-0000-000000000001)
 * with an active business profile whose facts block equals VENNELA_HEIGHTS_PROJECT_FACTS byte for byte.
 */
export async function seedDemoBusinessProfile(): Promise<void> {
  const DEMO_ORG_ID = "demo-org-1";
  const DEMO_VER_ID = "00000000-0000-0000-0000-000000000003";
  const DEMO_PROJ_ID = "00000000-0000-0000-0000-000000000004";

  // 1. Ensure tenant exists
  await query(
    `INSERT INTO tenants (id, name) VALUES ($1, $2)
     ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name`,
    [DEMO_TENANT.id, DEMO_TENANT.name]
  );

  // 2. Insert or update demo version
  await query(
    `INSERT INTO business_profile_versions (
       id, tenant_id, crm_org_id, version, company_name_en, company_name_te,
       agent_name, call_goal, qualifying_questions_te, never_say_te,
       visit_hours_te, share_contact, contact_te, published_by
     ) VALUES ($1, $2, $3, 1, 'Aarunya Developers', 'ఆరుణ్య డెవలపర్స్',
       'మాయ', 'both', '[]'::jsonb, '[]'::jsonb,
       'ప్రతిరోజూ ఉదయం 10 నుంచి సాయంత్రం 6 వరకు', FALSE, NULL, 'seed')
     ON CONFLICT (crm_org_id, version) DO UPDATE SET
       company_name_en = EXCLUDED.company_name_en,
       company_name_te = EXCLUDED.company_name_te,
       agent_name = EXCLUDED.agent_name,
       call_goal = EXCLUDED.call_goal`,
    [DEMO_VER_ID, DEMO_TENANT.id, DEMO_ORG_ID]
  );

  // 3. Insert or update demo project
  const existingProj = await query<{ id: string }>(
    `SELECT id FROM profile_projects WHERE version_id = $1 AND crm_project_id = 'vennela-heights'`,
    [DEMO_VER_ID]
  );

  if (existingProj.rows.length === 0) {
    await query(
      `INSERT INTO profile_projects (
         id, version_id, crm_project_id, name_en, name_te, facts_te, is_default
       ) VALUES ($1, $2, 'vennela-heights', 'Vennela Heights', 'వెన్నెల హైట్స్', $3, TRUE)`,
      [DEMO_PROJ_ID, DEMO_VER_ID, VENNELA_HEIGHTS_PROJECT_FACTS]
    );
  } else {
    await query(
      `UPDATE profile_projects SET facts_te = $1 WHERE id = $2`,
      [VENNELA_HEIGHTS_PROJECT_FACTS, existingProj.rows[0].id]
    );
  }

  // 4. Update tenant active profile version
  await query(
    `UPDATE tenants SET active_profile_version_id = $1 WHERE id = $2`,
    [DEMO_VER_ID, DEMO_TENANT.id]
  );

  // 5. Ensure crm_links contains demo-org-1 -> DEMO_TENANT.id
  await query(
    `INSERT INTO crm_links (crm_org_id, tenant_id) VALUES ($1, $2)
     ON CONFLICT (crm_org_id) DO UPDATE SET tenant_id = EXCLUDED.tenant_id`,
    [DEMO_ORG_ID, DEMO_TENANT.id]
  );
}
