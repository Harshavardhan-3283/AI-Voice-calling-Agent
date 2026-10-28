# 12 - Target Integration Architecture & Boundary Contracts

This document specifies the technical design for the recommended **Option D (Two Systems with Event-Driven Link)** architecture, boundary contracts for connection points I1 through I9, identity mapping, and architectural reversibility.

---

## 1. System Architecture Diagram (R13.1)

```mermaid
flowchart TD
    subgraph ClientAndAdminPortals["CRM Application Layer (agent-repo)"]
        UI_Client["Client CRM Dashboard\n(Vite :3000 / React 19)"]
        UI_Admin["Company Super Admin\n(Vite :3001 / React 19)"]
        FastAPI["FastAPI Backend Service\n(Port 8000 / Python 3.11)"]
        CRM_DB[("CRM Database\n(PostgreSQL / SQLite)")]
        Firestore[("Google Cloud Firestore\n(Realtime UI Mirrors)")]
        
        UI_Client <-->|REST & JWT| FastAPI
        UI_Admin <-->|REST & Admin JWT| FastAPI
        FastAPI <--> CRM_DB
        FastAPI -.->|Async Sync| Firestore
        UI_Client -.->|onSnapshot Listeners| Firestore
    end

    subgraph IntegrationBus["Asynchronous Integration Bus"]
        BullMQ_Outbox["Transactional Outbox / BullMQ\n(Idempotent Event Bridge)"]
        Webhooks["Authenticated REST Webhooks\n(HMAC-SHA256 & Bearer Tokens)"]
    end

    subgraph VoicePlatform["Voice AI Telephony Engine (/api, /agent)"]
        Voice_API["Voice Platform API\n(Node / Express / TypeScript)"]
        Voice_DB[("Voice Database\n(PostgreSQL voice_agent)")]
        Redis_Queue[("Redis & BullMQ Engine\n(Calling Window & Concurrency)")]
        LiveKit["LiveKit Server & Media Bridge\n(WebRTC Audio Stream)"]
        Agent_Worker["LiveKit Python Agent Worker\n(Sarvam STT/TTS + Gemini LLM)"]
        Exotel["Exotel SIP Telephony Trunk\n(PSTN Inbound / Outbound)"]
        
        Voice_API <--> Voice_DB
        Voice_API <--> Redis_Queue
        Voice_API <--> LiveKit
        LiveKit <--> Agent_Worker
        LiveKit <--> Exotel
    end

    %% Bidirectional Event Connections
    FastAPI -->|I1: Dial Request| BullMQ_Outbox
    BullMQ_Outbox -->|Enqueues Dial| Voice_API

    Voice_API -->|I2: Inbound Lead Capture| Webhooks
    Voice_API -->|I3: Call Status & Billing| Webhooks
    Voice_API -->|I4: Transcript & Lead Score| Webhooks
    Voice_API -->|I5: Site Visit Booked| Webhooks
    Voice_API -->|I6: Callback Scheduled| Webhooks
    Webhooks -->|Updates CRM Tables| FastAPI

    Voice_API <-->|I7: DNC Bidirectional Sync| FastAPI
    Voice_API <-->|I8: Consent Audit Trail| FastAPI
    FastAPI <-->|I9: WhatsApp Follow-up| Webhooks
```

---

## 2. Entity Mastership & Source of Truth Matrix (R13.2)

| Entity | Master System of Record | Primary Linking Key | Replicated Fields | Trigger Event / API |
| :--- | :---: | :--- | :--- | :--- |
| **Organizations / Tenants** | **CRM** | `organizations.id` = `tenants.id` (UUID) | Name, slug, concurrency limit, calling hours | `POST /internal/tenants` on client creation |
| **Users & Authentication** | **CRM** | `users.id` (UUID) | User role, email, active status | Handled entirely within CRM; Voice uses service token |
| **Leads** | **CRM** | `leads.id` = `leads.crm_lead_id` (String) | Phone, name, requirement, qualification status | `POST /internal/leads` / `POST /api/v1/leads` |
| **Site Visits (Appointments)**| **CRM** | `appointments.id` (String) | Scheduled time, status, location, notes | Agent tool `book_site_visit` |
| **Carrier Telephony & Calls**| **Voice Platform** | `calls.id` = `call_sessions.id` (UUID) | Duration, provider ID, pulse cost, call status | Carrier webhook → `I3: Call Status Update` |
| **Call Transcripts & Audio**| **Voice Platform** | `calls.id` (UUID) | Spoken turns, audio storage key, waveform peaks | Post-call pipeline → `I4: Telemetry Ingest` |
| **Lead Profile & Score** | **Voice Platform** | `calls.lead_id` (UUID) | Score (HOT/WARM/COLD), BHK, Budget max, evidence | Prompt 14 analyzer → `I4: Telemetry Ingest` |
| **Do Not Call (DNC)** | **Voice Platform** | `dnc_numbers.phone_e164` (E.164) | Blocked timestamp, reason | Immediate webhook → `I7: DNC Sync` |
| **Consent Logs** | **Voice Platform** | `consent_logs.id` (UUID) | Legal text, IP, disclosure timestamp | Agent consent prompt → `I8: Consent Log` |
| **Callbacks** | **Voice Platform** | `callbacks.id` (UUID) | Requested IST datetime, status, attempt count | Agent tool `request_callback` → `I6: Callback` |
| **WhatsApp Messages** | **CRM** | `follow_up_messages.id` (UUID) | Message body, status, Meta message ID | Agent tool / auto follow-up → `I9: WhatsApp` |

---

## 3. Boundary Contract Specifications (I1 to I9) (R13.3)

All boundary endpoints are authenticated via HTTP header:
`Authorization: Bearer <INTERNAL_SERVICE_TOKEN>` or `X-Telephony-Signature: <HMAC_HEX>`.

### I1: CRM Dial Request (`POST /internal/dial`)
- **Sender**: CRM Backend | **Receiver**: Voice Platform API
- **Endpoint**: `POST /internal/dial`
- **Request Body**:
  ```json
  {
    "organization_id": "00000000-0000-0000-0000-000000000001",
    "lead_id": "lead_1729230000_a1b2",
    "phone_e164": "+919876543210",
    "name": "Suresh Reddy",
    "requirement": "3BHK Flat in Kokapet",
    "idempotency_key": "crm_job_1729230000_9876543210"
  }
  ```
- **Idempotency Key**: `crm_job_{job_id}_{phone_e164}`
- **Error Codes**: `400 BAD_REQUEST`, `403 DNC_BLOCKED`, `403 OUTSIDE_HOURS`, `429 CONCURRENCY_EXHAUSTED`
- **Retry Rule**: CRM retries up to 3 times on 429 or 5xx with exponential backoff (2 min, 5 min, 15 min).

### I2: Inbound Lead Capture (`POST /api/v1/webhooks/incoming-lead`)
- **Sender**: Voice Platform | **Receiver**: CRM Backend
- **Endpoint**: `POST /api/v1/webhooks/incoming-lead`
- **Request Body**:
  ```json
  {
    "organization_id": "00000000-0000-0000-0000-000000000001",
    "phone": "+919876543210",
    "name": "Inbound Caller",
    "source": "INBOUND_PHONE_CALL",
    "idempotency_key": "voice_lead_call_8829102"
  }
  ```
- **Idempotency Key**: `voice_lead_{call_id}`
- **Retry Rule**: BullMQ worker retries up to 5 times.

### I3: Call Status & Telemetry (`POST /api/v1/webhooks/voice-telemetry`)
- **Sender**: Voice Platform | **Receiver**: CRM Backend
- **Endpoint**: `POST /api/v1/webhooks/voice-telemetry`
- **Request Body**:
  ```json
  {
    "call_id": "7f4ad29e-862a-4b0f-bc3f-f24260f8b3c0",
    "organization_id": "00000000-0000-0000-0000-000000000001",
    "lead_id": "lead_1729230000_a1b2",
    "status": "COMPLETED",
    "duration_seconds": 142,
    "cost_telephony": 1.4200,
    "started_at": "2026-10-18T14:00:00+05:30",
    "ended_at": "2026-10-18T14:02:22+05:30",
    "recording_url": "https://storage.voice.agent.io/recordings/call_123.mp3",
    "idempotency_key": "telemetry_7f4ad29e_COMPLETED"
  }
  ```
- **Idempotency Key**: `telemetry_{call_id}_{status}`
- **Retry Rule**: 5 retries with backoff.

### I4: Transcripts & Intelligence (`POST /api/v1/calls/{call_id}/telemetry`)
- **Sender**: Voice Platform | **Receiver**: CRM Backend
- **Request Body**:
  ```json
  {
    "call_id": "7f4ad29e-862a-4b0f-bc3f-f24260f8b3c0",
    "summary": "Customer confirmed budget of ₹1.2 Cr, requested site visit this Saturday.",
    "lead_score": "HOT",
    "profile": { "bhk": 3, "budget_max_lakhs": 120, "timeline_months": 2, "visit_intent": "yes" },
    "dialogues": [
      { "speaker": "AI", "text": "నమస్కారం అండి...", "translation_en": "Hello sir...", "start_time": 0.0, "end_time": 3.5 }
    ],
    "idempotency_key": "intel_7f4ad29e"
  }
  ```
- **Idempotency Key**: `intel_{call_id}`
- **Retry Rule**: 5 retries.

### I5: Site Visit Booking (`POST /api/v1/appointments`)
- **Sender**: Voice Agent Tool | **Receiver**: CRM Backend
- **Request Body**:
  ```json
  {
    "organization_id": "00000000-0000-0000-0000-000000000001",
    "lead_id": "lead_1729230000_a1b2",
    "call_session_id": "7f4ad29e-862a-4b0f-bc3f-f24260f8b3c0",
    "title": "Site Visit - Kokapet Luxury Villas",
    "scheduled_at": "2026-10-24T11:00:00+05:30",
    "notes": "Booked autonomously by Telugu Voice Agent during call."
  }
  ```
- **Idempotency Key**: `apt_{lead_id}_{scheduled_at}`
- **Retry Rule**: 3 immediate retries; agent provides spoken voice feedback to caller.

### I6: Callback Scheduled (`POST /api/v1/callbacks/sync`)
- **Sender**: Voice Platform | **Receiver**: CRM Backend
- **Request Body**:
  ```json
  {
    "callback_id": "cb_881920",
    "lead_id": "lead_1729230000_a1b2",
    "organization_id": "00000000-0000-0000-0000-000000000001",
    "requested_for": "2026-10-19T10:30:00+05:30",
    "status": "scheduled"
  }
  ```

### I7: DNC Synchronization (`POST /internal/dnc`)
- **Sender**: Bidirectional | **Receiver**: Both
- **Request Body**:
  ```json
  {
    "tenant_id": "00000000-0000-0000-0000-000000000001",
    "phone_e164": "+919876543210",
    "reason": "Caller requested DNC in Telugu during outbound call"
  }
  ```
- **Idempotency Key**: `dnc_{tenant_id}_{phone_e164}`
- **Retry Rule**: Indefinite retry into dead-letter storage until acknowledged.

---

## 4. Identity & Tenancy Mapping (R13.4)

1. **Tenant ID**: Standardized on UUID v4. CRM `organizations.id` maps directly to Voice Platform `tenants.id` 1:1.
2. **Lead ID**: CRM generates `lead_{timestamp}_{shortuuid}`. When the voice platform dials or intakes a lead, it accepts and stores `crm_lead_id` alongside its internal numeric/UUID primary key.
3. **User ID**: CRM `users.id` represents portal operators. Voice Platform API is a backend worker service that never needs individual user logins, authenticating via `INTERNAL_API_TOKEN`.

---

## 5. Architectural Decision Reversibility (R13.5)

| Decision | Difficulty to Reverse Later | Classification | Rationale & Protection Strategy |
| :--- | :---: | :---: | :--- |
| **Option D (Event-Driven Link)** | Easy | **REVERSIBLE** | Clean REST/JSON boundary contracts allow swapping or merging either system without altering business logic. |
| **PostgreSQL as Primary Database** | Moderate | **EXPENSIVE** | Migrating from SQLite to PostgreSQL is foundational. SQLite cannot support 100k leads or concurrent workers. |
| **Tenant ID as Shared UUID Key** | High | **EXPENSIVE** | If tenant IDs diverge into distinct formats, all cross-system queries and outbox messages require mapping tables. |
| **Voice Platform as DNC & Compliance Authority** | Moderate | **REVERSIBLE** | If CRM later adds DNC tables, compliance authority can be migrated via API without breaking calling logic. |
| **FastAPI Backend for CRM UI** | Easy | **REVERSIBLE** | The CRM frontend consumes standard JSON REST endpoints; the Python backend could be replaced by Node if desired later. |

---

## 6. Meeting Scale Targets (R13.6)

1. **20 Tenants (Builders)**:
   - Handled via `organization_id` indexing on both PostgreSQL databases.
2. **100,000 Leads**:
   - Requires running CRM against PostgreSQL (`DATABASE_URL=postgresql://...`).
   - Add composite indexes: `CREATE INDEX idx_leads_org_created ON leads(organization_id, created_at DESC)`.
3. **20 Concurrent Calls**:
   - Voice Platform BullMQ concurrency limiter (`maxConcurrentCalls: 5` per tenant, 20 platform total) strictly gates carrier channels.
4. **50 Dashboard Users**:
   - Stateless JWT tokens cached in browser local storage; zero database session locking.
5. **95% of API List Requests < 300 ms**:
   - Eager-loading relational joins (`joinedload`) and indexed cursor pagination ensure sub-50ms query times.
