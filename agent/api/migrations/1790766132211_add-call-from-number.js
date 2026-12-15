/**
 * Stores per-call outbound caller ID (DID) used when placing an instant call
 * so multi-client / multi-project outbound calls use each project's own Vobiz number.
 *
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    ALTER TABLE calls ADD COLUMN IF NOT EXISTS from_number VARCHAR(32);
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    ALTER TABLE calls DROP COLUMN IF EXISTS from_number;
  `);
};
