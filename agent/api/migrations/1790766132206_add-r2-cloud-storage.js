/**
 * Migration 1790766132206: Add Cloudflare R2 / S3 storage fields to call_recordings.
 *
 * Supports hybrid architecture:
 * - Local storage during live call
 * - Async or post-call cloud offload to Cloudflare R2 / S3
 * - Checksum verification and sync timestamp tracking
 *
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    -- Cloud storage tracking columns on call_recordings
    ALTER TABLE call_recordings
      ADD COLUMN IF NOT EXISTS storage_provider VARCHAR(32) NOT NULL DEFAULT 'local',
      ADD COLUMN IF NOT EXISTS storage_key TEXT,
      ADD COLUMN IF NOT EXISTS storage_bucket VARCHAR(128),
      ADD COLUMN IF NOT EXISTS public_url TEXT,
      ADD COLUMN IF NOT EXISTS checksum_sha256 VARCHAR(64),
      ADD COLUMN IF NOT EXISTS synced_to_r2_at TIMESTAMPTZ;

    -- Partial index to quickly find recordings that need cloud offload
    CREATE INDEX IF NOT EXISTS idx_call_recordings_unsynced_r2
      ON call_recordings (created_at ASC)
      WHERE synced_to_r2_at IS NULL AND deleted_at IS NULL AND path IS NOT NULL;

    -- Quick lookup index for storage provider and active status
    CREATE INDEX IF NOT EXISTS idx_call_recordings_provider_active
      ON call_recordings (storage_provider, deleted_at);
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    DROP INDEX IF EXISTS idx_call_recordings_provider_active;
    DROP INDEX IF EXISTS idx_call_recordings_unsynced_r2;

    ALTER TABLE call_recordings
      DROP COLUMN IF EXISTS synced_to_r2_at,
      DROP COLUMN IF EXISTS checksum_sha256,
      DROP COLUMN IF EXISTS public_url,
      DROP COLUMN IF EXISTS storage_bucket,
      DROP COLUMN IF EXISTS storage_key,
      DROP COLUMN IF EXISTS storage_provider;
  `);
};
