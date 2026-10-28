/**
 * Migration 1790766132207: Add multilingual support columns to leads and calls.
 *
 * Adds:
 * - leads.preferred_language: Target spoken language for the lead (e.g. te-IN, hi-IN, kn-IN, en-IN)
 * - calls.language_mode: Target spoken language for the call session
 *
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    ALTER TABLE leads
      ADD COLUMN IF NOT EXISTS preferred_language VARCHAR(50);

    CREATE INDEX IF NOT EXISTS idx_leads_preferred_language
      ON leads (tenant_id, preferred_language);

    ALTER TABLE calls
      ADD COLUMN IF NOT EXISTS language_mode VARCHAR(50);

    CREATE INDEX IF NOT EXISTS idx_calls_language_mode
      ON calls (tenant_id, language_mode);
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    DROP INDEX IF EXISTS idx_calls_language_mode;
    ALTER TABLE calls DROP COLUMN IF EXISTS language_mode;

    DROP INDEX IF EXISTS idx_leads_preferred_language;
    ALTER TABLE leads DROP COLUMN IF EXISTS preferred_language;
  `);
};
