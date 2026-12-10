/**
 * Training Room text for the DID a project receives, copied onto each inbound call.
 *
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    ALTER TABLE phone_numbers ADD COLUMN IF NOT EXISTS training_concept TEXT;
    ALTER TABLE phone_numbers ADD COLUMN IF NOT EXISTS training_welcome TEXT;
    ALTER TABLE phone_numbers ADD COLUMN IF NOT EXISTS training_agent_name VARCHAR(255);
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    ALTER TABLE phone_numbers DROP COLUMN IF EXISTS training_agent_name;
    ALTER TABLE phone_numbers DROP COLUMN IF EXISTS training_welcome;
    ALTER TABLE phone_numbers DROP COLUMN IF EXISTS training_concept;
  `);
};
