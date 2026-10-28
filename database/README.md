# Database Schema & Architecture Guide

This directory contains the production-ready database scripts to recreate, migrate, index, seed, and verify the entire database topology for both the **Voice Agent Engine** and the **CRM Platform**.

---

## 1. Architecture Overview

The system uses a decoupled dual-database architecture:

1. **Voice Agent Engine Database (`voice_agent`)**:
   - **Engine**: PostgreSQL 16
   - **Role**: High-throughput telemetry, real-time call state machines, audio stream session management, LiveKit/Vobiz event streams, call recordings, live transcript turns, DNC registry, and consent audit logs.
   - **Port**: `5434` (Docker mapping) -> `5432` (internal)
   - **Path**: `database/postgres/`

2. **CRM & Super Admin Portal Database (`voice_crm`)**:
   - **Engine**: SQLite (Development) / PostgreSQL (Production)
   - **Role**: Client accounts, organizations, multi-tenant RBAC users, lead pipelines, appointment bookings, webhook event triggers, financial rate ledgers, and billing invoices.
   - **Path**: `database/crm/`

---

## 2. Directory Structure

```text
database/
├── README.md                          # Comprehensive documentation & ER diagrams
├── setup_all.sh                       # Master script to recreate & verify all databases
├── postgres/                          # Voice Agent Engine (PostgreSQL)
│   ├── 00_init.sql                   # Cryptographic extensions & session settings
│   ├── 01_schema.sql                 # Core table definitions, PKs, FKs & constraints
│   ├── 02_indexes.sql                # Performance, composite & partial indexes
│   ├── 03_seed_data.sql              # Baseline tenants, demo agent, Vennela Heights facts
│   └── recreate_postgres.sh          # PostgreSQL recreation & verification CLI
└── crm/                               # CRM Platform (SQL / SQLite / PostgreSQL)
    ├── 01_crm_schema.sql             # CRM table definitions, PKs, FKs & constraints
    ├── 02_crm_indexes.sql            # Performance indexes for CRM queries & queues
    ├── 03_crm_seed.sql               # Default client org (asus), admin user, finance rates
    └── recreate_crm.sh               # CRM database recreation & verification CLI
```

---

## 3. Entity-Relationship Diagrams

### Voice Agent Engine (PostgreSQL)

```mermaid
erDiagram
    tenants ||--o{ agents : owns
    tenants ||--o{ leads : contains
    tenants ||--o{ calls : logs
    tenants ||--o{ business_profile_versions : publishes
    tenants ||--o{ dnc_numbers : enforces
    tenants ||--o{ consent_logs : audits
    tenants ||--o{ crm_links : maps
    tenants ||--o{ crm_events_outbox : queues
    business_profile_versions ||--o{ profile_projects : defines
    agents ||--o{ phone_numbers : allocated
    leads ||--o{ calls : receives
    leads ||--o{ callbacks : schedules
    calls ||--o{ call_transcript_turns : transcribes
    calls ||--o{ call_recordings : stores
    calls ||--o{ call_events : streams
```

### CRM Platform

```mermaid
erDiagram
    organizations ||--o{ users : employs
    organizations ||--o{ agent_configs : configures
    organizations ||--o{ leads : manages
    organizations ||--o{ call_sessions : tracks
    organizations ||--o{ appointments : schedules
    organizations ||--o{ call_jobs : enqueues
    organizations ||--o{ invoices : bills
    organizations ||--o{ business_profiles : customizes
    leads ||--o{ call_sessions : participates
    leads ||--o{ appointments : books
    call_sessions ||--o{ conversation_messages : records
    call_sessions ||--o| call_recordings : attaches
    call_sessions ||--o| call_outcome_intelligence : analyzes
```

---

## 4. Table Catalog

### A. Voice Agent Engine Tables (`database/postgres/`)

| # | Table Name | Description | Key Relationships |
|---|---|---|---|
| 1 | `tenants` | Root tenant entity representing client organizations | FK to `business_profile_versions` |
| 2 | `business_profile_versions` | Versioned business facts, qualifying questions, and tone rules | FK to `tenants` |
| 3 | `profile_projects` | Multi-project facts and pricing approved for an agent version | FK to `business_profile_versions` |
| 4 | `agents` | Voice agent personas, language mode, voice ID, and prompts | FK to `tenants` |
| 5 | `phone_numbers` | Inbound/Outbound telephony numbers (SIP DIDs) | FK to `tenants`, `agents` |
| 6 | `leads` | Target customer records with language preferences & scores | FK to `tenants` |
| 7 | `calls` | Real-time call sessions, status transitions & telephony costs | FK to `tenants`, `leads`, `agents` |
| 8 | `callbacks` | Scheduled return calls requested by customers | FK to `leads`, `calls` |
| 9 | `consent_logs` | Immutable audit log of call recording consent | FK to `tenants`, `leads` |
| 10 | `dnc_numbers` | Do-Not-Call registry enforced at dial time | FK to `tenants` |
| 11 | `call_events` | Granular telephony, WebSocket, and speech events | FK to `calls` |
| 12 | `call_recordings` | Stereo WAV/MP3 recording files & Cloudflare R2 sync metadata | FK to `calls` |
| 13 | `call_transcript_turns` | Incremental real-time dialogue turns with millisecond timing | FK to `calls` |
| 14 | `api_keys` | Platform ingestion keys for service-to-service auth | FK to `tenants` |
| 15 | `crm_links` | Maps external CRM organization IDs to internal tenant UUIDs | FK to `tenants` |
| 16 | `crm_events_outbox` | Resilient outbox for webhook event delivery to CRM | FK to `tenants` |
| 17 | `demo_requests` | Inbound leads from public marketing landing pages | Standalone |

---

### B. CRM Platform Tables (`database/crm/`)

| # | Table Name | Description | Key Relationships |
|---|---|---|---|
| 1 | `organizations` | Client accounts with calling quotas, rates, and budgets | Master Entity |
| 2 | `users` | Client operators, managers, and admins with hashed passwords | FK to `organizations` |
| 3 | `admin_users` | Super admin accounts managing platform-wide clients | Master Entity |
| 4 | `agent_configs` | Dynamic agent personas, business hours, and greeting text | FK to `organizations` |
| 5 | `leads` | Customer pipeline with DNC status and preferred language | FK to `organizations` |
| 6 | `call_sessions` | Call telemetry, talk duration, sentiment, and voice sync | FK to `organizations`, `leads` |
| 7 | `conversation_messages` | Full conversation dialogue turns and confidence scores | FK to `call_sessions` |
| 8 | `call_recordings` | Audio recording metadata, duration, and waveform peak arrays | FK to `call_sessions` |
| 9 | `call_outcome_intelligence`| AI-extracted intent, budget, readiness, and objection analysis | FK to `call_sessions` |
| 10 | `appointments` | Booked site visits and consultations | FK to `organizations`, `leads` |
| 11 | `applications` | Inbound web forms and landing page lead captures | FK to `organizations` |
| 12 | `call_jobs` | Persistent outbound calling queue respecting concurrency | FK to `organizations` |
| 13 | `api_keys` | Client API keys for webhook lead injection | FK to `organizations` |
| 14 | `business_profiles` | Client business guidelines, service areas, and agent rules | FK to `organizations` |
| 15 | `business_profile_projects`| Multi-project real estate / service offerings | FK to `business_profiles` |
| 16 | `crm_profile_versions` | Published business profile snapshots | FK to `organizations` |
| 17 | `client_payment_periods`| Metered billing cycles and total billable minute records | FK to `organizations` |
| 18 | `invoices` | Generated invoices and payment status | FK to `organizations` |
| 19 | `finance_rates` | Master per-minute rate tiers (Standard, Enterprise, Startup)| Master Entity |
| 20 | `rate_history` | Audit trail of rate revisions and who changed them | FK to `organizations` |
| 21 | `audit_logs` | Security activity log for every mutation | FK to `organizations` |
| 22 | `dnc_audit_logs` | Audit trail of DNC additions and removals | FK to `organizations` |
| 23 | `follow_up_settings` | Automatic WhatsApp & SMS trigger rules | FK to `organizations` |
| 24 | `follow_up_messages` | Queued and sent WhatsApp/SMS messages | FK to `organizations` |
| 25 | `integration_configs` | External CRM, webhook, and provider credentials | Master Entity |
| 26 | `knowledge_documents` | Uploaded product documents and business brochures | FK to `organizations` |
| 27 | `webhook_events` | Inbound webhook audit logs from telephony providers | FK to `organizations` |

---

## 5. How to Recreate the Databases

### Option 1: Master Script (Recommended)
Run the master orchestrator to verify and apply all schemas and seeds:

```bash
# Apply schemas and seed initial demo data
./database/setup_all.sh --seed

# Recreate everything from a completely clean slate (drops and recreates)
./database/setup_all.sh --drop --seed
```

---

### Option 2: Step-by-Step PostgreSQL Setup

Using Docker (Default):
```bash
# 1. Apply extensions & session settings
docker exec -i voice_agent_postgres psql -U postgres -d voice_agent < database/postgres/00_init.sql

# 2. Create tables and foreign keys
docker exec -i voice_agent_postgres psql -U postgres -d voice_agent < database/postgres/01_schema.sql

# 3. Create performance indexes
docker exec -i voice_agent_postgres psql -U postgres -d voice_agent < database/postgres/02_indexes.sql

# 4. Seed initial data
docker exec -i voice_agent_postgres psql -U postgres -d voice_agent < database/postgres/03_seed_data.sql
```

Using the CLI script:
```bash
./database/postgres/recreate_postgres.sh --seed
```

---

### Option 3: Step-by-Step CRM Database Setup

Using SQLite CLI:
```bash
sqlite3 backend/voice_crm.db < database/crm/01_crm_schema.sql
sqlite3 backend/voice_crm.db < database/crm/02_crm_indexes.sql
sqlite3 backend/voice_crm.db < database/crm/03_crm_seed.sql
```

Using the CLI script:
```bash
./database/crm/recreate_crm.sh --seed
```

---

## 6. Verification Queries

### Verify PostgreSQL Table & Index Counts
```sql
SELECT 
    COUNT(*) AS total_tables,
    (SELECT COUNT(*) FROM information_schema.table_constraints WHERE constraint_type = 'FOREIGN KEY') AS total_foreign_keys,
    (SELECT COUNT(*) FROM pg_indexes WHERE schemaname = 'public') AS total_indexes
FROM information_schema.tables 
WHERE table_schema = 'public' AND table_type = 'BASE TABLE';
```
*Expected Output: 18 tables, 23 foreign keys, 64 indexes.*

### Verify CRM Table & Index Counts
```sql
SELECT 
    (SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%') AS total_tables,
    (SELECT COUNT(*) FROM sqlite_master WHERE type = 'index' AND name NOT LIKE 'sqlite_%') AS total_indexes;
```
*Expected Output: 27 tables, 43 indexes.*
