# 02 - Data Model & Entity Architecture

This document provides the complete schema analysis for all 22 persisted models in `agent-repo`, differences between SQLAlchemy models and Firestore collections, an Entity-Relationship (ER) diagram in Mermaid, and a personal data audit.

---

## 1. Entity-Relationship Diagram (R3.3)

```mermaid
erDiagram
    organizations ||--o{ users : "has members"
    organizations ||--o{ leads : "owns"
    organizations ||--o{ call_sessions : "executes"
    organizations ||--o{ appointments : "schedules"
    organizations ||--o| agent_configs : "configures"
    organizations ||--o{ knowledge_documents : "stores"
    organizations ||--o{ invoices : "billed via"
    organizations ||--o{ integration_configs : "integrates"
    organizations ||--o{ applications : "receives"
    organizations ||--o| follow_up_settings : "settings"
    organizations ||--o{ follow_up_messages : "dispatches"
    organizations ||--o{ call_jobs : "queues"
    organizations ||--o{ audit_logs : "records"

    leads ||--o{ call_sessions : "called in"
    leads ||--o{ appointments : "books"
    leads ||--o{ follow_up_messages : "receives"
    leads ||--o{ call_jobs : "targeted in"

    call_sessions ||--o| call_recordings : "records"
    call_sessions ||--o| call_outcome_intelligence : "analyzed as"
    call_sessions ||--o{ conversation_messages : "contains"
    call_sessions ||--o{ appointments : "yields"
    call_sessions ||--o{ follow_up_messages : "triggers"

    finance_rates ||--o{ invoices : "billed at"
    finance_rates ||--o{ rate_history : "tracks"
    admin_users ||--o{ audit_logs : "performs"
```

---

## 2. Persisted Entity Inventory (100% Coverage) (R3.1, R3.2)

### 2.1 organizations (`models.py:18-54`)
- **Table**: `organizations` | **Tenant Key**: Self (`id`) | **Primary Key**: `id` (VARCHAR 64)
- **Unique Constraints**: `slug`
- **Fields**: `id`, `name`, `slug`, `timezone` (default "Asia/Kolkata"), `business_hours_start` ("09:00"), `business_hours_end` ("18:00"), `concurrency_limit` (INT default 5), `status` ("ACTIVE"), `created_at`.
- **Relations**: 1:N with `users`, `leads`, `call_sessions`, `appointments`, `invoices`, `call_jobs`, `applications`; 1:1 with `agent_configs`, `follow_up_settings`.
- **Personal Data**: Business contact email and phone.

### 2.2 users (`models.py:56-72`)
- **Table**: `users` | **Tenant Key**: `organization_id` | **Primary Key**: `id`
- **Unique Constraints**: `email`
- **Fields**: `id`, `organization_id` (FK `organizations.id`), `name`, `email`, `role` (ADMIN, MANAGER, OPERATOR, VIEWER), `password_hash`, `must_change_password`, `password_changed_at`, `last_login`, `created_at`.
- **Personal Data**: **YES** (name, email, password hash, login timestamps).

### 2.3 leads (`models.py:74-93`)
- **Table**: `leads` | **Tenant Key**: `organization_id` | **Primary Key**: `id`
- **Fields**: `id`, `organization_id` (FK `organizations.id`), `name`, `phone`, `email`, `company`, `requirement`, `source`, `status` ("NEW"), `custom_fields` (JSON), `created_at`, `updated_at`.
- **Relations**: N:1 with `Organization`, 1:N with `CallSession`, 1:N with `Appointment`.
- **Personal Data**: **YES** (full name, phone, email, real-estate requirements, budget in custom_fields).

### 2.4 call_sessions (`models.py:95-136`)
- **Table**: `call_sessions` | **Tenant Key**: `organization_id` | **Primary Key**: `id`
- **Unique Constraints**: `call_code`, `idempotency_key`
- **Fields**: `id`, `call_code`, `organization_id` (FK `organizations.id`), `lead_id` (FK `leads.id`), `provider_call_id`, `direction` ("OUTBOUND"), `call_source` ("INSTANT_AUTO"), `called_number`, `platform_source`, `form_submission_id`, `idempotency_key`, `started_at`, `answered_at`, `ended_at`, `duration_seconds`, `ai_speaking_seconds`, `customer_speaking_seconds`, `status`, `outcome`, `recording_id`, `ai_participated`, `created_at`.
- **Relations**: 1:1 with `CallRecording`, 1:1 with `CallOutcomeIntelligence`, 1:N with `ConversationMessage`.
- **Personal Data**: **YES** (caller and callee phone numbers, full call audio metadata, timestamps).

### 2.5 conversation_messages (`models.py:138-153`)
- **Table**: `conversation_messages` | **Tenant Key**: Implicit via `call_session_id` | **Primary Key**: `id`
- **Fields**: `id`, `call_session_id` (FK `call_sessions.id`), `speaker` ("AI" or "LEAD"), `text` (Telugu text), `translation_en` (English text), `start_time`, `end_time`, `confidence`, `language` ("te-IN"), `created_at`.
- **Personal Data**: **YES** (full voice dialogue transcript, caller statements, preferences).

### 2.6 call_recordings (`models.py:155-168`)
- **Table**: `call_recordings` | **Tenant Key**: Implicit via `call_session_id` | **Primary Key**: `id`
- **Fields**: `id`, `call_session_id` (FK `call_sessions.id` UNIQUE), `storage_key`, `duration_seconds`, `format` ("mp3"), `size_bytes`, `waveform_peaks` (JSON array), `created_at`.
- **Personal Data**: **YES** (voice recording file path and biometric voice acoustic profile).

### 2.7 call_outcome_intelligence (`models.py:170-189`)
- **Table**: `call_outcome_intelligence` | **Tenant Key**: Implicit via `call_session_id` | **Primary Key**: `id`
- **Fields**: `id`, `call_session_id` (FK `call_sessions.id` UNIQUE), `summary`, `customer_intent`, `lead_quality`, `requirement`, `budget`, `timeline`, `next_action`, `sentiment`, `key_topics` (JSON), `objections` (JSON), `questions_asked` (JSON), `created_at`.
- **Personal Data**: **YES** (financial budget, buying intent, personal timelines, stated objections).

### 2.8 appointments (`models.py:191-212`)
- **Table**: `appointments` | **Tenant Key**: `organization_id` | **Primary Key**: `id`
- **Fields**: `id`, `organization_id` (FK `organizations.id`), `lead_id` (FK `leads.id`), `call_session_id` (FK `call_sessions.id`), `title`, `scheduled_at`, `status` ("CONFIRMED"), `location_or_link`, `notes`, `created_at`, `updated_at`.
- **Personal Data**: **YES** (lead name, physical meeting location, personal appointment time).

### 2.9 agent_configs (`models.py:214-239`)
- **Table**: `agent_configs` | **Tenant Key**: `organization_id` (UNIQUE) | **Primary Key**: `id`
- **Fields**: `id`, `organization_id` (FK `organizations.id` UNIQUE), `name`, `system_instructions`, `voice_speaker` ("pavithra"), `speed` (1.0), `pitch` (1.0), `language` ("te-IN"), `interruption_sensitivity`, `created_at`, `updated_at`.
- **Personal Data**: No.

### 2.10 knowledge_documents (`models.py:241-254`)
- **Table**: `knowledge_documents` | **Tenant Key**: `organization_id` | **Primary Key**: `id`
- **Fields**: `id`, `organization_id` (FK `organizations.id`), `title`, `content_text`, `source_filename`, `storage_path`, `size_bytes`, `created_at`.
- **Personal Data**: May contain contact names in uploaded brochures.

### 2.11 audit_logs (`models.py:256-270`)
- **Table**: `audit_logs` | **Tenant Key**: `organization_id` | **Primary Key**: `id`
- **Fields**: `id`, `organization_id` (FK `organizations.id`), `actor_id`, `actor_type`, `action`, `resource_type`, `resource_id`, `changes` (JSON), `created_at`.
- **Personal Data**: **YES** (admin/user action trail, IP address, user email).

### 2.12 finance_rates (`models.py:272-286`)
- **Table**: `finance_rates` | **Tenant Key**: Global (None) | **Primary Key**: `id`
- **Fields**: `id`, `name`, `rate_per_minute`, `fixed_monthly_fee`, `included_minutes`, `overage_rate`, `currency` ("INR"), `is_active`, `created_at`, `updated_at`.
- **Personal Data**: No.

### 2.13 invoices (`models.py:288-309`)
- **Table**: `invoices` | **Tenant Key**: `organization_id` | **Primary Key**: `id`
- **Unique Constraints**: `invoice_number`
- **Fields**: `id`, `organization_id` (FK `organizations.id`), `finance_rate_id` (FK `finance_rates.id`), `invoice_number`, `period_start`, `period_end`, `billed_minutes`, `subtotal`, `tax`, `total`, `status` ("PENDING"), `due_date`, `paid_at`, `created_at`.
- **Personal Data**: Billing and taxation entity names.

### 2.14 integration_configs (`models.py:311-325`)
- **Table**: `integration_configs` | **Tenant Key**: `organization_id` | **Primary Key**: `id`
- **Fields**: `id`, `organization_id` (FK `organizations.id`), `service_name`, `is_active`, `config_data` (JSON), `config_secrets` (JSON), `created_at`, `updated_at`.
- **Personal Data**: Third-party API keys, webhook URLs.

### 2.15 admin_users (`models.py:327-338`)
- **Table**: `admin_users` | **Tenant Key**: Global (None) | **Primary Key**: `id`
- **Unique Constraints**: `email`
- **Fields**: `id`, `name`, `email`, `role` ("SUPER_ADMIN"), `status` ("ACTIVE"), `password_hash`, `created_at`, `last_login`.
- **Personal Data**: **YES** (admin full name, email, credentials).

### 2.16 webhook_events (`models.py:340-350`)
- **Table**: `webhook_events` | **Tenant Key**: `organization_id` | **Primary Key**: `id`
- **Unique Constraints**: `idempotency_key`
- **Fields**: `id`, `organization_id`, `event_type`, `source`, `payload` (JSON), `status` ("RECEIVED"), `idempotency_key`, `created_at`.
- **Personal Data**: **YES** (raw incoming webhook bodies from WhatsApp, Meta Lead Ads, Plivo).

### 2.17 applications (`models.py:352-373`)
- **Table**: `applications` | **Tenant Key**: `organization_id` | **Primary Key**: `id`
- **Fields**: `id`, `organization_id` (FK `organizations.id`), `name`, `phone`, `email`, `requirement`, `budget`, `timeline`, `status` ("NEW"), `source` ("WEBSITE_FORM"), `form_payload` (JSON), `created_at`, `updated_at`.
- **Personal Data**: **YES** (public website inquiry submitter details).

### 2.18 client_payment_periods (`models.py:375-386`)
- **Table**: `client_payment_periods` | **Tenant Key**: `organization_id` | **Primary Key**: `id`
- **Fields**: `id`, `organization_id` (FK `organizations.id`), `period_start`, `period_end`, `status`, `notes`, `created_at`, `updated_at`.
- **Personal Data**: No.

### 2.19 follow_up_settings (`models.py:388-432`)
- **Table**: `follow_up_settings` | **Tenant Key**: `organization_id` | **Primary Key**: `organization_id`
- **Fields**: `organization_id` (PK, FK `organizations.id`), `enabled` (BOOL), `channel` ("WHATSAPP"), `require_consent` (BOOL), `whatsapp_phone_number_id`, `whatsapp_access_token`, `sms_auth_key`, `templates` (JSON), `brochure_url`, `location_maps_url`, `website_url`, `created_at`, `updated_at`.
- **Personal Data**: Third-party messaging credentials and marketing links.

### 2.20 call_jobs (`models.py:434-461`)
- **Table**: `call_jobs` | **Tenant Key**: `organization_id` | **Primary Key**: `id`
- **Unique Constraints**: `idempotency_key`
- **Fields**: `id`, `organization_id` (FK `organizations.id`), `lead_id` (FK `leads.id`), `phone`, `name`, `status` ("QUEUED"), `call_source`, `attempts`, `max_attempts` (3), `next_attempt_at`, `started_at`, `completed_at`, `last_error`, `idempotency_key`, `batch_id`, `payload` (JSON), `created_at`, `updated_at`.
- **Personal Data**: **YES** (target customer name, phone number, call parameters).

### 2.21 rate_history (`models.py:463-475`)
- **Table**: `rate_history` | **Tenant Key**: Global | **Primary Key**: `id`
- **Fields**: `id`, `finance_rate_id` (FK `finance_rates.id`), `rate_per_minute`, `fixed_monthly_fee`, `effective_date`, `created_at`.
- **Personal Data**: No.

### 2.22 follow_up_messages (`models.py:477-507`)
- **Table**: `follow_up_messages` | **Tenant Key**: `organization_id` | **Primary Key**: `id`
- **Unique Constraints**: `idempotency_key`
- **Fields**: `id`, `organization_id` (FK `organizations.id`), `lead_id` (FK `leads.id`), `call_session_id` (FK `call_sessions.id`), `rule_type`, `channel` ("WHATSAPP"), `to_phone`, `message_text`, `status` ("SENT"), `provider_message_id`, `error_message`, `idempotency_key`, `created_at`, `sent_at`, `delivered_at`.
- **Personal Data**: **YES** (customer phone number, outbound SMS/WhatsApp content).

---

## 3. Discrepancy Analysis: SQL vs Migrations vs Firestore (R3.2)

1. **SQLAlchemy vs Database Migrations**:
   - The CRM **does not use Alembic** or structured migration files.
   - Database tables are initialized via `Base.metadata.create_all(bind=engine)` (`backend/app/main.py:41`).
   - Ad-hoc schema evolution is handled by raw SQL `ALTER TABLE ... ADD COLUMN` statements in `backend/app/core/schema_migrate.py:12-80` (`ensure_all_schema()`).
   - Risk: If running against a production PostgreSQL database, SQLite-specific syntax (such as integer booleans `DEFAULT 1`) may fail.
2. **SQLAlchemy Models vs Firestore Collections**:
   - In SQL, 22 distinct tables exist with foreign keys, cascading deletes, and relational integrity.
   - In Firestore (`firestore.rules:24-61` and `firebase_routes.py:35-80`), only 7 collections are replicated:
     - `call_sessions`
     - `leads`
     - `appointments`
     - `applications`
     - `organizations`
     - `follow_up_messages`
     - `follow_up_settings`
   - Child tables (`conversation_messages`, `call_recordings`, `call_outcome_intelligence`) are **not** separate Firestore collections. Instead, the backend flattens them into nested arrays and objects inside the parent `call_sessions/{id}` document (`firestore_service.py:100-140`).
   - Billing, financial rates, audit logs, and internal queue jobs (`call_jobs`, `invoices`, `finance_rates`, `audit_logs`) are strictly kept in SQL and never synchronized to Firestore.

---

## 4. Personal Data & Privacy Classification (R3.4)

Under the Digital Personal Data Protection Act (DPDP), 11 of the 22 entities handle personal data:
- **Direct PII**: `leads` (name, phone, email), `users` (name, email, password), `admin_users` (name, email), `applications` (applicant name, phone, email), `appointments` (customer name, phone).
- **Communication & Biometrics**: `call_sessions` (called numbers, call timing), `conversation_messages` (spoken transcripts, dialogue text), `call_recordings` (voice audio recordings, acoustic waveform).
- **Inferred Behavioral & Financial Data**: `call_outcome_intelligence` (lead budget, intent, objections, sentiment), `follow_up_messages` (outbound message copies), `call_jobs` (dial queue records).
- **Consent Deficit**: `leads` table does not have dedicated first-class consent tracking columns. Consent is stored as arbitrary boolean keys inside `custom_fields` JSON (`messaging_consent`, `whatsapp_opt_in`) (`lead_orchestrator.py:134-137`). There is no immutable consent log or IP/timestamp proof.
