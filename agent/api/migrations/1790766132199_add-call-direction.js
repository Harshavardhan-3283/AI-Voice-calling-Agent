/**
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    ALTER TABLE calls
    ADD COLUMN IF NOT EXISTS direction VARCHAR(50) NOT NULL DEFAULT 'outbound';

    CREATE INDEX IF NOT EXISTS idx_calls_direction ON calls(direction);
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    DROP INDEX IF EXISTS idx_calls_direction;
    ALTER TABLE calls DROP COLUMN IF EXISTS direction;
  `);
};
