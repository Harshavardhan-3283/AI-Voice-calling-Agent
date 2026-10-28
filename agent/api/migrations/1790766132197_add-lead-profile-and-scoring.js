/**
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    ALTER TABLE leads
    ADD COLUMN IF NOT EXISTS profile JSONB DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS score TEXT,
    ADD COLUMN IF NOT EXISTS score_reasons JSONB DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS last_summary TEXT,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    ALTER TABLE leads
    DROP COLUMN IF EXISTS profile,
    DROP COLUMN IF EXISTS score,
    DROP COLUMN IF EXISTS score_reasons,
    DROP COLUMN IF EXISTS last_summary,
    DROP COLUMN IF EXISTS updated_at;
  `);
};
