/**
 * @type {import('node-pg-migrate').ColumnDefinitions | undefined}
 */
export const shorthands = undefined;

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const up = (pgm) => {
  pgm.sql(`
    -- Tenants table
    CREATE TABLE IF NOT EXISTS tenants (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      name VARCHAR(255) NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    -- Agents table
    CREATE TABLE IF NOT EXISTS agents (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      name VARCHAR(255) NOT NULL,
      language_mode VARCHAR(50) NOT NULL DEFAULT 'te-IN',
      voice VARCHAR(100) NOT NULL DEFAULT 'bulbul-v3',
      system_prompt TEXT NOT NULL,
      project_name VARCHAR(255) NOT NULL,
      company_name VARCHAR(255) NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    -- Leads table
    CREATE TABLE IF NOT EXISTS leads (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      name VARCHAR(255) NOT NULL,
      phone_e164 VARCHAR(32) NOT NULL,
      source VARCHAR(100) NOT NULL DEFAULT 'webhook',
      project_interest VARCHAR(255),
      status VARCHAR(50) NOT NULL DEFAULT 'pending',
      attempts INTEGER NOT NULL DEFAULT 0,
      next_attempt_at TIMESTAMPTZ,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    -- Calls table
    CREATE TABLE IF NOT EXISTS calls (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      lead_id UUID NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
      agent_id UUID REFERENCES agents(id) ON DELETE SET NULL,
      provider_call_id VARCHAR(255),
      status VARCHAR(50) NOT NULL DEFAULT 'queued',
      started_at TIMESTAMPTZ,
      answered_at TIMESTAMPTZ,
      ended_at TIMESTAMPTZ,
      duration_seconds INTEGER DEFAULT 0,
      outcome VARCHAR(100),
      transcript_json JSONB,
      recording_url TEXT,
      cost_stt NUMERIC(10, 4) DEFAULT 0,
      cost_llm NUMERIC(10, 4) DEFAULT 0,
      cost_tts NUMERIC(10, 4) DEFAULT 0,
      cost_telephony NUMERIC(10, 4) DEFAULT 0,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    -- Call events table
    CREATE TABLE IF NOT EXISTS call_events (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      call_id UUID NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
      type VARCHAR(100) NOT NULL,
      payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    -- DNC numbers table
    CREATE TABLE IF NOT EXISTS dnc_numbers (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      phone_e164 VARCHAR(32) NOT NULL,
      reason TEXT,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      CONSTRAINT uq_dnc_tenant_phone UNIQUE (tenant_id, phone_e164)
    );

    -- Consent logs table
    CREATE TABLE IF NOT EXISTS consent_logs (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      lead_id UUID REFERENCES leads(id) ON DELETE SET NULL,
      source VARCHAR(100) NOT NULL,
      consent_text TEXT NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    -- Indexes
    CREATE INDEX IF NOT EXISTS idx_leads_tenant_phone_created ON leads(tenant_id, phone_e164, created_at DESC);
    CREATE INDEX IF NOT EXISTS idx_calls_tenant_created ON calls(tenant_id, created_at DESC);
    CREATE INDEX IF NOT EXISTS idx_calls_lead_id ON calls(lead_id);
    CREATE INDEX IF NOT EXISTS idx_call_events_call_id ON call_events(call_id, created_at ASC);
    CREATE INDEX IF NOT EXISTS idx_dnc_tenant_phone ON dnc_numbers(tenant_id, phone_e164);
  `);
};

/**
 * @param pgm {import('node-pg-migrate').MigrationBuilder}
 */
export const down = (pgm) => {
  pgm.sql(`
    DROP TABLE IF EXISTS consent_logs CASCADE;
    DROP TABLE IF EXISTS dnc_numbers CASCADE;
    DROP TABLE IF EXISTS call_events CASCADE;
    DROP TABLE IF EXISTS calls CASCADE;
    DROP TABLE IF EXISTS leads CASCADE;
    DROP TABLE IF EXISTS agents CASCADE;
    DROP TABLE IF EXISTS tenants CASCADE;
  `);
};
