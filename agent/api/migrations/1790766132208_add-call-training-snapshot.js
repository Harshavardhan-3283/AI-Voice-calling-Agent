/**
 * Per-call Training Room snapshot so one project's concept is not overwritten
 * onto the shared agents row when another project is called.
 *
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    ALTER TABLE calls ADD COLUMN IF NOT EXISTS training_concept TEXT;
    ALTER TABLE calls ADD COLUMN IF NOT EXISTS training_welcome TEXT;
    ALTER TABLE calls ADD COLUMN IF NOT EXISTS training_agent_name VARCHAR(255);
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    ALTER TABLE calls DROP COLUMN IF EXISTS training_agent_name;
    ALTER TABLE calls DROP COLUMN IF EXISTS training_welcome;
    ALTER TABLE calls DROP COLUMN IF EXISTS training_concept;
  `);
};
