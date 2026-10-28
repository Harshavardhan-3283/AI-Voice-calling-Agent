-- ==============================================================================
-- 03_crm_seed.sql
-- CRM & Super Admin Portal Initial Seed Data
-- ==============================================================================

-- 1. Master Finance Billing Rates
INSERT INTO finance_rates (id, service_name, billing_unit, client_rate, internal_cost, description, status)
VALUES
    ('rate_standard_01', 'Standard Voice Plan', 'MINUTE', 6.0, 3.0, 'Standard outgoing minute rate for clients', 'ACTIVE'),
    ('rate_enterprise_02', 'High-Volume Enterprise', 'MINUTE', 4.5, 2.5, 'Volume discounted enterprise calling', 'ACTIVE'),
    ('rate_startup_03', 'Startup Tier', 'MINUTE', 7.5, 3.5, 'Pay as you go startup calling tier', 'ACTIVE')
ON CONFLICT (id) DO NOTHING;

-- 2. Bootstrap Super Admin Account (Email: admin@example.com / Password: password)
INSERT INTO admin_users (id, name, email, password_hash, role, status)
VALUES (
    'admin_primary_001',
    'Platform Super Admin',
    'admin@example.com',
    'pbkdf2_sha256$120000$315c21b3bd6537456126041ad5f86aa9$9bd570696b070b8a85390bc6ec93063ea4d74b8a1512471b319d5acd2a38bec1',
    'SUPER_ADMIN',
    'ACTIVE'
)
ON CONFLICT (email) DO NOTHING;

-- 3. Default Client Organization (asus)
INSERT INTO organizations (
    id,
    name,
    slug,
    industry,
    business_type,
    plan_tier,
    selected_rate_id,
    rate_per_minute,
    daily_call_quota,
    concurrency_limit,
    billing_status,
    status,
    contact_name,
    contact_email,
    contact_phone,
    receiving_phone_number
)
VALUES (
    'b82b8abb-e91f-4d8a-9d78-019d6f034233',
    'asus',
    'asus',
    'Healthcare & Diagnostics',
    'Preventive Healthcare & Medical Diagnostics',
    'ENTERPRISE',
    'rate_standard_01',
    6.0,
    1000,
    5,
    'CURRENT',
    'ACTIVE',
    'Phani Narni',
    'phaninarni1912@gmail.com',
    '+919347882515',
    '+919347882515'
)
ON CONFLICT (id) DO UPDATE SET
    name = EXCLUDED.name,
    rate_per_minute = EXCLUDED.rate_per_minute,
    concurrency_limit = EXCLUDED.concurrency_limit;

-- 4. Primary Client Portal User
INSERT INTO users (
    id,
    organization_id,
    name,
    email,
    role,
    password_hash,
    must_change_password
)
VALUES (
    '4d99e236-9731-4470-a9dd-954aa73b23a4',
    'b82b8abb-e91f-4d8a-9d78-019d6f034233',
    'Phani Narni',
    'phaninarni1912@gmail.com',
    'OPERATOR',
    'pbkdf2_sha256$120000$cc6c3fa1f551b3b1a4b18c75aed10013$bfa305f9b2e33a63c4f3b76292ae91b7e068de114028af9c523da251005452b8',
    0
)
ON CONFLICT (email) DO NOTHING;

-- 5. Default Agent Configuration
INSERT INTO agent_configs (
    id,
    organization_id,
    name,
    language,
    voice_id,
    greeting_text,
    system_instructions,
    max_call_duration_seconds,
    recording_enabled,
    consent_announcement_enabled
)
VALUES (
    'agent_cfg_b82b8abb',
    'b82b8abb-e91f-4d8a-9d78-019d6f034233',
    'Telugu Sales Agent',
    'Telugu (తెలుగు)',
    'kavitha',
    'నమస్తే అండి! నేను asus నుంచి ఏఐ అసిస్టెంట్ మాట్లాడుతున్నాను. రెండు నిమిషాలు మాట్లాడొచ్చా అండి?',
    'మీరు asus సంస్థకు చెందిన అధికారిక ఏఐ వాయిస్ అసిస్టెంట్ / కన్సల్టెంట్. కస్టమర్లతో చాలా మర్యాదగా, సహజమైన సంభాషణ చేస్తూ వివరాలు అందించాలి. కస్టమర్ హిందీ, కన్నడ లేదా ఇంగ్లీష్ మాట్లాడితే వెంటనే ఆ భాషలోకి మారి సమాధానం ఇవ్వండి.',
    300,
    1,
    1
)
ON CONFLICT (id) DO NOTHING;
