/**
 * Enable additive PostgreSQL Row-Level Security policies for multi-tenant isolation (H-07).
 * Uses session settings `app.current_tenant_id` and `app.bypass_rls` so existing
 * owner/superuser connections continue working while least-privilege app roles isolate rows.
 *
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

const TENANT_SCOPED_TABLES = [
  "agents",
  "leads",
  "calls",
  "dnc_numbers",
  "consent_logs",
  "phone_numbers",
  "api_keys",
  "crm_links",
  "business_profile_versions",
  "crm_events_outbox",
  "project_training_profiles",
];

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  for (const tbl of TENANT_SCOPED_TABLES) {
    pgm.sql(`
      ALTER TABLE IF EXISTS ${tbl} ENABLE ROW LEVEL SECURITY;
      DROP POLICY IF EXISTS voice_tenant_isolation_policy ON ${tbl};
      CREATE POLICY voice_tenant_isolation_policy ON ${tbl}
        USING (
          current_setting('app.bypass_rls', true) = 'true'
          OR tenant_id::text = NULLIF(current_setting('app.current_tenant_id', true), '')
        )
        WITH CHECK (
          current_setting('app.bypass_rls', true) = 'true'
          OR tenant_id::text = NULLIF(current_setting('app.current_tenant_id', true), '')
        );
    `);
  }

  // Child tables keyed by call_id
  for (const childTbl of ["call_events", "call_transcript_turns", "call_recordings"]) {
    pgm.sql(`
      ALTER TABLE IF EXISTS ${childTbl} ENABLE ROW LEVEL SECURITY;
      DROP POLICY IF EXISTS voice_tenant_isolation_policy ON ${childTbl};
      CREATE POLICY voice_tenant_isolation_policy ON ${childTbl}
        USING (
          current_setting('app.bypass_rls', true) = 'true'
          OR EXISTS (
            SELECT 1 FROM calls c
            WHERE c.id = ${childTbl}.call_id
              AND c.tenant_id::text = NULLIF(current_setting('app.current_tenant_id', true), '')
          )
        )
        WITH CHECK (
          current_setting('app.bypass_rls', true) = 'true'
          OR EXISTS (
            SELECT 1 FROM calls c
            WHERE c.id = ${childTbl}.call_id
              AND c.tenant_id::text = NULLIF(current_setting('app.current_tenant_id', true), '')
          )
        );
    `);
  }
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  for (const tbl of [...TENANT_SCOPED_TABLES, "call_events", "call_transcript_turns", "call_recordings"]) {
    pgm.sql(`
      DROP POLICY IF EXISTS voice_tenant_isolation_policy ON ${tbl};
      ALTER TABLE IF EXISTS ${tbl} DISABLE ROW LEVEL SECURITY;
    `);
  }
};
