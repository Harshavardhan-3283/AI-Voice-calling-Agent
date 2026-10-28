-- ==============================================================================
-- 03_seed_data.sql
-- Voice Agent Platform (PostgreSQL) - Initial Baseline & Demo Data
-- ==============================================================================

-- 1. Demo Tenant
INSERT INTO tenants (id, name)
VALUES (
    '00000000-0000-0000-0000-000000000001',
    'ఆరుణ్య డెవలపర్స్ (Arunya Developers)'
)
ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name;

-- 2. Demo Business Profile Version (Version 1)
INSERT INTO business_profile_versions (
    id,
    tenant_id,
    crm_org_id,
    version,
    company_name_en,
    company_name_te,
    agent_name,
    call_goal,
    qualifying_questions_te,
    never_say_te,
    visit_hours_te,
    share_contact,
    contact_te,
    published_by
)
VALUES (
    '00000000-0000-0000-0000-000000000003',
    '00000000-0000-0000-0000-000000000001',
    'demo-tenant',
    1,
    'Arunya Developers',
    'ఆరుణ్య డెవలపర్స్',
    'మాయ',
    'both',
    '["మీరు 2BHK చూస్తున్నారా లేక 3BHK చూస్తున్నారా అండి?", "ఈ వారంలో సైట్ విజిట్ కి ఎప్పుడు రాగలరు అండి?"]'::jsonb,
    '["ధరలు ఇంకా చాలా తగ్గుతాయి అని చెప్పవద్దు", "తప్పుడు లొకేషన్ వివరాలు ఇవ్వవద్దు"]'::jsonb,
    'ఉదయం 10:00 నుండి సాయంత్రం 6:00 వరకు',
    true,
    'సేల్స్ మేనేజర్: 9876543210',
    'system_seed'
)
ON CONFLICT (id) DO UPDATE SET
    company_name_en = EXCLUDED.company_name_en,
    company_name_te = EXCLUDED.company_name_te,
    agent_name = EXCLUDED.agent_name;

-- 3. Demo Profile Project (Vennela Heights)
INSERT INTO profile_projects (
    id,
    version_id,
    crm_project_id,
    name_en,
    name_te,
    facts_te,
    is_default
)
VALUES (
    '00000000-0000-0000-0000-000000000004',
    '00000000-0000-0000-0000-000000000003',
    'proj-vennela-heights',
    'Vennela Heights',
    'వెన్నెల హైట్స్',
    'వెన్నెల హైట్స్ అనేది మియాపూర్ మెట్రో స్టేషన్ కు కేవలం 10 నిమిషాల దూరంలో ఉన్న గేటెడ్ కమ్యూనిటీ అపార్ట్‌మెంట్ ప్రాజెక్ట్. ఇందులో 2BHK మరియు 3BHK ఫ్లాట్స్ అందుబాటులో ఉన్నాయి. క్లబ్‌హౌస్, స్విమ్మింగ్ పూల్, పిల్లల ఆటస్థలం, 24/7 సెక్యూరిటీ ఉన్నాయి. అన్ని ప్రముఖ బ్యాంకుల నుండి హోమ్ లోన్ సదుపాయం కలదు.',
    true
)
ON CONFLICT (id) DO NOTHING;

-- 4. Activate Profile Version on Tenant
UPDATE tenants
SET active_profile_version_id = '00000000-0000-0000-0000-000000000003'
WHERE id = '00000000-0000-0000-0000-000000000001';

-- 5. Demo Voice Agent
INSERT INTO agents (
    id,
    tenant_id,
    name,
    language_mode,
    voice,
    system_prompt,
    project_name,
    company_name,
    greeting_templates,
    project_facts
)
VALUES (
    '00000000-0000-0000-0000-000000000002',
    '00000000-0000-0000-0000-000000000001',
    'మాయ',
    'te-IN',
    'kavitha_te_conversation',
    'మీరు ఆరుణ్య డెవలపర్స్ సంస్థకు చెందిన అధికారిక ఏఐ వాయిస్ అసిస్టెంట్. మీ పేరు మాయ. కస్టమర్లతో చాలా మర్యాదగా, సహజమైన తెలుగు సంభాషణ చేస్తూ వివరాలు అందించాలి. కస్టమర్ హిందీ, కన్నడ లేదా ఇంగ్లీష్ మాట్లాడితే వెంటనే ఆ భాషలోకి మారి సమాధానం ఇవ్వండి.',
    'వెన్నెల హైట్స్',
    'ఆరుణ్య డెవలపర్స్',
    '{
        "website": "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. మీరు {project_name} గురించి ఎంక్వైరీ చేశారు కదా, రెండు నిమిషాలు మాట్లాడొచ్చా అండి?",
        "social_ad": "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. మీరు {project_name} ప్రకటన చూసి ఆసక్తి చూపించారు కదా, రెండు నిమిషాలు మాట్లాడొచ్చా అండి?",
        "default": "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. మీరు {project_name} వివరాల కోసం ఎంక్వైరీ చేశారు కదా, రెండు నిమిషాలు మాట్లాడొచ్చా అండి?",
        "callback": "నమస్కారం అండి, నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. మీరు కాల్ చేయమని అడిగారు, ఇప్పుడు మాట్లాడొచ్చా అండి?",
        "inbound": "నమస్తే అండి, నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. మీరు {project_name} గురించి తెలుసుకోవడానికి కాల్ చేశారా అండి?"
    }'::jsonb,
    'వెన్నెల హైట్స్ ప్రాజెక్ట్ మియాపూర్ లో ఉంది. 2BHK మరియు 3BHK ఫ్లాట్స్ లభిస్తాయి. సైట్ విజిట్స్ ఉదయం 10 నుండి సాయంత్రం 6 వరకు అందుబాటులో ఉంటాయి.'
)
ON CONFLICT (id) DO UPDATE SET
    name = EXCLUDED.name,
    language_mode = EXCLUDED.language_mode,
    voice = EXCLUDED.voice,
    system_prompt = EXCLUDED.system_prompt,
    greeting_templates = EXCLUDED.greeting_templates,
    project_facts = EXCLUDED.project_facts;

-- 6. Map CRM Organization Links
INSERT INTO crm_links (crm_org_id, tenant_id)
VALUES
    ('demo-tenant', '00000000-0000-0000-0000-000000000001'),
    ('b82b8abb-e91f-4d8a-9d78-019d6f034233', '00000000-0000-0000-0000-000000000001')
ON CONFLICT (crm_org_id) DO UPDATE SET tenant_id = EXCLUDED.tenant_id;

-- 7. Baseline Consent Log & Test Lead
INSERT INTO leads (
    id,
    tenant_id,
    name,
    phone_e164,
    source,
    project_interest,
    preferred_language
)
VALUES (
    '00000000-0000-0000-0000-000000000005',
    '00000000-0000-0000-0000-000000000001',
    'Harsha',
    '+919347882515',
    'crm_instant',
    'Vennela Heights',
    'kn-IN'
)
ON CONFLICT (id) DO NOTHING;
