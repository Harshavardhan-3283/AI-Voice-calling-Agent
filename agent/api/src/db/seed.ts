import { query, pool } from "./index";
import { DEMO_TENANT, DEMO_AGENT, VENNELA_HEIGHTS_PROJECT_FACTS } from "../prompts/real_estate_prompt";
import { seedDemoBusinessProfile } from "../services/businessProfileService";

export async function seed(): Promise<void> {
  console.log("[Seed] Starting database seed...");

  // 1. Seed Demo Tenant
  await query(
    `
    INSERT INTO tenants (id, name)
    VALUES ($1, $2)
    ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name
    `,
    [DEMO_TENANT.id, DEMO_TENANT.name]
  );
  console.log(`[Seed] Seeded Tenant: ${DEMO_TENANT.name} (${DEMO_TENANT.id})`);

  // 2. Seed Demo Agent
  await query(
    `
    INSERT INTO agents (id, tenant_id, name, language_mode, voice, system_prompt, project_name, company_name, greeting_templates, project_facts)
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
    ON CONFLICT (id) DO UPDATE SET
      name = EXCLUDED.name,
      language_mode = EXCLUDED.language_mode,
      voice = EXCLUDED.voice,
      system_prompt = EXCLUDED.system_prompt,
      project_name = EXCLUDED.project_name,
      company_name = EXCLUDED.company_name,
      greeting_templates = EXCLUDED.greeting_templates,
      project_facts = EXCLUDED.project_facts
    `,
    [
      DEMO_AGENT.id,
      DEMO_AGENT.tenantId,
      DEMO_AGENT.name,
      DEMO_AGENT.languageMode,
      process.env.TTS_VOICE || DEMO_AGENT.voice || "kavitha",
      DEMO_AGENT.systemPrompt,
      DEMO_AGENT.projectName,
      DEMO_AGENT.companyName,
      JSON.stringify(DEMO_AGENT.greetingTemplates),
      VENNELA_HEIGHTS_PROJECT_FACTS,
    ]
  );
  console.log(`[Seed] Seeded Agent: ${DEMO_AGENT.name} (${DEMO_AGENT.id}) with voice ${process.env.TTS_VOICE || DEMO_AGENT.voice || "kavitha"}`);

  // 3. Seed Demo Business Profile Version and Projects (Prompt 27)
  await seedDemoBusinessProfile();
  console.log(`[Seed] Seeded Demo Business Profile for Tenant: ${DEMO_TENANT.id}`);

  console.log("[Seed] Seeding completed successfully.");
}

// Execute if run directly via CLI
if (process.argv[1]?.endsWith("seed.ts")) {
  seed()
    .then(() => pool.end())
    .catch((err) => {
      console.error("[Seed Failed]", err);
      process.exit(1);
    });
}
