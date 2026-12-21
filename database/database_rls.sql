-- =============================================================================
-- database_rls.sql — CRM Portal PostgreSQL Row-Level Security & Least Privilege (H-07)
--
-- Creates non-superuser application role `crm_app_user` and enables tenant
-- isolation policies keyed off session settings:
--   app.current_org_id  (e.g. SELECT set_config('app.current_org_id', '<org_id>', true))
--   app.bypass_rls      ('true' only for verified platform AdminUser queries)
--
-- Note: Safe & idempotent. Does not drop existing tables or rows.
-- =============================================================================

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'crm_app_user') THEN
    CREATE ROLE crm_app_user LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO crm_app_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO crm_app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO crm_app_user;

-- Direct organization_id multi-tenant tables
DO $$
DECLARE
  tbl TEXT;
  org_tables TEXT[] := ARRAY[
    'api_keys',
    'business_profiles',
    'calling_settings',
    'client_payment_periods',
    'client_roles',
    'crm_profile_versions',
    'dnc_audit_logs',
    'follow_up_settings',
    'invoices',
    'projects',
    'rate_history',
    'permission_history',
    'agent_configs',
    'business_profile_projects',
    'knowledge_documents',
    'leads',
    'users',
    'call_jobs',
    'call_sessions',
    'applications',
    'appointments'
  ];
BEGIN
  FOREACH tbl IN ARRAY org_tables LOOP
    IF EXISTS (
      SELECT 1 FROM information_schema.tables
      WHERE table_schema = 'public' AND table_name = tbl
    ) THEN
      EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', tbl);
      EXECUTE format('DROP POLICY IF EXISTS tenant_isolation_policy ON %I', tbl);
      EXECUTE format(
        'CREATE POLICY tenant_isolation_policy ON %I ' ||
        'USING (current_setting(''app.bypass_rls'', true) = ''true'' ' ||
        'OR organization_id = NULLIF(current_setting(''app.current_org_id'', true), '''')) ' ||
        'WITH CHECK (current_setting(''app.bypass_rls'', true) = ''true'' ' ||
        'OR organization_id = NULLIF(current_setting(''app.current_org_id'', true), ''''))',
        tbl
      );
    END IF;
  END LOOP;
END
$$;

-- organizations table keyed by id
ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation_policy ON organizations;
CREATE POLICY tenant_isolation_policy ON organizations
  USING (
    current_setting('app.bypass_rls', true) = 'true'
    OR id = NULLIF(current_setting('app.current_org_id', true), '')
  )
  WITH CHECK (
    current_setting('app.bypass_rls', true) = 'true'
    OR id = NULLIF(current_setting('app.current_org_id', true), '')
  );

-- Call-child tables scoped via call_sessions.organization_id
DO $$
DECLARE
  child_tbl TEXT;
  call_child_tables TEXT[] := ARRAY[
    'call_outcome_intelligence',
    'call_recordings',
    'conversation_messages',
    'follow_up_messages'
  ];
BEGIN
  FOREACH child_tbl IN ARRAY call_child_tables LOOP
    IF EXISTS (
      SELECT 1 FROM information_schema.tables
      WHERE table_schema = 'public' AND table_name = child_tbl
    ) THEN
      EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', child_tbl);
      EXECUTE format('DROP POLICY IF EXISTS tenant_isolation_policy ON %I', child_tbl);
      EXECUTE format(
        'CREATE POLICY tenant_isolation_policy ON %I ' ||
        'USING (current_setting(''app.bypass_rls'', true) = ''true'' ' ||
        'OR EXISTS (SELECT 1 FROM call_sessions cs WHERE cs.id = %I.call_session_id ' ||
        'AND cs.organization_id = NULLIF(current_setting(''app.current_org_id'', true), ''''))) ' ||
        'WITH CHECK (current_setting(''app.bypass_rls'', true) = ''true'' ' ||
        'OR EXISTS (SELECT 1 FROM call_sessions cs WHERE cs.id = %I.call_session_id ' ||
        'AND cs.organization_id = NULLIF(current_setting(''app.current_org_id'', true), '''')))',
        child_tbl, child_tbl, child_tbl
      );
    END IF;
  END LOOP;
END
$$;
