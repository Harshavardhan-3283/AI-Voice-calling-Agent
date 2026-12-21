-- =============================================================================
-- database.sql  —  CRM Portal (PostgreSQL: voice_crm)
-- Fresh schema only: every column lives in its CREATE TABLE (no ALTER ADD list).
-- No seed / demo data. No duplicate schema files.
--
-- ORM mirror : backend/app/models/models.py
-- Apply      : python backend/scripts/setup_postgres_crm.py [--drop]
--              or ./database/setup_crm.sh
--              or: psql -h 127.0.0.1 -U postgres -d voice_crm -f database/database.sql
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

SET client_encoding = 'UTF8';
SET timezone = 'UTC';

-- ------------------------------------------------------------------------------
-- TABLE: admin_users
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS admin_users (
	id VARCHAR(64) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	email VARCHAR(255) NOT NULL, 
	password_hash VARCHAR(255), 
	role VARCHAR(64), 
	status VARCHAR(32), 
	last_login TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	UNIQUE (email)
);


-- ------------------------------------------------------------------------------
-- TABLE: audit_logs
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_logs (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64), 
	user_id VARCHAR(64), 
	user_name VARCHAR(128), 
	action VARCHAR(128) NOT NULL, 
	module VARCHAR(64), 
	client_name VARCHAR(255), 
	previous_value TEXT, 
	new_value TEXT, 
	details JSON, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id)
);


-- ------------------------------------------------------------------------------
-- TABLE: finance_rates (LEGACY — Finance Setup UI removed)
-- Master Creations now writes rate_per_minute on organizations directly.
-- Kept only for historical rate-catalog rows (not used by new onboarding).
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS finance_rates (
	id VARCHAR(64) NOT NULL, 
	service_name VARCHAR(128), 
	billing_unit VARCHAR(32), 
	client_rate FLOAT, 
	internal_cost FLOAT, 
	description TEXT, 
	effective_from TIMESTAMP WITHOUT TIME ZONE, 
	effective_until TIMESTAMP WITHOUT TIME ZONE, 
	status VARCHAR(32), 
	created_by VARCHAR(128), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id)
);


-- ------------------------------------------------------------------------------
-- TABLE: integration_configs
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS integration_configs (
	id VARCHAR(64) NOT NULL, 
	category VARCHAR(64) NOT NULL, 
	provider VARCHAR(128) NOT NULL, 
	status VARCHAR(32), 
	config_masked JSON, 
	config_secrets JSON, 
	is_enabled BOOLEAN, 
	last_checked TIMESTAMP WITHOUT TIME ZONE, 
	usage_stats JSON, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id)
);


-- ------------------------------------------------------------------------------
-- TABLE: organizations
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS organizations (
	id VARCHAR(64) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	slug VARCHAR(100) NOT NULL, 
	api_key VARCHAR(128), 
	industry VARCHAR(128), 
	address TEXT, 
	plan_tier VARCHAR(32), 
	billing_mode VARCHAR(32), 
	rate_per_minute FLOAT, 
	included_minutes INTEGER, 
	monthly_budget_inr FLOAT, 
	daily_call_quota INTEGER, 
	concurrency_limit INTEGER, 
	daily_spend_limit FLOAT, 
	monthly_spend_limit FLOAT, 
	billing_status VARCHAR(32), 
	status VARCHAR(32), 
	contact_name VARCHAR(255), 
	contact_email VARCHAR(255), 
	contact_phone VARCHAR(32), 
	receiving_phone_number VARCHAR(32), 
	website_url VARCHAR(512), 
	logo_url VARCHAR(512), 
	timezone VARCHAR(64), 
	business_hours_start VARCHAR(10), 
	business_hours_end VARCHAR(10), 
	is_access_approved BOOLEAN, 
	subscription_status VARCHAR(32), 
	subscription_activated_at TIMESTAMP WITHOUT TIME ZONE, 
	auto_call_new_leads BOOLEAN, 
	auto_call_delay_seconds INTEGER, 
	auto_call_sources JSON, 
	platform_permissions JSON, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	UNIQUE (slug), 
	UNIQUE (api_key)
);

-- NOTE: business_type and selected_rate_id were removed from organizations.
-- Rate is entered at Master Creations into rate_per_minute.
-- Finance Setup UI removed. finance_rates is legacy catalog only (optional).


-- ------------------------------------------------------------------------------
-- TABLE: webhook_events
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS webhook_events (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64), 
	event_type VARCHAR(64) NOT NULL, 
	provider VARCHAR(64), 
	payload JSON, 
	status VARCHAR(32), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id)
);


-- ------------------------------------------------------------------------------
-- TABLE: api_keys
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS api_keys (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	project_id VARCHAR(64), 
	name VARCHAR(128) NOT NULL, 
	key_type VARCHAR(32), 
	key_prefix VARCHAR(32) NOT NULL, 
	key_hash VARCHAR(128) NOT NULL, 
	encrypted_raw_key TEXT, 
	scopes JSON, 
	allowed_origins JSON, 
	active BOOLEAN, 
	created_by VARCHAR(64), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	last_used_at TIMESTAMP WITHOUT TIME ZONE, 
	revoked_at TIMESTAMP WITHOUT TIME ZONE, 
	expires_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);

CREATE INDEX IF NOT EXISTS ix_api_keys_key_prefix ON api_keys (key_prefix);
CREATE INDEX IF NOT EXISTS ix_api_keys_organization_id ON api_keys (organization_id);
CREATE INDEX IF NOT EXISTS ix_api_keys_project_id ON api_keys (project_id);

-- ------------------------------------------------------------------------------
-- TABLE: business_profiles
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS business_profiles (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	business_name_en VARCHAR(255) NOT NULL, 
	business_name_te VARCHAR(255), 
	about_en TEXT, 
	service_areas TEXT, 
	agent_name VARCHAR(64), 
	call_goal VARCHAR(32), 
	visit_hours_text TEXT, 
	free_pickup_text TEXT, 
	qualifying_questions_en JSON, 
	never_say_en JSON, 
	share_contact BOOLEAN, 
	sales_contact_name VARCHAR(255), 
	sales_contact_phone VARCHAR(32), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_business_profiles_organization_id ON business_profiles (organization_id);

-- ------------------------------------------------------------------------------
-- TABLE: calling_settings
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS calling_settings (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	auto_call_failed_attempts BOOLEAN, 
	retry_delay_minutes INTEGER, 
	max_retry_attempts INTEGER, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_calling_settings_organization_id ON calling_settings (organization_id);

-- ------------------------------------------------------------------------------
-- TABLE: client_payment_periods
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS client_payment_periods (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	period_mode VARCHAR(16) NOT NULL, 
	period_key VARCHAR(32) NOT NULL, 
	status VARCHAR(16), 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_by VARCHAR(128), 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE INDEX IF NOT EXISTS ix_client_payment_periods_organization_id ON client_payment_periods (organization_id);

-- ------------------------------------------------------------------------------
-- TABLE: client_roles
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS client_roles (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	description TEXT, 
	permissions JSON, 
	is_system BOOLEAN, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE INDEX IF NOT EXISTS ix_client_roles_organization_id ON client_roles (organization_id);

-- ------------------------------------------------------------------------------
-- TABLE: crm_profile_versions
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS crm_profile_versions (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	version INTEGER NOT NULL, 
	published_by VARCHAR(255), 
	published_at TIMESTAMP WITHOUT TIME ZONE, 
	project_count INTEGER, 
	facts_hash VARCHAR(128), 
	snapshot JSON, 
	status VARCHAR(32), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE INDEX IF NOT EXISTS ix_crm_profile_versions_organization_id ON crm_profile_versions (organization_id);

-- ------------------------------------------------------------------------------
-- TABLE: dnc_audit_logs
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dnc_audit_logs (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	phone VARCHAR(32) NOT NULL, 
	action VARCHAR(16) NOT NULL, 
	reason TEXT, 
	actor_type VARCHAR(32), 
	actor_id VARCHAR(64), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE INDEX IF NOT EXISTS ix_dnc_audit_logs_phone ON dnc_audit_logs (phone);
CREATE INDEX IF NOT EXISTS ix_dnc_audit_logs_organization_id ON dnc_audit_logs (organization_id);

-- ------------------------------------------------------------------------------
-- TABLE: follow_up_settings
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS follow_up_settings (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	enabled BOOLEAN, 
	preferred_channel VARCHAR(32), 
	brochure_pdf_url VARCHAR(1024), 
	website_url VARCHAR(1024), 
	maps_url VARCHAR(1024), 
	site_visit_address TEXT, 
	rule_interested_send_brochure BOOLEAN, 
	rule_appointment_send_confirmation BOOLEAN, 
	rule_site_visit_send_location BOOLEAN, 
	require_messaging_consent BOOLEAN, 
	templates JSON, 
	whatsapp_phone_number_id VARCHAR(128), 
	whatsapp_business_account_id VARCHAR(128), 
	whatsapp_configured BOOLEAN, 
	sms_provider VARCHAR(32), 
	sms_sender_id VARCHAR(64), 
	sms_configured BOOLEAN, 
	secrets JSON, 
	test_phone VARCHAR(32), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_follow_up_settings_organization_id ON follow_up_settings (organization_id);

-- ------------------------------------------------------------------------------
-- TABLE: invoices
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS invoices (
	id VARCHAR(64) NOT NULL, 
	invoice_number VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	billing_period_start TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	billing_period_end TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	total_calls INTEGER, 
	total_minutes FLOAT, 
	rate_applied FLOAT, 
	usage_charge FLOAT, 
	additional_charges FLOAT, 
	discount FLOAT, 
	tax FLOAT, 
	final_amount FLOAT, 
	status VARCHAR(32), 
	notes TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	UNIQUE (invoice_number), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);


-- ------------------------------------------------------------------------------
-- TABLE: projects
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS projects (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	code VARCHAR(64), 
	description TEXT, 
	location VARCHAR(255), 
	status VARCHAR(32), 
	is_default BOOLEAN, 
	receiving_phone_number VARCHAR(32), 
	website_url VARCHAR(512), 
	color VARCHAR(16), 
	avatar VARCHAR(64), 
	training_profile JSON, 
	industry_vertical VARCHAR(64) DEFAULT 'REAL_ESTATE', 
	offering_metadata JSON, 
	qualification_schema JSON, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE INDEX IF NOT EXISTS ix_projects_code ON projects (code);
CREATE INDEX IF NOT EXISTS ix_projects_organization_id ON projects (organization_id);

-- ------------------------------------------------------------------------------
-- TABLE: rate_history
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS rate_history (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	rate_per_minute FLOAT NOT NULL, 
	previous_rate FLOAT, 
	effective_from TIMESTAMP WITHOUT TIME ZONE, 
	changed_by VARCHAR(128), 
	notes TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE INDEX IF NOT EXISTS ix_rate_history_organization_id ON rate_history (organization_id);

-- ------------------------------------------------------------------------------
-- TABLE: permission_history
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS permission_history (
	id VARCHAR(64) NOT NULL,
	organization_id VARCHAR(64) NOT NULL,
	previous_permissions JSON,
	current_permissions JSON NOT NULL,
	previous_rate FLOAT,
	current_rate FLOAT,
	effective_from TIMESTAMP WITHOUT TIME ZONE,
	changed_by VARCHAR(128),
	notes TEXT,
	created_at TIMESTAMP WITHOUT TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE INDEX IF NOT EXISTS ix_permission_history_organization_id ON permission_history (organization_id);
CREATE INDEX IF NOT EXISTS ix_permission_history_effective_from ON permission_history (organization_id, effective_from DESC);

-- ------------------------------------------------------------------------------
-- TABLE: agent_configs
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent_configs (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	project_id VARCHAR(64), 
	name VARCHAR(128), 
	language VARCHAR(32), 
	voice_id VARCHAR(64), 
	greeting_text TEXT, 
	greeting_text_en TEXT, 
	system_instructions TEXT, 
	max_call_duration_seconds INTEGER, 
	max_retries INTEGER, 
	retry_interval_minutes INTEGER, 
	business_hours_only BOOLEAN, 
	allowed_start_time VARCHAR(10), 
	allowed_end_time VARCHAR(10), 
	recording_enabled BOOLEAN, 
	retention_days INTEGER, 
	consent_announcement_enabled BOOLEAN, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);

CREATE INDEX IF NOT EXISTS ix_agent_configs_project_id ON agent_configs (project_id);

-- ------------------------------------------------------------------------------
-- TABLE: business_profile_projects
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS business_profile_projects (
	id VARCHAR(64) NOT NULL, 
	profile_id VARCHAR(64) NOT NULL, 
	crm_project_id VARCHAR(128), 
	project_name_en VARCHAR(255) NOT NULL, 
	project_name_te VARCHAR(255), 
	location_en TEXT, 
	nearby_places_en TEXT, 
	unit_types JSON, 
	price_text_en TEXT, 
	approvals_text_en TEXT, 
	possession_text_en TEXT, 
	amenities_en TEXT, 
	loan_text_en TEXT, 
	booking_amount_text_en TEXT, 
	maintenance_text_en TEXT, 
	parking_and_power_text_en TEXT, 
	extra_facts_en JSON, 
	is_default BOOLEAN, 
	facts_te TEXT, 
	english_lines JSON, 
	order_index INTEGER, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(profile_id) REFERENCES business_profiles (id)
);

CREATE INDEX IF NOT EXISTS ix_business_profile_projects_profile_id ON business_profile_projects (profile_id);

-- ------------------------------------------------------------------------------
-- TABLE: knowledge_documents
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS knowledge_documents (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	project_id VARCHAR(64), 
	title VARCHAR(255) NOT NULL, 
	doc_type VARCHAR(32), 
	content TEXT NOT NULL, 
	source_url VARCHAR(512), 
	status VARCHAR(32), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);

CREATE INDEX IF NOT EXISTS ix_knowledge_documents_project_id ON knowledge_documents (project_id);

-- ------------------------------------------------------------------------------
-- TABLE: leads
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS leads (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	project_id VARCHAR(64), 
	name VARCHAR(255) NOT NULL, 
	phone VARCHAR(32) NOT NULL, 
	email VARCHAR(255), 
	company VARCHAR(255), 
	requirement TEXT, 
	source VARCHAR(64), 
	status VARCHAR(64), 
	preferred_language VARCHAR(32), 
	custom_fields JSON, 
	extracted_data JSON, 
	industry_vertical VARCHAR(64), 
	idempotency_key VARCHAR(128), 
	is_dnc BOOLEAN, 
	dnc_reason VARCHAR(255), 
	dnc_at TIMESTAMP WITHOUT TIME ZONE, 
	consent_text TEXT, 
	consent_hash VARCHAR(64), 
	consent_timestamp TIMESTAMP WITHOUT TIME ZONE, 
	consent_ip_hash VARCHAR(64), 
	consent_user_agent VARCHAR(512), 
	last_called_at TIMESTAMP WITHOUT TIME ZONE, 
	call_status VARCHAR(64), 
	call_skip_reason VARCHAR(64), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_leads_idempotency_key ON leads (idempotency_key);
CREATE INDEX IF NOT EXISTS ix_leads_project_id ON leads (project_id);
CREATE INDEX IF NOT EXISTS ix_leads_phone ON leads (phone);
CREATE INDEX IF NOT EXISTS ix_leads_is_dnc ON leads (is_dnc);

-- ------------------------------------------------------------------------------
-- TABLE: users
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	email VARCHAR(255) NOT NULL, 
	role VARCHAR(32), 
	phone VARCHAR(32), 
	status VARCHAR(32), 
	client_role_id VARCHAR(64), 
	permission_overrides JSON, 
	avatar_url VARCHAR(512), 
	password_hash VARCHAR(255), 
	google_sub VARCHAR(255), 
	google_issuer VARCHAR(255), 
	must_change_password BOOLEAN, 
	password_changed_at TIMESTAMP WITHOUT TIME ZONE, 
	last_login TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	UNIQUE (email), 
	FOREIGN KEY(client_role_id) REFERENCES client_roles (id)
);

CREATE INDEX IF NOT EXISTS ix_users_client_role_id ON users (client_role_id);
CREATE INDEX IF NOT EXISTS ix_users_google_sub ON users (google_sub);
CREATE UNIQUE INDEX IF NOT EXISTS uq_users_google_identity ON users (google_issuer, google_sub);

-- ------------------------------------------------------------------------------
-- TABLE: call_jobs
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS call_jobs (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	project_id VARCHAR(64), 
	lead_id VARCHAR(64), 
	phone VARCHAR(32) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	status VARCHAR(32), 
	idempotency_key VARCHAR(191) NOT NULL, 
	call_source VARCHAR(32), 
	attempts INTEGER, 
	max_attempts INTEGER, 
	next_attempt_at TIMESTAMP WITHOUT TIME ZONE, 
	last_error TEXT, 
	call_session_id VARCHAR(64), 
	payload JSON, 
	batch_id VARCHAR(64), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	started_at TIMESTAMP WITHOUT TIME ZONE, 
	completed_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id), 
	FOREIGN KEY(lead_id) REFERENCES leads (id)
);

CREATE INDEX IF NOT EXISTS ix_call_jobs_organization_id ON call_jobs (organization_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_call_jobs_idempotency_key ON call_jobs (idempotency_key);
CREATE INDEX IF NOT EXISTS ix_call_jobs_next_attempt_at ON call_jobs (next_attempt_at);
CREATE INDEX IF NOT EXISTS ix_call_jobs_status ON call_jobs (status);
CREATE INDEX IF NOT EXISTS ix_call_jobs_batch_id ON call_jobs (batch_id);
CREATE INDEX IF NOT EXISTS ix_call_jobs_project_id ON call_jobs (project_id);
CREATE INDEX IF NOT EXISTS ix_call_jobs_lead_id ON call_jobs (lead_id);

-- ------------------------------------------------------------------------------
-- TABLE: call_sessions
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS call_sessions (
	id VARCHAR(64) NOT NULL, 
	call_code VARCHAR(32) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	project_id VARCHAR(64), 
	lead_id VARCHAR(64) NOT NULL, 
	provider_call_id VARCHAR(128), 
	voice_call_id VARCHAR(128), 
	voice_snapshot JSON, 
	voice_snapshot_at TIMESTAMP WITHOUT TIME ZONE, 
	direction VARCHAR(16), 
	call_source VARCHAR(32), 
	called_number VARCHAR(32), 
	platform_source VARCHAR(128), 
	form_submission_id VARCHAR(64), 
	idempotency_key VARCHAR(128), 
	language VARCHAR(32), 
	started_at TIMESTAMP WITHOUT TIME ZONE, 
	answered_at TIMESTAMP WITHOUT TIME ZONE, 
	ended_at TIMESTAMP WITHOUT TIME ZONE, 
	duration_seconds INTEGER, 
	customer_speaking_seconds INTEGER, 
	ai_speaking_seconds INTEGER, 
	status VARCHAR(64), 
	outcome VARCHAR(64), 
	extracted_data JSON, 
	recording_id VARCHAR(64), 
	ai_participated BOOLEAN, 
	original_call_id VARCHAR(64), 
	retry_attempt INTEGER, 
	retry_source VARCHAR(32), 
	retry_status VARCHAR(32), 
	next_retry_at TIMESTAMP WITHOUT TIME ZONE, 
	retry_count INTEGER, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	UNIQUE (call_code), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id), 
	FOREIGN KEY(lead_id) REFERENCES leads (id)
);

CREATE INDEX IF NOT EXISTS ix_call_sessions_project_id ON call_sessions (project_id);
CREATE INDEX IF NOT EXISTS ix_call_sessions_original_call_id ON call_sessions (original_call_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_call_sessions_voice_call_id ON call_sessions (voice_call_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_call_sessions_idempotency_key ON call_sessions (idempotency_key);

-- ------------------------------------------------------------------------------
-- TABLE: subscription_enquiries
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS subscription_enquiries (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64), 
	user_id VARCHAR(64), 
	account_type VARCHAR(32), 
	company_name VARCHAR(255), 
	contact_name VARCHAR(255), 
	mobile_number VARCHAR(32) NOT NULL, 
	email_address VARCHAR(255) NOT NULL, 
	company_address TEXT, 
	selected_plan VARCHAR(64), 
	subscription_amount VARCHAR(64), 
	billing_period VARCHAR(32), 
	plan_history JSONB, 
	status VARCHAR(32), 
	admin_notes TEXT, 
	reviewed_by VARCHAR(128), 
	reviewed_at TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX IF NOT EXISTS ix_subscription_enquiries_organization_id ON subscription_enquiries (organization_id);
CREATE INDEX IF NOT EXISTS ix_subscription_enquiries_user_id ON subscription_enquiries (user_id);

-- ------------------------------------------------------------------------------
-- TABLE: business_enquiries (public landing demo form)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS business_enquiries (
	id VARCHAR(64) NOT NULL,
	company_name VARCHAR(255) NOT NULL,
	business_address TEXT NOT NULL,
	contact_name VARCHAR(255) NOT NULL,
	mobile_number VARCHAR(32) NOT NULL,
	email_address VARCHAR(255) NOT NULL,
	monthly_lead_volume INTEGER NOT NULL,
	status VARCHAR(32),
	admin_notes TEXT,
	reviewed_by VARCHAR(128),
	reviewed_at TIMESTAMP WITHOUT TIME ZONE,
	converted_organization_id VARCHAR(64),
	source_page VARCHAR(512),
	created_at TIMESTAMP WITHOUT TIME ZONE,
	updated_at TIMESTAMP WITHOUT TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(converted_organization_id) REFERENCES organizations (id)
);

CREATE INDEX IF NOT EXISTS ix_business_enquiries_status ON business_enquiries (status, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_business_enquiries_converted_organization_id ON business_enquiries (converted_organization_id);

-- ------------------------------------------------------------------------------
-- TABLE: applications
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS applications (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	project_id VARCHAR(64), 
	customer_name VARCHAR(255) NOT NULL, 
	phone VARCHAR(32) NOT NULL, 
	email VARCHAR(255), 
	form_name VARCHAR(128), 
	source_url VARCHAR(512), 
	form_data JSON, 
	platform_source VARCHAR(128), 
	event_id VARCHAR(128), 
	ai_call_status VARCHAR(64), 
	call_session_id VARCHAR(64), 
	call_outcome VARCHAR(64), 
	submitted_at TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id), 
	FOREIGN KEY(call_session_id) REFERENCES call_sessions (id)
);

CREATE INDEX IF NOT EXISTS ix_applications_project_id ON applications (project_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_applications_event_id ON applications (event_id);

-- ------------------------------------------------------------------------------
-- TABLE: appointments
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS appointments (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	project_id VARCHAR(64), 
	lead_id VARCHAR(64) NOT NULL, 
	call_session_id VARCHAR(64), 
	title VARCHAR(255) NOT NULL, 
	scheduled_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	status VARCHAR(32), 
	appointment_type VARCHAR(64) DEFAULT 'SITE_VISIT', 
	appointment_source VARCHAR(64), 
	call_flow_source VARCHAR(32), 
	notes TEXT, 
	location_or_link VARCHAR(255), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id), 
	FOREIGN KEY(lead_id) REFERENCES leads (id), 
	FOREIGN KEY(call_session_id) REFERENCES call_sessions (id)
);

CREATE INDEX IF NOT EXISTS ix_appointments_project_id ON appointments (project_id);

-- ------------------------------------------------------------------------------
-- TABLE: call_outcome_intelligence
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS call_outcome_intelligence (
	id VARCHAR(64) NOT NULL, 
	call_session_id VARCHAR(64) NOT NULL, 
	summary TEXT NOT NULL, 
	customer_intent VARCHAR(128), 
	lead_quality VARCHAR(32), 
	requirement VARCHAR(255), 
	budget VARCHAR(128), 
	timeline VARCHAR(128), 
	next_action VARCHAR(255), 
	sentiment VARCHAR(32), 
	key_topics JSON, 
	objections JSON, 
	questions_asked JSON, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(call_session_id) REFERENCES call_sessions (id)
);


-- ------------------------------------------------------------------------------
-- TABLE: call_recordings
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS call_recordings (
	id VARCHAR(64) NOT NULL, 
	call_session_id VARCHAR(64) NOT NULL, 
	storage_key VARCHAR(255) NOT NULL, 
	duration_seconds INTEGER, 
	format VARCHAR(16), 
	size_bytes INTEGER, 
	waveform_peaks JSON, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(call_session_id) REFERENCES call_sessions (id)
);


-- ------------------------------------------------------------------------------
-- TABLE: conversation_messages
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS conversation_messages (
	id VARCHAR(64) NOT NULL, 
	call_session_id VARCHAR(64) NOT NULL, 
	speaker VARCHAR(32) NOT NULL, 
	text TEXT NOT NULL, 
	translation_en TEXT, 
	start_time FLOAT, 
	end_time FLOAT, 
	confidence FLOAT, 
	language VARCHAR(16), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(call_session_id) REFERENCES call_sessions (id)
);


-- ------------------------------------------------------------------------------
-- TABLE: follow_up_messages
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS follow_up_messages (
	id VARCHAR(64) NOT NULL, 
	organization_id VARCHAR(64) NOT NULL, 
	call_session_id VARCHAR(64), 
	lead_id VARCHAR(64), 
	idempotency_key VARCHAR(191) NOT NULL, 
	channel VARCHAR(16) NOT NULL, 
	content_type VARCHAR(64), 
	rule_type VARCHAR(64) NOT NULL, 
	to_phone VARCHAR(32) NOT NULL, 
	body_preview TEXT, 
	payload JSON, 
	status VARCHAR(32), 
	provider VARCHAR(64), 
	provider_message_id VARCHAR(191), 
	error_detail TEXT, 
	attempt_count INTEGER, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	sent_at TIMESTAMP WITHOUT TIME ZONE, 
	delivered_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(call_session_id) REFERENCES call_sessions (id), 
	FOREIGN KEY(lead_id) REFERENCES leads (id)
);

CREATE INDEX IF NOT EXISTS ix_follow_up_messages_call_session_id ON follow_up_messages (call_session_id);
CREATE INDEX IF NOT EXISTS ix_follow_up_messages_lead_id ON follow_up_messages (lead_id);
CREATE INDEX IF NOT EXISTS ix_follow_up_messages_organization_id ON follow_up_messages (organization_id);
CREATE INDEX IF NOT EXISTS ix_follow_up_messages_provider_message_id ON follow_up_messages (provider_message_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_follow_up_messages_idempotency_key ON follow_up_messages (idempotency_key);

-- ------------------------------------------------------------------------------
-- Composite performance indexes
-- ------------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_leads_org_phone ON leads (organization_id, phone);
CREATE INDEX IF NOT EXISTS ix_call_sessions_org_started ON call_sessions (organization_id, started_at DESC);
CREATE INDEX IF NOT EXISTS ix_appointments_org_scheduled ON appointments (organization_id, scheduled_at);
CREATE INDEX IF NOT EXISTS ix_call_jobs_org_status_next ON call_jobs (organization_id, status, next_attempt_at);
CREATE INDEX IF NOT EXISTS ix_subscription_enquiries_status ON subscription_enquiries (status, created_at DESC);
