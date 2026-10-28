-- ==============================================================================
-- 01_crm_schema.sql
-- CRM & Super Admin Portal Database Schema
-- Compatible with SQLite and PostgreSQL
-- ==============================================================================

-- 1. Organizations (Client Businesses / Tenants)
CREATE TABLE IF NOT EXISTS organizations (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(100) NOT NULL UNIQUE,
    api_key VARCHAR(128) UNIQUE,
    industry VARCHAR(128),
    business_type VARCHAR(128),
    address TEXT,
    plan_tier VARCHAR(32) DEFAULT 'TRIAL',
    selected_rate_id VARCHAR(64),
    rate_per_minute FLOAT DEFAULT 6.0,
    monthly_budget_inr FLOAT DEFAULT 50000.0,
    daily_call_quota INTEGER DEFAULT 500,
    concurrency_limit INTEGER DEFAULT 5,
    billing_status VARCHAR(32) DEFAULT 'CURRENT',
    status VARCHAR(32) DEFAULT 'ACTIVE',
    contact_name VARCHAR(255),
    contact_email VARCHAR(255),
    contact_phone VARCHAR(32),
    receiving_phone_number VARCHAR(32),
    website_url VARCHAR(512),
    logo_url VARCHAR(512),
    timezone VARCHAR(64) DEFAULT 'Asia/Kolkata',
    business_hours_start VARCHAR(10) DEFAULT '09:00',
    business_hours_end VARCHAR(10) DEFAULT '18:00',
    auto_call_new_leads BOOLEAN DEFAULT 0,
    auto_call_delay_seconds INTEGER DEFAULT 30,
    auto_call_sources TEXT DEFAULT '["website"]', -- JSON string or JSONB
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Client Portal Users
CREATE TABLE IF NOT EXISTS users (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    name VARCHAR(255) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    role VARCHAR(32) DEFAULT 'OPERATOR',
    avatar_url VARCHAR(512),
    password_hash VARCHAR(255),
    must_change_password BOOLEAN DEFAULT 0,
    password_changed_at TIMESTAMP,
    last_login TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);

-- 3. Super Admin Users
CREATE TABLE IF NOT EXISTS admin_users (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    name VARCHAR(255) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255),
    role VARCHAR(64) DEFAULT 'SUPER_ADMIN',
    status VARCHAR(32) DEFAULT 'ACTIVE',
    last_login TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 4. Voice Agent Configurations
CREATE TABLE IF NOT EXISTS agent_configs (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    name VARCHAR(128) DEFAULT 'Maya',
    language VARCHAR(32) DEFAULT 'Telugu',
    voice_id VARCHAR(64) DEFAULT 'kavitha',
    greeting_text TEXT,
    greeting_text_en TEXT,
    system_instructions TEXT,
    max_call_duration_seconds INTEGER DEFAULT 300,
    max_retries INTEGER DEFAULT 3,
    retry_interval_minutes INTEGER DEFAULT 60,
    business_hours_only BOOLEAN DEFAULT 1,
    allowed_start_time VARCHAR(10) DEFAULT '09:00',
    allowed_end_time VARCHAR(10) DEFAULT '19:00',
    recording_enabled BOOLEAN DEFAULT 1,
    retention_days INTEGER DEFAULT 90,
    consent_announcement_enabled BOOLEAN DEFAULT 1,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);

-- 5. CRM Leads
CREATE TABLE IF NOT EXISTS leads (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    name VARCHAR(255) NOT NULL,
    phone VARCHAR(32) NOT NULL,
    email VARCHAR(255),
    company VARCHAR(255),
    requirement VARCHAR(512),
    source VARCHAR(64) DEFAULT 'MANUAL',
    status VARCHAR(64) DEFAULT 'NEW',
    custom_fields TEXT, -- JSON
    idempotency_key VARCHAR(128),
    is_dnc BOOLEAN DEFAULT 0,
    dnc_reason VARCHAR(255),
    dnc_at TIMESTAMP,
    consent_text TEXT,
    consent_hash VARCHAR(64),
    consent_timestamp TIMESTAMP,
    consent_ip_hash VARCHAR(64),
    consent_user_agent VARCHAR(512),
    last_called_at TIMESTAMP,
    call_status VARCHAR(64) DEFAULT 'IDLE',
    call_skip_reason VARCHAR(64),
    preferred_language VARCHAR(32),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);

-- 6. Call Sessions
CREATE TABLE IF NOT EXISTS call_sessions (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    call_code VARCHAR(32) NOT NULL UNIQUE,
    organization_id VARCHAR(64) NOT NULL,
    lead_id VARCHAR(64),
    direction VARCHAR(16) DEFAULT 'OUTBOUND',
    call_source VARCHAR(32) DEFAULT 'NUMBER_CALL',
    platform_source VARCHAR(128),
    form_submission_id VARCHAR(64),
    idempotency_key VARCHAR(128),
    voice_call_id VARCHAR(128),
    provider_call_id VARCHAR(128),
    language VARCHAR(32) DEFAULT 'Telugu',
    voice_speaker VARCHAR(64) DEFAULT 'kavitha',
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    ended_at TIMESTAMP,
    duration_seconds INTEGER DEFAULT 0,
    customer_speaking_seconds INTEGER DEFAULT 0,
    ai_speaking_seconds INTEGER DEFAULT 0,
    status VARCHAR(32) DEFAULT 'QUEUED',
    outcome VARCHAR(64) DEFAULT 'PENDING',
    sentiment VARCHAR(32),
    ai_participated BOOLEAN DEFAULT 1,
    retry_count INTEGER DEFAULT 0,
    recording_id VARCHAR(64),
    intelligence_id VARCHAR(64),
    voice_snapshot TEXT, -- JSON
    voice_snapshot_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE,
    FOREIGN KEY (lead_id) REFERENCES leads (id) ON DELETE SET NULL
);

-- 7. Conversation Messages (Dialogue Turns)
CREATE TABLE IF NOT EXISTS conversation_messages (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    call_session_id VARCHAR(64) NOT NULL,
    speaker VARCHAR(16) NOT NULL,
    message_text TEXT NOT NULL,
    translated_text TEXT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    confidence_score FLOAT,
    audio_start_time FLOAT,
    audio_end_time FLOAT,
    turn_order INTEGER NOT NULL,
    FOREIGN KEY (call_session_id) REFERENCES call_sessions (id) ON DELETE CASCADE
);

-- 8. Call Recordings
CREATE TABLE IF NOT EXISTS call_recordings (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    call_session_id VARCHAR(64) NOT NULL UNIQUE,
    recording_url TEXT,
    duration_seconds INTEGER NOT NULL,
    file_size_bytes INTEGER,
    waveform_peaks TEXT, -- JSON array
    storage_provider VARCHAR(32) DEFAULT 'LOCAL',
    format VARCHAR(16) DEFAULT 'mp3',
    uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP,
    FOREIGN KEY (call_session_id) REFERENCES call_sessions (id) ON DELETE CASCADE
);

-- 9. Call Outcome Intelligence (AI Analysis & Summarization)
CREATE TABLE IF NOT EXISTS call_outcome_intelligence (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    call_session_id VARCHAR(64) NOT NULL UNIQUE,
    summary TEXT NOT NULL,
    customer_intent VARCHAR(128),
    interest_level VARCHAR(32),
    buying_readiness VARCHAR(32),
    key_objections TEXT, -- JSON
    commitments_made TEXT, -- JSON
    budget_range VARCHAR(64),
    timeline VARCHAR(64),
    decision_maker BOOLEAN,
    competitors_mentioned TEXT, -- JSON
    callback_requested_time TIMESTAMP,
    extracted_data TEXT, -- JSON
    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (call_session_id) REFERENCES call_sessions (id) ON DELETE CASCADE
);

-- 10. Appointments
CREATE TABLE IF NOT EXISTS appointments (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    lead_id VARCHAR(64) NOT NULL,
    call_session_id VARCHAR(64),
    title VARCHAR(255) NOT NULL,
    scheduled_at TIMESTAMP NOT NULL,
    status VARCHAR(32) DEFAULT 'SCHEDULED',
    appointment_source VARCHAR(64),
    call_flow_source VARCHAR(32),
    notes TEXT,
    location_or_link VARCHAR(255),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE,
    FOREIGN KEY (lead_id) REFERENCES leads (id) ON DELETE CASCADE,
    FOREIGN KEY (call_session_id) REFERENCES call_sessions (id) ON DELETE SET NULL
);

-- 11. Applications (Website Form Submissions & Webhook Intake)
CREATE TABLE IF NOT EXISTS applications (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    customer_name VARCHAR(255) NOT NULL,
    phone VARCHAR(32) NOT NULL,
    email VARCHAR(255),
    form_name VARCHAR(128),
    source_url VARCHAR(512),
    form_data TEXT, -- JSON
    platform_source VARCHAR(128),
    event_id VARCHAR(128) UNIQUE,
    ai_call_status VARCHAR(64),
    call_session_id VARCHAR(64),
    call_outcome VARCHAR(64),
    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE,
    FOREIGN KEY (call_session_id) REFERENCES call_sessions (id) ON DELETE SET NULL
);

-- 12. Call Jobs (Asynchronous Worker Outbound Queue)
CREATE TABLE IF NOT EXISTS call_jobs (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    lead_id VARCHAR(64),
    phone VARCHAR(32) NOT NULL,
    name VARCHAR(255) NOT NULL,
    status VARCHAR(32) DEFAULT 'QUEUED',
    idempotency_key VARCHAR(191) NOT NULL UNIQUE,
    call_source VARCHAR(32) DEFAULT 'INSTANT_AUTO',
    attempts INTEGER DEFAULT 0,
    max_attempts INTEGER DEFAULT 3,
    next_attempt_at TIMESTAMP,
    last_error TEXT,
    call_session_id VARCHAR(64),
    payload TEXT, -- JSON
    batch_id VARCHAR(64),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE,
    FOREIGN KEY (lead_id) REFERENCES leads (id) ON DELETE SET NULL
);

-- 13. API Keys (CRM Ingestion Keys)
CREATE TABLE IF NOT EXISTS api_keys (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    name VARCHAR(128) NOT NULL,
    key_type VARCHAR(32) NOT NULL,
    key_prefix VARCHAR(32) NOT NULL,
    key_hash VARCHAR(128) NOT NULL,
    scopes TEXT, -- JSON
    allowed_origins TEXT, -- JSON
    active BOOLEAN DEFAULT 1,
    created_by VARCHAR(64),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_used_at TIMESTAMP,
    revoked_at TIMESTAMP,
    expires_at TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);

-- 14. Business Profiles
CREATE TABLE IF NOT EXISTS business_profiles (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL UNIQUE,
    business_name_en VARCHAR(255) NOT NULL,
    business_name_te VARCHAR(255),
    about_en TEXT,
    service_areas TEXT,
    agent_name VARCHAR(64) NOT NULL DEFAULT 'Maya',
    call_goal VARCHAR(32) NOT NULL DEFAULT 'both',
    visit_hours_text TEXT,
    free_pickup_text TEXT,
    qualifying_questions_en TEXT, -- JSON
    never_say_en TEXT, -- JSON
    share_contact BOOLEAN NOT NULL DEFAULT 0,
    sales_contact_name VARCHAR(128),
    sales_contact_phone VARCHAR(32),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);

-- 15. Business Profile Projects
CREATE TABLE IF NOT EXISTS business_profile_projects (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    profile_id VARCHAR(64) NOT NULL,
    crm_project_id VARCHAR(128) NOT NULL,
    project_name_en VARCHAR(255) NOT NULL,
    project_name_te VARCHAR(255),
    location_en VARCHAR(255),
    nearby_places_en TEXT,
    unit_types TEXT, -- JSON
    price_text_en VARCHAR(255),
    approvals_text_en VARCHAR(255),
    possession_text_en VARCHAR(255),
    amenities_en TEXT,
    loan_text_en VARCHAR(255),
    booking_amount_text_en VARCHAR(255),
    maintenance_text_en VARCHAR(255),
    parking_and_power_text_en VARCHAR(255),
    extra_facts_en TEXT, -- JSON
    is_default BOOLEAN NOT NULL DEFAULT 0,
    facts_te TEXT,
    english_lines TEXT, -- JSON
    order_index INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (profile_id) REFERENCES business_profiles (id) ON DELETE CASCADE
);

-- 16. CRM Profile Versions
CREATE TABLE IF NOT EXISTS crm_profile_versions (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    version INTEGER NOT NULL,
    profile_snapshot TEXT NOT NULL, -- JSON
    voice_version_id VARCHAR(64),
    published_by VARCHAR(64),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);

-- 17. Client Payment Periods
CREATE TABLE IF NOT EXISTS client_payment_periods (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    period_start TIMESTAMP NOT NULL,
    period_end TIMESTAMP NOT NULL,
    rate_per_minute FLOAT NOT NULL,
    total_billable_minutes FLOAT DEFAULT 0.0,
    total_calls_connected INTEGER DEFAULT 0,
    subtotal_inr FLOAT DEFAULT 0.0,
    tax_inr FLOAT DEFAULT 0.0,
    total_inr FLOAT DEFAULT 0.0,
    payment_status VARCHAR(32) DEFAULT 'PENDING',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);

-- 18. Invoices
CREATE TABLE IF NOT EXISTS invoices (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    invoice_number VARCHAR(64) NOT NULL UNIQUE,
    amount_inr FLOAT NOT NULL,
    status VARCHAR(32) DEFAULT 'UNPAID',
    due_date TIMESTAMP,
    paid_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);

-- 19. Finance Rates (Master Platform Rates)
CREATE TABLE IF NOT EXISTS finance_rates (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    service_name VARCHAR(128) NOT NULL,
    billing_unit VARCHAR(32) DEFAULT 'MINUTE',
    client_rate FLOAT NOT NULL DEFAULT 6.0,
    internal_cost FLOAT DEFAULT 3.0,
    description TEXT,
    effective_from TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    effective_until TIMESTAMP,
    status VARCHAR(32) DEFAULT 'ACTIVE',
    created_by VARCHAR(128),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 20. Rate History (Audit Trail of Rate Revisions)
CREATE TABLE IF NOT EXISTS rate_history (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    rate_per_minute FLOAT NOT NULL,
    previous_rate FLOAT,
    effective_from TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    changed_by VARCHAR(128),
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);

-- 21. Audit Logs (System Administrative Activity Ledger)
CREATE TABLE IF NOT EXISTS audit_logs (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64),
    user_id VARCHAR(64),
    user_name VARCHAR(128),
    action VARCHAR(128) NOT NULL,
    module VARCHAR(64),
    client_name VARCHAR(255),
    previous_value TEXT,
    new_value TEXT,
    details TEXT, -- JSON
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 22. DNC Audit Logs
CREATE TABLE IF NOT EXISTS dnc_audit_logs (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    phone VARCHAR(32) NOT NULL,
    action VARCHAR(32) NOT NULL,
    reason VARCHAR(255),
    performed_by VARCHAR(64),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);

-- 23. Follow Up Settings
CREATE TABLE IF NOT EXISTS follow_up_settings (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL UNIQUE,
    whatsapp_enabled BOOLEAN DEFAULT 1,
    sms_enabled BOOLEAN DEFAULT 0,
    whatsapp_template_name VARCHAR(128),
    delay_minutes INTEGER DEFAULT 5,
    trigger_outcomes TEXT DEFAULT '["INTERESTED", "CALLBACK_REQUESTED"]', -- JSON
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);

-- 24. Follow Up Messages
CREATE TABLE IF NOT EXISTS follow_up_messages (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    lead_id VARCHAR(64),
    call_session_id VARCHAR(64),
    channel VARCHAR(32) NOT NULL,
    recipient_phone VARCHAR(32) NOT NULL,
    template_name VARCHAR(128),
    message_content TEXT NOT NULL,
    status VARCHAR(32) DEFAULT 'QUEUED',
    scheduled_for TIMESTAMP,
    sent_at TIMESTAMP,
    provider_message_id VARCHAR(128),
    error_message TEXT,
    idempotency_key VARCHAR(191) NOT NULL UNIQUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE,
    FOREIGN KEY (lead_id) REFERENCES leads (id) ON DELETE SET NULL,
    FOREIGN KEY (call_session_id) REFERENCES call_sessions (id) ON DELETE SET NULL
);

-- 25. Integration Configurations (External API & Provider Settings)
CREATE TABLE IF NOT EXISTS integration_configs (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    category VARCHAR(64) NOT NULL,
    provider VARCHAR(128) NOT NULL,
    status VARCHAR(32) DEFAULT 'ACTIVE',
    config_masked TEXT, -- JSON
    config_secrets TEXT, -- JSON
    is_enabled BOOLEAN DEFAULT 1,
    last_checked TIMESTAMP,
    usage_stats TEXT, -- JSON
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 26. Knowledge Documents
CREATE TABLE IF NOT EXISTS knowledge_documents (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64) NOT NULL,
    title VARCHAR(255) NOT NULL,
    category VARCHAR(64) DEFAULT 'GENERAL',
    content_raw TEXT NOT NULL,
    summary TEXT,
    chunk_count INTEGER DEFAULT 0,
    status VARCHAR(32) DEFAULT 'READY',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);

-- 27. Webhook Events
CREATE TABLE IF NOT EXISTS webhook_events (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    organization_id VARCHAR(64),
    event_type VARCHAR(64) NOT NULL,
    provider VARCHAR(64),
    payload TEXT, -- JSON
    status VARCHAR(32) DEFAULT 'PENDING',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
