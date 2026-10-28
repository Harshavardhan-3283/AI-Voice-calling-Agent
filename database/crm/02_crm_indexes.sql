-- ==============================================================================
-- 02_crm_indexes.sql
-- CRM & Super Admin Portal Performance & Unique Indexes
-- Compatible with SQLite and PostgreSQL
-- ==============================================================================

-- API Keys
CREATE INDEX IF NOT EXISTS ix_api_keys_active ON api_keys (active);
CREATE INDEX IF NOT EXISTS ix_api_keys_key_hash ON api_keys (key_hash);
CREATE INDEX IF NOT EXISTS ix_api_keys_key_prefix ON api_keys (key_prefix);
CREATE INDEX IF NOT EXISTS ix_api_keys_organization_id ON api_keys (organization_id);

-- Applications (Form Submissions)
CREATE UNIQUE INDEX IF NOT EXISTS ix_applications_event_id ON applications (event_id);
CREATE INDEX IF NOT EXISTS ix_applications_organization_id ON applications (organization_id);
CREATE INDEX IF NOT EXISTS ix_applications_phone ON applications (phone);

-- Business Profiles & Projects
CREATE UNIQUE INDEX IF NOT EXISTS ix_business_profiles_organization_id ON business_profiles (organization_id);
CREATE INDEX IF NOT EXISTS ix_business_profile_projects_profile_id ON business_profile_projects (profile_id);

-- Call Jobs (Queue Worker)
CREATE INDEX IF NOT EXISTS ix_call_jobs_organization_id ON call_jobs (organization_id);
CREATE INDEX IF NOT EXISTS ix_call_jobs_status ON call_jobs (status);
CREATE UNIQUE INDEX IF NOT EXISTS ix_call_jobs_idempotency_key ON call_jobs (idempotency_key);
CREATE INDEX IF NOT EXISTS ix_call_jobs_next_attempt_at ON call_jobs (next_attempt_at);
CREATE INDEX IF NOT EXISTS ix_call_jobs_batch_id ON call_jobs (batch_id);
CREATE INDEX IF NOT EXISTS ix_call_jobs_lead_id ON call_jobs (lead_id);

-- Call Sessions
CREATE UNIQUE INDEX IF NOT EXISTS ix_call_sessions_idempotency_key ON call_sessions (idempotency_key);
CREATE UNIQUE INDEX IF NOT EXISTS ix_call_sessions_voice_call_id ON call_sessions (voice_call_id);
CREATE INDEX IF NOT EXISTS ix_call_sessions_organization_id ON call_sessions (organization_id);
CREATE INDEX IF NOT EXISTS ix_call_sessions_started_at ON call_sessions (started_at DESC);
CREATE INDEX IF NOT EXISTS ix_call_sessions_status ON call_sessions (status);

-- Conversation Messages
CREATE INDEX IF NOT EXISTS ix_conversation_messages_call_session ON conversation_messages (call_session_id);

-- Leads
CREATE INDEX IF NOT EXISTS ix_leads_organization_id ON leads (organization_id);
CREATE INDEX IF NOT EXISTS ix_leads_phone ON leads (phone);
CREATE INDEX IF NOT EXISTS ix_leads_is_dnc ON leads (is_dnc);
CREATE UNIQUE INDEX IF NOT EXISTS ix_leads_idempotency_key ON leads (idempotency_key);
CREATE INDEX IF NOT EXISTS ix_leads_preferred_lang ON leads (preferred_language);

-- Billing & Payment Periods
CREATE INDEX IF NOT EXISTS ix_client_payment_periods_organization_id ON client_payment_periods (organization_id);
CREATE INDEX IF NOT EXISTS ix_invoices_organization_id ON invoices (organization_id);
CREATE INDEX IF NOT EXISTS ix_rate_history_organization_id ON rate_history (organization_id);

-- CRM Profile Versions
CREATE INDEX IF NOT EXISTS ix_crm_profile_versions_organization_id ON crm_profile_versions (organization_id);

-- DNC & Audit Logs
CREATE INDEX IF NOT EXISTS ix_dnc_audit_logs_organization_id ON dnc_audit_logs (organization_id);
CREATE INDEX IF NOT EXISTS ix_dnc_audit_logs_phone ON dnc_audit_logs (phone);
CREATE INDEX IF NOT EXISTS ix_audit_logs_organization_id ON audit_logs (organization_id);
CREATE INDEX IF NOT EXISTS ix_audit_logs_created_at ON audit_logs (created_at DESC);

-- Follow Up System
CREATE UNIQUE INDEX IF NOT EXISTS ix_follow_up_settings_organization_id ON follow_up_settings (organization_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_follow_up_messages_idempotency_key ON follow_up_messages (idempotency_key);
CREATE INDEX IF NOT EXISTS ix_follow_up_messages_organization_id ON follow_up_messages (organization_id);
CREATE INDEX IF NOT EXISTS ix_follow_up_messages_lead_id ON follow_up_messages (lead_id);
CREATE INDEX IF NOT EXISTS ix_follow_up_messages_call_session_id ON follow_up_messages (call_session_id);
CREATE INDEX IF NOT EXISTS ix_follow_up_messages_provider_message_id ON follow_up_messages (provider_message_id);

-- Integrations & Knowledge
CREATE INDEX IF NOT EXISTS ix_integration_configs_provider ON integration_configs (provider);
CREATE INDEX IF NOT EXISTS ix_knowledge_docs_org ON knowledge_documents (organization_id);
CREATE INDEX IF NOT EXISTS ix_webhook_events_org ON webhook_events (organization_id);
