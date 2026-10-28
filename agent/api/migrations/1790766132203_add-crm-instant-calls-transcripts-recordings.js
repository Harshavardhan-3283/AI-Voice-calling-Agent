/**
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * CRM instant calls (service API /service), live transcript and call recordings:
 * - crm_links: CRM organization id -> tenant (X-Crm-Org-Id header of service calls)
 * - leads.crm_lead_id, calls.crm_call_id (idempotency key of an instant call), calls.source
 *   ('dialer' for existing rows; 'crm_instant' for calls placed from the CRM)
 * - call_transcript_turns: one row per completed turn, written while the call runs
 * - call_recordings: stereo recording (customer left, agent right); path is relative to RECORDINGS_DIR
 *
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    CREATE TABLE IF NOT EXISTS crm_links (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      crm_org_id TEXT NOT NULL,
      tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      CONSTRAINT uq_crm_links_crm_org_id UNIQUE (crm_org_id)
    );

    ALTER TABLE leads ADD COLUMN IF NOT EXISTS crm_lead_id VARCHAR(128);
    CREATE INDEX IF NOT EXISTS idx_leads_tenant_crm_lead_id ON leads(tenant_id, crm_lead_id);

    ALTER TABLE calls ADD COLUMN IF NOT EXISTS crm_call_id VARCHAR(128);
    CREATE UNIQUE INDEX IF NOT EXISTS uq_calls_crm_call_id ON calls(crm_call_id) WHERE crm_call_id IS NOT NULL;
    ALTER TABLE calls ADD COLUMN IF NOT EXISTS source VARCHAR(32) NOT NULL DEFAULT 'dialer';
    CREATE INDEX IF NOT EXISTS idx_calls_tenant_source_created ON calls(tenant_id, source, created_at DESC);

    CREATE TABLE IF NOT EXISTS call_transcript_turns (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      call_id UUID NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
      seq INTEGER NOT NULL,
      speaker VARCHAR(16) NOT NULL CHECK (speaker IN ('agent', 'customer')),
      text TEXT NOT NULL,
      started_ms INTEGER,
      ended_ms INTEGER,
      interrupted BOOLEAN NOT NULL DEFAULT FALSE,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      CONSTRAINT uq_call_transcript_turns_call_seq UNIQUE (call_id, seq)
    );

    CREATE TABLE IF NOT EXISTS call_recordings (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      call_id UUID NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
      path TEXT,
      format VARCHAR(8),
      duration_ms INTEGER,
      size_bytes BIGINT,
      channels SMALLINT,
      notice_played BOOLEAN NOT NULL DEFAULT FALSE,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      deleted_at TIMESTAMPTZ,
      CONSTRAINT uq_call_recordings_call UNIQUE (call_id)
    );
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    DROP TABLE IF EXISTS call_recordings;
    DROP TABLE IF EXISTS call_transcript_turns;
    DROP INDEX IF EXISTS idx_calls_tenant_source_created;
    ALTER TABLE calls DROP COLUMN IF EXISTS source;
    DROP INDEX IF EXISTS uq_calls_crm_call_id;
    ALTER TABLE calls DROP COLUMN IF EXISTS crm_call_id;
    DROP INDEX IF EXISTS idx_leads_tenant_crm_lead_id;
    ALTER TABLE leads DROP COLUMN IF EXISTS crm_lead_id;
    DROP TABLE IF EXISTS crm_links;
  `);
};
