# 05 - End-to-End Business Flow Analysis & State Machine

This document traces the ten standard CRM lifecycle flows (F1 to F10) through `agent-repo` code, provides Mermaid sequence diagrams, and documents the lead state machine.

---

## 1. Lead State Machine (R6.3)

### 1.1 Status Values in Code
The `Lead.status` column (`backend/app/models/models.py:85`) defines the following status string values:
- `NEW` (Default at creation)
- `PENDING_CALL` (Set when queued via bulk import)
- `CONTACTED` (Set after call attempt)
- `INTERESTED` (Set if customer expresses interest)
- `QUALIFIED` (Set during AI instant call orchestrator)
- `APPOINTMENT_BOOKED` (Set when appointment is confirmed)
- `NOT_INTERESTED` (Terminal rejection)
- `CONVERTED` (Customer finalized property booking)
- `UNREACHABLE` (Call failed or unanswered)

### 1.2 Transition Enforcement
> **TRANSITIONS ARE NOT ENFORCED IN CODE.**
There is no state machine validator, enum constraint, or transition guard in SQLAlchemy models, Pydantic schemas, or route handlers. Any string can be written to `lead.status` at any time.

```mermaid
stateDiagram-v2
    [*] --> NEW : Webhook / Manual / Form
    [*] --> PENDING_CALL : Bulk CSV with queue_calls=true
    PENDING_CALL --> QUALIFIED : Worker calls lead_orchestrator
    NEW --> QUALIFIED : Instant Dial / Simulation
    QUALIFIED --> APPOINTMENT_BOOKED : Call books appointment
    QUALIFIED --> NOT_INTERESTED : Customer rejects
    QUALIFIED --> UNREACHABLE : Carrier No Answer / Busy
    APPOINTMENT_BOOKED --> CONVERTED : Deal closed (manual)
```

---

## 2. Business Flow Traces (F1 to F10) (R6.1, R6.2)

### F1: A Lead Arrives
- **Triggers**:
  1. Public Website Form: `POST /api/v1/applications/submit` (`applications.py:255`).
  2. External CRM Webhook: `POST /api/v1/webhooks/incoming-lead` (`webhooks.py:310`).
  3. Client Dashboard Manual Entry: `POST /api/v1/leads` (`leads.py:53`).
  4. Excel/CSV Bulk Upload: `POST /api/v1/leads/bulk-import` (`leads.py:238`).
- **Steps & Evidence**:
  1. Validates phone number and name (`leads.py:282-297`, `applications.py:270-285`).
  2. Queries existing lead by `(phone, organization_id)` (`leads.py:298`). If found, updates requirement; if new, generates `lead_{timestamp}_{uuid}` (`leads.py:303-306`).
  3. Inserts row into `leads` table (`leads.py:322`).
  4. Synchronizes lead record to Google Cloud Firestore collection `leads/{id}` (`leads.py:326-335`).
  5. If `queue_calls=True` or `submit` was called, enqueues `CallJob` into SQLite queue (`leads.py:341-358`).
- **Side Effects**: Broadcasts `call_started` event over WebSocket `/ws/live-calls` if outbound calling begins.
- **Error Handling**: Returns HTTP 400 for missing name or invalid phone (<10 digits); Firestore sync errors are caught and logged without aborting SQL commit (`leads.py:336-337`).

```mermaid
sequenceDiagram
    autonumber
    actor Visitor as Website Lead
    participant Form as Public Web Form
    participant API as FastAPI (applications.py)
    participant DB as SQLite / Postgres
    participant FS as Cloud Firestore
    participant Queue as CallQueue (call_jobs)

    Visitor->>Form: Submit name, phone, requirement
    Form->>API: POST /api/v1/applications/submit (X-API-Key)
    API->>DB: Check (phone, org_id) deduplication
    API->>DB: INSERT INTO leads (status='NEW')
    API->>FS: Set doc leads/{lead_id}
    API->>Queue: Enqueue CallJob (status='QUEUED')
    API-->>Form: 200 OK (lead_id, call_queued=true)
```

---

### F2: A Lead is Assigned to a User or Team
- **Status**: **NOT PRESENT.**
- **Evidence**: The `leads` table (`models.py:74-93`) lacks `assigned_to`, `owner_id`, or `team_id` columns. There are no assignment endpoints or assignment rules in `leads.py` or any other router.

---

### F3: A User Contacts a Lead (Call, Message, Email, Note)
- **Trigger**: User clicks "Instant Call" in Client Portal (`POST /api/v1/leads/instant-call` - `leads.py:186`).
- **Steps & Evidence**:
  1. Checks organization status; rejects if deactivated (`lead_orchestrator.py:94-98`).
  2. Loads agent configuration and training instructions for the organization (`lead_orchestrator.py:101-109`).
  3. Creates or updates `Lead` (`lead_orchestrator.py:114-147`).
  4. Dispatches Plivo outbound call or runs carrier simulation (`lead_orchestrator.py:175-180`, `plivo_service.py:19-44`).
  5. Spawns simulated LiveKit agent room (`lead_orchestrator.py:182-187`, `livekit_service.py:18-38`).
  6. Synthesizes/generates Telugu dialogue sequence via Sarvam AI (`lead_orchestrator.py:190-197`).
  7. Inserts `CallSession`, `CallRecording`, `ConversationMessage` rows, and `CallOutcomeIntelligence` (`lead_orchestrator.py:215-294`).
  8. If booked, inserts `Appointment` (`lead_orchestrator.py:299-315`).
  9. Broadcasts WebSocket event to dashboard (`lead_orchestrator.py:348-356`).
- **Side Effects**: Dispatches post-call WhatsApp/SMS follow-up if configured (`lead_orchestrator.py:407-410`).
- **Error Handling**: Caught exceptions log to logger; if carrier fails, returns error object.

```mermaid
sequenceDiagram
    autonumber
    actor AgentUser as Portal Operator
    participant API as FastAPI (leads.py)
    participant Orch as LeadOrchestrator
    participant Plivo as Plivo Carrier / Sim
    participant Sarvam as Sarvam Telugu AI
    participant DB as SQL DB
    participant WS as WebSocket Clients

    AgentUser->>API: POST /api/v1/leads/instant-call
    API->>Orch: execute_instant_lead_call()
    Orch->>Plivo: initiate_outbound_call()
    Orch->>Sarvam: generate_instant_telugu_dialogue()
    Orch->>DB: INSERT CallSession, Messages, Recording, Intelligence
    Orch->>WS: Broadcast call_completed
    Orch-->>API: Call outcome & appointment summary
    API-->>AgentUser: 200 OK (call_id, summary)
```

---

### F4: A Follow-Up Task or Reminder is Created and Fires
- **Trigger**: Automatic invocation upon call completion (`lead_orchestrator.py:407-410`) or manual test (`POST /api/v1/follow-up/test` - `follow_up.py:95`).
- **Steps & Evidence**:
  1. Evaluates outcome against `FollowUpSettings` (`follow_up_service.py:460-475`).
  2. Verifies customer messaging consent (`follow_up_service.py:480-492`).
  3. Resolves message body from template with dynamic tags `{{name}}`, `{{org}}`, `{{requirement}}`, `{{maps}}` (`follow_up_service.py:278-312`).
  4. Calls WhatsApp Cloud API (`whatsapp_service.py:136-170`) or MSG91/Twilio (`sms_service.py:87-140`).
  5. Inserts `FollowUpMessage` log into SQL and Firestore (`follow_up_service.py:390-440`).
- **Delayed Execution**: **NOT PRESENT.** Immediate synchronous dispatch only. There is no scheduled cron or delayed queue for reminders 24 hours later.

---

### F5: A Site Visit is Booked, Changed, or Cancelled
- **Trigger**:
  - Booked by AI Call: `lead_orchestrator.py:299-315`.
  - Created manually: `POST /api/v1/appointments` (`appointments.py:56`).
  - Rescheduled: `POST /api/v1/appointments/{id}/reschedule` (`appointments.py:202`).
  - Cancelled: `DELETE /api/v1/appointments/{id}` (`appointments.py:165`).
- **Steps & Evidence**:
  1. Validates `scheduled_at` timestamp.
  2. Inserts or updates `appointments` row (`appointments.py:108-115`).
  3. Replicates update to Cloud Firestore `appointments/{id}` (`appointments.py:120-128`).
- **Side Effects**: If booked during a call, triggers appointment follow-up WhatsApp message (`follow_up_service.py:24-26`).

---

### F6: A Lead Moves Through Stages up to a Closed Deal, and a Deal is Lost
- **Status**: **PARTIAL.**
- **Evidence**:
  - Lead `status` column can be set to `QUALIFIED`, `NOT_INTERESTED`, or `CONVERTED`.
  - Pipeline stages, deal entities, revenue amounts, deal probability, and deal loss reasons are **NOT PRESENT** (no `deals` or `stages` table exists).

---

### F7: A User is Created, a Role Changes, a User Leaves
- **Status**: **PARTIAL.**
- **Evidence**:
  - Company Super Admin can create client organization initial admin (`company.py:345-375`) and platform admin users (`company.py:2090-2125`).
  - Super Admin can deactivate an admin user (`PATCH /company/settings/admin-users/{id}/status` - `company.py:2131`).
  - Client organization user invites, role editing, and member deletions are **NOT PRESENT** (only `GET /settings/users` exists; no write routes).

---

### F8: A Report or Dashboard is Built
- **Trigger**: Client opens dashboard (`GET /api/v1/analytics/overview` - `analytics.py:14`).
- **Steps & Evidence**:
  1. Enforces tenant scope via `require_client_org_id` (`deps.py:105`).
  2. Executes aggregations via `analytics_service.get_dashboard_metrics` (`backend/app/services/analytics_service.py:15-120`).
  3. Computes: `total_calls`, `ai_completed`, `ai_human_transfers`, `conversion_rate`, `avg_duration_seconds`, `leads_by_status`, and hourly calling distributions.
  4. Returns `DashboardMetrics` schema for Recharts visualization (`schemas.py:280-305`).

---

### F9: File Upload or Document Flow
- **Trigger**: Operator uploads Knowledge Base document (`POST /api/v1/agent/knowledge-base/upload` - `agent.py:110`).
- **Steps & Evidence**:
  1. Accepts `UploadFile` (multipart/form-data).
  2. Validates extension: `.pdf`, `.txt`, `.docx`.
  3. Extracts raw text into memory (`agent.py:130-160`).
  4. Inserts row into `knowledge_documents` table (`agent.py:170`).
  5. The extracted text is concatenated into `agent_configs.system_instructions` for AI prompts (`agent.py:185`).

---

### F10: Notification Flow (Email, SMS, WhatsApp, In-App)
- **Email**: Dispatches onboarding HTML email to new client contact via Resend REST API or SMTP (`email_service.py:96-180`).
- **WhatsApp**: Dispatches brochure and site location map via Meta Graph API v19.0 (`whatsapp_service.py:106-134`).
- **SMS**: Dispatches confirmation via MSG91 flow API or Twilio REST API (`sms_service.py:104-166`).
- **In-App Live Telemetry**: Broadcasts real-time events (`call_started`, `call_updated`, `call_completed`) over `/ws/live-calls` WebSocket to active browser dashboards (`websocket.py:80-120`).
