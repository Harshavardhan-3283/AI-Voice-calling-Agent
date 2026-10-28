/**
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * Migration 1790766132204: Add business profile versions, projects, and call context snapshots.
 * - business_profile_versions: approved numbered snapshot of an organization's business profile
 * - profile_projects: approved project facts text and default flag per version
 * - tenants.active_profile_version_id: exactly one active profile version per organization/tenant
 * - calls.profile_version_id, calls.profile_project_id, calls.facts_hash: frozen context snapshot
 * - leads.crm_project_id: lead's target project from the CRM
 *
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    CREATE TABLE IF NOT EXISTS business_profile_versions (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      crm_org_id TEXT NOT NULL,
      version INTEGER NOT NULL,
      company_name_en TEXT NOT NULL,
      company_name_te TEXT NOT NULL,
      agent_name TEXT NOT NULL DEFAULT 'మాయ',
      call_goal VARCHAR(32) NOT NULL DEFAULT 'both',
      qualifying_questions_te JSONB NOT NULL DEFAULT '[]'::jsonb,
      never_say_te JSONB NOT NULL DEFAULT '[]'::jsonb,
      visit_hours_te TEXT,
      share_contact BOOLEAN NOT NULL DEFAULT FALSE,
      contact_te TEXT,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      published_by TEXT,
      CONSTRAINT uq_business_profile_versions_org_ver UNIQUE (crm_org_id, version)
    );

    CREATE INDEX IF NOT EXISTS idx_bpv_tenant_ver ON business_profile_versions(tenant_id, version DESC);
    CREATE INDEX IF NOT EXISTS idx_bpv_crm_org ON business_profile_versions(crm_org_id);

    CREATE TABLE IF NOT EXISTS profile_projects (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      version_id UUID NOT NULL REFERENCES business_profile_versions(id) ON DELETE CASCADE,
      crm_project_id VARCHAR(128) NOT NULL,
      name_en TEXT NOT NULL,
      name_te TEXT NOT NULL,
      facts_te TEXT NOT NULL,
      is_default BOOLEAN NOT NULL DEFAULT FALSE
    );

    CREATE INDEX IF NOT EXISTS idx_profile_projects_ver ON profile_projects(version_id);
    CREATE INDEX IF NOT EXISTS idx_profile_projects_crm_proj ON profile_projects(crm_project_id);

    ALTER TABLE tenants ADD COLUMN IF NOT EXISTS active_profile_version_id UUID REFERENCES business_profile_versions(id) ON DELETE SET NULL;

    ALTER TABLE calls ADD COLUMN IF NOT EXISTS profile_version_id UUID REFERENCES business_profile_versions(id) ON DELETE SET NULL;
    ALTER TABLE calls ADD COLUMN IF NOT EXISTS profile_project_id UUID REFERENCES profile_projects(id) ON DELETE SET NULL;
    ALTER TABLE calls ADD COLUMN IF NOT EXISTS facts_hash VARCHAR(64);

    ALTER TABLE leads ADD COLUMN IF NOT EXISTS crm_project_id VARCHAR(128);
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    ALTER TABLE leads DROP COLUMN IF EXISTS crm_project_id;
    ALTER TABLE calls DROP COLUMN IF EXISTS facts_hash;
    ALTER TABLE calls DROP COLUMN IF EXISTS profile_project_id;
    ALTER TABLE calls DROP COLUMN IF EXISTS profile_version_id;
    ALTER TABLE tenants DROP COLUMN IF EXISTS active_profile_version_id;
    DROP TABLE IF EXISTS profile_projects;
    DROP TABLE IF EXISTS business_profile_versions;
  `);
};
