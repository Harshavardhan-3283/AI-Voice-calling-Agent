/**
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * phone_numbers maps an ExoPhone (E.164) to the tenant and agent that own it.
 * Inbound streams select tenant/agent from the "to" number; outbound calls use an
 * outbound_enabled number of the lead's tenant as CallerId.
 *
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    CREATE TABLE IF NOT EXISTS phone_numbers (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      e164 VARCHAR(32) NOT NULL,
      tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      agent_id UUID REFERENCES agents(id) ON DELETE SET NULL,
      label VARCHAR(255),
      inbound_enabled BOOLEAN NOT NULL DEFAULT TRUE,
      outbound_enabled BOOLEAN NOT NULL DEFAULT TRUE,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      CONSTRAINT uq_phone_numbers_e164 UNIQUE (e164)
    );

    CREATE INDEX IF NOT EXISTS idx_phone_numbers_tenant ON phone_numbers(tenant_id);
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    DROP TABLE IF EXISTS phone_numbers CASCADE;
  `);
};
