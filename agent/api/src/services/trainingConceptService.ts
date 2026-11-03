import { query } from "../db/index";
import {
  buildDynamicBusinessSystemPrompt,
  buildDynamicGreetingTemplates,
} from "../prompts/dynamic_business_prompt";

export interface SyncTrainingConceptInput {
  concept: string;
  company_name?: string;
  project_name?: string;
  business_type?: string;
  agent_name?: string;
  voice?: string;
  language_mode?: string;
}

export async function saveTrainingConcept(
  tenantId: string,
  crmOrgId: string,
  data: SyncTrainingConceptInput
) {
  const companyName = data.company_name?.trim() || "మా సంస్థ";
  const projectName = data.project_name?.trim() || data.business_type?.trim() || data.company_name?.trim() || "ఫ్యామిలీ హెల్త్ చెకప్";
  const agentName = data.agent_name?.trim() || "మాయ";
  const voice = data.voice?.trim() || process.env.TTS_VOICE || "kavitha_te_conversation";
  const languageMode = data.language_mode?.trim() || "te-IN";
  const concept = data.concept?.trim() || "";

  // 1. Build dynamic system prompt and greetings
  const systemPrompt = buildDynamicBusinessSystemPrompt({
    companyName,
    projectName,
    agentName,
    businessType: data.business_type,
    concept,
  });

  const greetingTemplates = buildDynamicGreetingTemplates(companyName, projectName);

  // 2. Update tenant name
  await query("UPDATE tenants SET name = $1 WHERE id = $2", [companyName, tenantId]);

  // 3. Automatically create and activate a business profile version for this concept so calling gates pass immediately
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
       ) VALUES ($1, 'default', $2, $3, $4, true)`,
      [versionId, projectName, projectName, concept]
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

  // 4. Update or insert agent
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
    agent_id: agentId,
    company_name: companyName,
    project_name: projectName,
    concept_length: concept.length,
    message: `Training concept synchronized successfully for '${companyName}'.`,
  };
}
