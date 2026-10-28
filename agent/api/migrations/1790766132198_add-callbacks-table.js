/**
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    CREATE TABLE IF NOT EXISTS callbacks (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      lead_id UUID NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
      call_id UUID REFERENCES calls(id) ON DELETE SET NULL,
      requested_for TIMESTAMPTZ NOT NULL,
      status VARCHAR(32) NOT NULL DEFAULT 'scheduled',
      attempts INTEGER NOT NULL DEFAULT 0,
      reason TEXT,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE INDEX IF NOT EXISTS idx_callbacks_lead_id ON callbacks(lead_id);
    CREATE INDEX IF NOT EXISTS idx_callbacks_status ON callbacks(status);
    CREATE INDEX IF NOT EXISTS idx_callbacks_requested_for ON callbacks(requested_for);
    CREATE INDEX IF NOT EXISTS idx_callbacks_call_id ON callbacks(call_id);
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    DROP TABLE IF EXISTS callbacks CASCADE;
  `);
};
