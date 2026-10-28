/**
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * Per-client configuration and access:
 * - tenants.external_ref: the CRM organization id (onboarding via PUT /crm/v1/tenants/:ref)
 * - agents.project_facts: client-provided business/project facts for the {project_facts} prompt slot
 * - leads.external_ref: the CRM lead id (idempotent dials, results sent back to the CRM)
 * - api_keys: per-client keys for lead intake; only a sha256 hash is stored
 *
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    ALTER TABLE tenants ADD COLUMN IF NOT EXISTS external_ref VARCHAR(128);
    CREATE UNIQUE INDEX IF NOT EXISTS uq_tenants_external_ref ON tenants(external_ref) WHERE external_ref IS NOT NULL;

    ALTER TABLE agents ADD COLUMN IF NOT EXISTS project_facts TEXT;
    ALTER TABLE agents ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

    ALTER TABLE leads ADD COLUMN IF NOT EXISTS external_ref VARCHAR(128);
    CREATE INDEX IF NOT EXISTS idx_leads_tenant_external_ref ON leads(tenant_id, external_ref);

    CREATE TABLE IF NOT EXISTS api_keys (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      label VARCHAR(255) NOT NULL,
      key_prefix VARCHAR(16) NOT NULL,
      key_hash CHAR(64) NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      last_used_at TIMESTAMPTZ,
      revoked_at TIMESTAMPTZ,
      CONSTRAINT uq_api_keys_hash UNIQUE (key_hash)
    );
    CREATE INDEX IF NOT EXISTS idx_api_keys_tenant ON api_keys(tenant_id);
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    DROP TABLE IF EXISTS api_keys;
    DROP INDEX IF EXISTS idx_leads_tenant_external_ref;
    ALTER TABLE leads DROP COLUMN IF EXISTS external_ref;
    ALTER TABLE agents DROP COLUMN IF EXISTS updated_at;
    ALTER TABLE agents DROP COLUMN IF EXISTS project_facts;
    DROP INDEX IF EXISTS uq_tenants_external_ref;
    ALTER TABLE tenants DROP COLUMN IF EXISTS external_ref;
  `);
};
