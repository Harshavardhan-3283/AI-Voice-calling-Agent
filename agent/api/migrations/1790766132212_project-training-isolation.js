/**
 * Per-project Training Room profiles and immutable per-call project snapshots.
 * Isolates non-default CRM projects from overwriting the shared tenant `agents` row
 * and stores structured Training Room settings on calls and inbound numbers.
 *
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    CREATE TABLE IF NOT EXISTS project_training_profiles (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      crm_project_id VARCHAR(128) NOT NULL,
      company_name VARCHAR(255) NOT NULL,
      project_name VARCHAR(255) NOT NULL,
      agent_name VARCHAR(255) NOT NULL DEFAULT 'మాయ',
      voice VARCHAR(120),
      language_mode VARCHAR(32) NOT NULL DEFAULT 'te-IN',
      concept TEXT NOT NULL,
      welcome_message TEXT,
      training_spec_json JSONB DEFAULT '{}'::jsonb,
      updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      CONSTRAINT uq_project_training_profiles_tenant_project UNIQUE (tenant_id, crm_project_id)
    );

    CREATE INDEX IF NOT EXISTS idx_ptp_tenant_project
      ON project_training_profiles(tenant_id, crm_project_id);

    ALTER TABLE calls ADD COLUMN IF NOT EXISTS crm_project_id VARCHAR(128);
    ALTER TABLE calls ADD COLUMN IF NOT EXISTS company_name VARCHAR(255);
    ALTER TABLE calls ADD COLUMN IF NOT EXISTS project_name VARCHAR(255);
    ALTER TABLE calls ADD COLUMN IF NOT EXISTS training_spec_json JSONB;

    ALTER TABLE phone_numbers ADD COLUMN IF NOT EXISTS crm_project_id VARCHAR(128);
    ALTER TABLE phone_numbers ADD COLUMN IF NOT EXISTS training_spec_json JSONB;
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    ALTER TABLE phone_numbers DROP COLUMN IF EXISTS training_spec_json;
    ALTER TABLE phone_numbers DROP COLUMN IF EXISTS crm_project_id;

    ALTER TABLE calls DROP COLUMN IF EXISTS training_spec_json;
    ALTER TABLE calls DROP COLUMN IF EXISTS project_name;
    ALTER TABLE calls DROP COLUMN IF EXISTS company_name;
    ALTER TABLE calls DROP COLUMN IF EXISTS crm_project_id;

    DROP INDEX IF EXISTS idx_ptp_tenant_project;
    DROP TABLE IF EXISTS project_training_profiles;
  `);
};
