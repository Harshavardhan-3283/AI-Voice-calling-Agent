-- ==============================================================================
-- 02_indexes.sql
-- Voice Agent Platform (PostgreSQL) - Performance & Integrity Indexes
-- ==============================================================================

-- Leads Indexes
CREATE INDEX IF NOT EXISTS idx_leads_tenant_phone_created ON leads(tenant_id, phone_e164, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_leads_tenant_crm_lead_id ON leads(tenant_id, crm_lead_id);
CREATE INDEX IF NOT EXISTS idx_leads_tenant_external_ref ON leads(tenant_id, external_ref);
CREATE INDEX IF NOT EXISTS idx_leads_preferred_language ON leads(tenant_id, preferred_language);

-- Calls Indexes
CREATE INDEX IF NOT EXISTS idx_calls_tenant_started ON calls(tenant_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_calls_tenant_source_created ON calls(tenant_id, source, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_calls_language_mode ON calls(tenant_id, language_mode);
CREATE UNIQUE INDEX IF NOT EXISTS uq_calls_crm_call_id ON calls(crm_call_id) WHERE crm_call_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_calls_lead_id ON calls(lead_id);
CREATE INDEX IF NOT EXISTS idx_calls_agent_id ON calls(agent_id);

-- Callbacks Indexes
CREATE INDEX IF NOT EXISTS idx_callbacks_lead_id ON callbacks(lead_id);
CREATE INDEX IF NOT EXISTS idx_callbacks_requested ON callbacks(requested_for);
CREATE INDEX IF NOT EXISTS idx_callbacks_status ON callbacks(status);

-- Consent Logs Indexes
CREATE INDEX IF NOT EXISTS idx_consent_tenant_lead ON consent_logs(tenant_id, lead_id);

-- Call Events Indexes
CREATE INDEX IF NOT EXISTS idx_call_events_call_id ON call_events(call_id);

-- Call Recordings Indexes
CREATE INDEX IF NOT EXISTS idx_call_recordings_call_id ON call_recordings(call_id);
CREATE INDEX IF NOT EXISTS idx_call_recordings_unsynced_r2
  ON call_recordings (created_at ASC)
  WHERE synced_to_r2_at IS NULL AND deleted_at IS NULL AND path IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_call_recordings_provider_active
  ON call_recordings (storage_provider, deleted_at);

-- Call Transcript Turns Indexes
CREATE INDEX IF NOT EXISTS idx_call_transcript_turns_call_seq ON call_transcript_turns(call_id, seq);

-- CRM Outbox Indexes
CREATE INDEX IF NOT EXISTS idx_crm_outbox_status_next ON crm_events_outbox(status, next_attempt_at);
CREATE INDEX IF NOT EXISTS idx_crm_outbox_org ON crm_events_outbox(crm_org_id);
CREATE INDEX IF NOT EXISTS idx_crm_outbox_created ON crm_events_outbox(created_at DESC);

-- Business Profile & Project Indexes
CREATE INDEX IF NOT EXISTS idx_bpv_tenant_ver ON business_profile_versions(tenant_id, version DESC);
CREATE INDEX IF NOT EXISTS idx_bpv_crm_org ON business_profile_versions(crm_org_id);
CREATE INDEX IF NOT EXISTS idx_profile_projects_ver ON profile_projects(version_id);
CREATE INDEX IF NOT EXISTS idx_profile_projects_crm_proj ON profile_projects(crm_project_id);

-- Phone Numbers & Auth Indexes
CREATE INDEX IF NOT EXISTS idx_phone_numbers_tenant ON phone_numbers(tenant_id);
CREATE INDEX IF NOT EXISTS idx_api_keys_tenant_prefix ON api_keys(tenant_id, key_prefix);
CREATE INDEX IF NOT EXISTS idx_api_keys_hash ON api_keys(key_hash);

-- Demo Requests Indexes
CREATE INDEX IF NOT EXISTS idx_demo_requests_created ON demo_requests(created_at DESC);
