/**
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * Migration 1790766132205: Add crm_events_outbox table for reliable webhook event delivery.
 *
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    CREATE TABLE IF NOT EXISTS crm_events_outbox (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      crm_org_id VARCHAR(64) NOT NULL,
      tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      event_type VARCHAR(64) NOT NULL,
      payload JSONB NOT NULL,
      status VARCHAR(32) NOT NULL DEFAULT 'pending',
      attempts INTEGER NOT NULL DEFAULT 0,
      max_attempts INTEGER NOT NULL DEFAULT 5,
      next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      delivered_at TIMESTAMPTZ,
      dead_at TIMESTAMPTZ,
      last_error TEXT,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE INDEX IF NOT EXISTS idx_crm_outbox_status_next ON crm_events_outbox(status, next_attempt_at);
    CREATE INDEX IF NOT EXISTS idx_crm_outbox_org ON crm_events_outbox(crm_org_id);
    CREATE INDEX IF NOT EXISTS idx_crm_outbox_created ON crm_events_outbox(created_at DESC);
  `);
};

export const down = (pgm) => {
  pgm.sql(`
    DROP TABLE IF EXISTS crm_events_outbox;
  `);
};
