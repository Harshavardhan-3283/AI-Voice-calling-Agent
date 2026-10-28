-- ==============================================================================
-- 01_schema.sql
-- Voice Agent Platform (PostgreSQL) - Core Schema DDL
-- Tables, Primary Keys, Foreign Keys, Column Defaults & Constraints
-- ==============================================================================

-- ------------------------------------------------------------------------------
-- 1. Tenants (Organizations in Voice Platform Engine)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tenants (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    active_profile_version_id UUID -- Circular FK linked after business_profile_versions created
);

-- ------------------------------------------------------------------------------
-- 2. Business Profile Versions (Versioned Knowledge & Prompt Snapshots)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS business_profile_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    crm_org_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    company_name_en TEXT NOT NULL,
    company_name_te TEXT NOT NULL,
    agent_name TEXT NOT NULL DEFAULT 'మాయ',
    call_goal VARCHAR(32) NOT NULL DEFAULT 'both',
    qualifying_questions_te JSONB NOT NULL DEFAULT '[]'::jsonb,
    never_say_te JSONB NOT NULL DEFAULT '[]'::jsonb,
    visit_hours_te TEXT,
    share_contact BOOLEAN NOT NULL DEFAULT FALSE,
    contact_te TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    published_by TEXT,
    CONSTRAINT uq_business_profile_versions_org_ver UNIQUE (crm_org_id, version)
);

-- Circular foreign key from tenants to business_profile_versions
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'tenants_active_profile_version_id_fkey'
    ) THEN
        ALTER TABLE tenants
        ADD CONSTRAINT tenants_active_profile_version_id_fkey
        FOREIGN KEY (active_profile_version_id)
        REFERENCES business_profile_versions(id)
        ON DELETE SET NULL;
    END IF;
END $$;

-- ------------------------------------------------------------------------------
-- 3. Profile Projects (Project Facts linked to a Business Profile Version)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS profile_projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    version_id UUID NOT NULL REFERENCES business_profile_versions(id) ON DELETE CASCADE,
    crm_project_id VARCHAR(128) NOT NULL,
    name_en TEXT NOT NULL,
    name_te TEXT NOT NULL,
    facts_te TEXT NOT NULL,
    is_default BOOLEAN NOT NULL DEFAULT FALSE
);

-- ------------------------------------------------------------------------------
-- 4. Agents (Configured Voice Agent Personas, Prompts & Greetings)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    language_mode VARCHAR(50) NOT NULL DEFAULT 'te-IN',
    voice VARCHAR(100) NOT NULL DEFAULT 'bulbul-v3',
    system_prompt TEXT NOT NULL,
    project_name VARCHAR(255) NOT NULL,
    company_name VARCHAR(255) NOT NULL,
    greeting_templates JSONB NOT NULL DEFAULT '{}'::jsonb,
    project_facts TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 5. Phone Numbers (Inbound / Outbound SIP DID Numbers allocated to Agents)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS phone_numbers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    agent_id UUID REFERENCES agents(id) ON DELETE SET NULL,
    phone_e164 VARCHAR(32) NOT NULL UNIQUE,
    provider VARCHAR(64) NOT NULL DEFAULT 'exotel',
    status VARCHAR(32) NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 6. Leads (Caller & Contact Registry for Autonomous Calling)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS leads (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    name_telugu VARCHAR(255),
    phone_e164 VARCHAR(32) NOT NULL,
    source VARCHAR(100) NOT NULL DEFAULT 'webhook',
    project_interest VARCHAR(255),
    status VARCHAR(50) NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ,
    profile JSONB DEFAULT '{}'::jsonb,
    score TEXT,
    score_reasons JSONB DEFAULT '[]'::jsonb,
    last_summary TEXT,
    external_ref VARCHAR(128),
    crm_lead_id VARCHAR(128),
    crm_project_id VARCHAR(128),
    preferred_language VARCHAR(50),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 7. Calls (Voice Calling Sessions & Real-time State Machine)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS calls (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    lead_id UUID NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    agent_id UUID REFERENCES agents(id) ON DELETE SET NULL,
    profile_version_id UUID REFERENCES business_profile_versions(id) ON DELETE SET NULL,
    profile_project_id UUID REFERENCES profile_projects(id) ON DELETE SET NULL,
    facts_hash VARCHAR(64),
    status VARCHAR(50) NOT NULL DEFAULT 'queued',
    provider_call_id VARCHAR(128),
    crm_call_id VARCHAR(128),
    source VARCHAR(32) NOT NULL DEFAULT 'dialer',
    direction VARCHAR(16) NOT NULL DEFAULT 'outbound' CHECK (direction IN ('inbound', 'outbound')),
    language_mode VARCHAR(50),
    started_at TIMESTAMPTZ,
    answered_at TIMESTAMPTZ,
    ended_at TIMESTAMPTZ,
    duration_seconds INTEGER DEFAULT 0,
    end_reason VARCHAR(100),
    outcome VARCHAR(50),
    notes TEXT,
    recording_url TEXT,
    cost_telephony NUMERIC(10, 4) DEFAULT 0.0000,
    cost_llm NUMERIC(10, 4) DEFAULT 0.0000,
    cost_tts NUMERIC(10, 4) DEFAULT 0.0000,
    cost_stt NUMERIC(10, 4) DEFAULT 0.0000,
    cost_total NUMERIC(10, 4) DEFAULT 0.0000,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 8. Callbacks (Scheduled Customer Return Calls)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS callbacks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    lead_id UUID NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    call_id UUID REFERENCES calls(id) ON DELETE SET NULL,
    requested_for TIMESTAMPTZ NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'scheduled',
    attempts INTEGER NOT NULL DEFAULT 0,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 9. Consent Logs (Telephony & AI Voice Recording Consent Audit Trail)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS consent_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    lead_id UUID REFERENCES leads(id) ON DELETE SET NULL,
    source VARCHAR(100) NOT NULL,
    consent_text TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 10. DNC Numbers (Do Not Call Registry)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dnc_numbers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    phone_e164 VARCHAR(32) NOT NULL,
    source VARCHAR(100) NOT NULL,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_dnc_numbers_tenant_phone UNIQUE (tenant_id, phone_e164)
);

-- ------------------------------------------------------------------------------
-- 11. Call Events (Granular Telephony, WebSocket & VAD Event Stream)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS call_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    call_id UUID NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
    type VARCHAR(100) NOT NULL,
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 12. Call Recordings (Stereo Audio Recordings & Cloud Storage Sync)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS call_recordings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    call_id UUID NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
    path TEXT,
    format VARCHAR(8),
    duration_ms INTEGER,
    size_bytes BIGINT,
    channels SMALLINT,
    notice_played BOOLEAN NOT NULL DEFAULT FALSE,
    storage_provider VARCHAR(32) NOT NULL DEFAULT 'local',
    storage_key TEXT,
    storage_bucket VARCHAR(128),
    public_url TEXT,
    checksum_sha256 VARCHAR(64),
    synced_to_r2_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ,
    CONSTRAINT uq_call_recordings_call UNIQUE (call_id)
);

-- ------------------------------------------------------------------------------
-- 13. Call Transcript Turns (Synchronous Dialogue Turns & Timestamps)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS call_transcript_turns (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    call_id UUID NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    speaker VARCHAR(16) NOT NULL CHECK (speaker IN ('agent', 'customer')),
    text TEXT NOT NULL,
    started_ms INTEGER,
    ended_ms INTEGER,
    interrupted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_call_transcript_turns_call_seq UNIQUE (call_id, seq)
);

-- ------------------------------------------------------------------------------
-- 14. API Keys (Service-to-Service Ingestion & Webhook Auth)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS api_keys (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    label VARCHAR(255) NOT NULL,
    key_prefix VARCHAR(16) NOT NULL,
    key_hash CHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_used_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ
);

-- ------------------------------------------------------------------------------
-- 15. CRM Links (Mapping External CRM Org IDs to Platform Tenants)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS crm_links (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    crm_org_id TEXT NOT NULL UNIQUE,
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 16. CRM Events Outbox (Reliable Webhook Delivery Pipeline)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS crm_events_outbox (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    crm_org_id VARCHAR(64) NOT NULL,
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    event_type VARCHAR(64) NOT NULL,
    payload JSONB NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    delivered_at TIMESTAMPTZ,
    dead_at TIMESTAMPTZ,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 17. Demo Requests (Public Landing Page Inbound Request Registry)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS demo_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL,
    phone_e164 VARCHAR(32) NOT NULL,
    email VARCHAR(255),
    company VARCHAR(255),
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
