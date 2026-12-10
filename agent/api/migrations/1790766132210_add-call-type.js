/**
 * Stores the call origin type (`form_submission`, `manual_entry`, `bulk_call`, `callback`, `inbound`)
 * so the voice agent adapts its opening and conversation flow accurately.
 *
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    ALTER TABLE calls ADD COLUMN IF NOT EXISTS call_type VARCHAR(32);
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    ALTER TABLE calls DROP COLUMN IF EXISTS call_type;
  `);
};
