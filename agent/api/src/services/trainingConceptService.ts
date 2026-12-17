import { query } from "../db/index";
import { AppError } from "../middleware/errorHandler";
import {
  buildDynamicBusinessSystemPrompt,
  buildDynamicGreetingTemplates,
} from "../prompts/dynamic_business_prompt";

export interface SyncTrainingConceptInput {
  concept?: string | null;
  crm_project_id?: string | null;
  is_default?: boolean;
  company_name?: string | null;
  project_name?: string | null;
  business_type?: string | null;
  agent_name?: string | null;
  voice?: string | null;
  language_mode?: string | null;
  welcome_message?: string | null;
  training_spec?: Record<string, any> | null;
}

export async function saveTrainingConcept(
  tenantId: string,
  crmOrgId: string,
  data: SyncTrainingConceptInput
) {
  const companyName = (data.company_name || "").trim();
  const projectName = (data.project_name || "").trim() || (data.business_type || "").trim() || companyName;
  if (!companyName || !projectName) {
    throw new AppError("company_name is required for Training Room sync", 400, "MISSING_COMPANY_NAME");
  }

  const crmProjectId = (data.crm_project_id || "").trim() || null;
  const isDefaultProject = Boolean(data.is_default) || !crmProjectId || crmProjectId === "default";
  const agentName = (data.agent_name || "").trim() || "మాయ";
  const voice = (data.voice || "").trim() || process.env.TTS_VOICE || "kavitha_te_conversation";
  const languageMode = (data.language_mode || "").trim() || "te-IN";
  const concept = (data.concept || "").trim();
  const welcomeMessage = (data.welcome_message || "").trim() || null;
  const trainingSpecJson =
    data.training_spec && typeof data.training_spec === "object" ? data.training_spec : {};

  // 1. Build dynamic system prompt and greetings
  const systemPrompt = buildDynamicBusinessSystemPrompt({
    companyName,
    agentName,
    concept,
    languageMode,
    appointmentBookingEnabled:
      typeof trainingSpecJson.appointment_booking_enabled === "boolean"
        ? trainingSpecJson.appointment_booking_enabled
        : undefined,
    callbackSchedulingEnabled:
      typeof trainingSpecJson.callback_scheduling_enabled === "boolean"
        ? trainingSpecJson.callback_scheduling_enabled
        : undefined,
  });

  const greetingTemplates = buildDynamicGreetingTemplates(languageMode);

  // 2. Persist per-project profile so non-default projects stay isolated from each other and from `agents`
  if (crmProjectId) {
    if (concept.length > 0) {
      await query(
        `INSERT INTO project_training_profiles (
           tenant_id, crm_project_id, company_name, project_name, agent_name,
           voice, language_mode, concept, welcome_message, training_spec_json, updated_at
         ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10::jsonb, NOW())
         ON CONFLICT (tenant_id, crm_project_id) DO UPDATE SET
           company_name = EXCLUDED.company_name,
           project_name = EXCLUDED.project_name,
           agent_name = EXCLUDED.agent_name,
           voice = EXCLUDED.voice,
           language_mode = EXCLUDED.language_mode,
           concept = EXCLUDED.concept,
           welcome_message = EXCLUDED.welcome_message,
           training_spec_json = EXCLUDED.training_spec_json,
           updated_at = NOW()`,
        [
          tenantId,
          crmProjectId,
          companyName,
          projectName,
          agentName,
          voice,
          languageMode,
          concept,
          welcomeMessage,
          JSON.stringify(trainingSpecJson),
        ]
      );
    } else {
      await query(
        `DELETE FROM project_training_profiles WHERE tenant_id = $1 AND crm_project_id = $2`,
        [tenantId, crmProjectId]
      );
    }
  }

  // Only default / org-wide sync updates the tenant name, active default profile version, and shared agents row.
  if (!isDefaultProject) {
    return {
      success: true,
      tenant_id: tenantId,
      crm_org_id: crmOrgId,
      crm_project_id: crmProjectId,
      agent_id: null,
      company_name: companyName,
      project_name: projectName,
      concept_length: concept.length,
      message: `Project Training Room synchronized successfully for '${projectName}'.`,
    };
  }

  // 3. Update tenant name for default/org-level training
  await query("UPDATE tenants SET name = $1 WHERE id = $2", [companyName, tenantId]);

  // 4. Automatically create and activate a business profile version for default/org concept so calling gates pass immediately
  if (concept.length > 0) {
    const maxVerRes = await query<{ max_ver: number | null }>(
      `SELECT MAX(version) AS max_ver FROM business_profile_versions WHERE crm_org_id = $1`,
      [crmOrgId]
    );
    const nextVer = (maxVerRes.rows[0]?.max_ver || 0) + 1;

    const insVer = await query<{ id: string }>(
      `INSERT INTO business_profile_versions (
         tenant_id, crm_org_id, version, company_name_en, company_name_te,
         agent_name, call_goal, qualifying_questions_te, never_say_te, published_by
       ) VALUES ($1, $2, $3, $4, $5, $6, 'both', '[]'::jsonb, '[]'::jsonb, 'training-room')
       RETURNING id`,
      [tenantId, crmOrgId, nextVer, companyName, companyName, agentName]
    );
    const versionId = insVer.rows[0].id;

    await query(
      `INSERT INTO profile_projects (
         version_id, crm_project_id, name_en, name_te, facts_te, is_default
       ) VALUES ($1, $2, $3, $4, $5, true)`,
      [versionId, crmProjectId || "default", projectName, projectName, concept]
    );

    await query(
      `UPDATE tenants SET active_profile_version_id = $1 WHERE id = $2`,
      [versionId, tenantId]
    );
  } else {
    await query(
      `UPDATE tenants SET active_profile_version_id = NULL WHERE id = $1`,
      [tenantId]
    );
  }

  // 5. Update or insert shared default agent row
  const existingAgent = await query<{ id: string }>(
    "SELECT id FROM agents WHERE tenant_id = $1 ORDER BY created_at ASC LIMIT 1",
    [tenantId]
  );

  let agentId: string;
  if (existingAgent.rows.length > 0) {
    agentId = existingAgent.rows[0].id;
    await query(
      `UPDATE agents
       SET name = $1,
           company_name = $2,
           project_name = $3,
           voice = $4,
           language_mode = $5,
           system_prompt = $6,
           project_facts = $7,
           greeting_templates = $8,
           updated_at = NOW()
       WHERE id = $9`,
      [
        agentName,
        companyName,
        projectName,
        voice,
        languageMode,
        systemPrompt,
        concept,
        JSON.stringify(greetingTemplates),
        agentId,
      ]
    );
  } else {
    const ins = await query<{ id: string }>(
      `INSERT INTO agents (tenant_id, name, language_mode, voice, system_prompt, project_name, company_name, greeting_templates, project_facts)
       VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
       RETURNING id`,
      [
        tenantId,
        agentName,
        languageMode,
        voice,
        systemPrompt,
        projectName,
        companyName,
        JSON.stringify(greetingTemplates),
        concept,
      ]
    );
    agentId = ins.rows[0].id;
  }

  return {
    success: true,
    tenant_id: tenantId,
    crm_org_id: crmOrgId,
    crm_project_id: crmProjectId,
    agent_id: agentId,
    company_name: companyName,
    project_name: projectName,
    concept_length: concept.length,
    message: `Training concept synchronized successfully for '${companyName}'.`,
  };
}
