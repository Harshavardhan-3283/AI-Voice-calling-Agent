# 10 - Platform Integration Map & Contract Points

This document defines the 12 connection points (I1 through I12) bridging the CRM (`agent-repo`) and the Telugu Voice AI Platform (`/api`, `/agent`). The machine-readable catalog is [10-integration-map.csv](10-integration-map.csv).

---

## 1. Summary of Connection Points (R11)

| ID | Connection Name | Direction | Trigger | Effort Size | Risk Level | Primary Source of Truth |
| :-: | :--- | :---: | :--- | :---: | :---: | :---: |
| **I1** | Lead created in CRM starts a call | CRM → Voice | Manual dial, Webhook, or Bulk CSV Queue | **M** (8–24h) | Medium | CRM |
| **I2** | Lead created by voice platform appears in CRM | Voice → CRM | Inbound call from new phone or external ad intake | **S** (≤8h) | Low | Voice Platform |
| **I3** | Call started, answered, completed (status & cost) | Voice → CRM | Exotel carrier telephony webhooks | **M** (8–24h) | Low | Voice Platform |
| **I4** | Transcript, summary, lead profile & score | Voice → CRM | Call ended & LLM post-call analyzer finishes | **M** (8–24h) | Medium | Voice Platform |
| **I5** | Site visit booked or changed by voice agent | Voice → CRM | Agent executes `book_site_visit` tool | **S** (≤8h) | Low | CRM |
| **I6** | Callback requested by agent | Voice → CRM | Agent executes `request_callback` tool | **M** (8–24h) | Medium | Voice Platform |
| **I7** | Not interested & DNC sync in both directions | Both | Agent calls `add_to_dnc` or CRM user flags DNC | **M** (8–24h) | High | Voice Platform |
| **I8** | Consent records and legal proof | Both | Customer verbal consent or web form checkbox | **M** (8–24h) | High | Voice Platform |
| **I9** | WhatsApp message sent & delivery status | Both | Follow-up auto trigger or Meta delivery webhook | **S** (≤8h) | Low | CRM |
| **I10**| User & role mapping between systems | CRM → Voice | Super Admin creates/updates client user in CRM | **S** (≤8h) | Low | CRM |
| **I11**| Tenant mapping (1 CRM Org = 1 Voice Tenant) | CRM → Voice | Master client created in CRM Company Admin | **S** (≤8h) | Low | CRM |
| **I12**| Re-sync & conflict handling after outage | Both | System recovery after network partition/downtime | **L** (24–80h) | High | Split (per entity) |

*Effort Scale: **S** (up to 8 hours), **M** (8 to 24 hours), **L** (24 to 80 hours), **XL** (above 80 hours).*

---

## 2. Detailed Technical Specifications (I1 to I12)

### I1: Lead Created in CRM Starts a Call (CRM → Voice)
- **Trigger**: CRM user clicks "Instant Call" on a lead (`LeadsPage.tsx`), or the queue worker claims a `CallJob` (`call_queue_service.py:128`).
- **Payload Fields**: `{ "lead_id": str, "organization_id": str, "phone": str, "name": str, "requirement": str, "idempotency_key": str }`.
- **CRM Mapping**: `call_jobs.id` → Voice Platform `enqueueDialLead`.
- **Missing in CRM**: Instead of invoking the simulated `lead_orchestrator`, CRM worker needs an HTTP client calling Voice Platform `POST /internal/dial`.
- **Idempotency Key**: `crm_job_{job_id}_{phone}`.
- **Retry Rule**: 3 retries with exponential backoff (2 min, 5 min, 15 min).

### I2: Lead Created by Voice Platform Appears in CRM (Voice → CRM)
- **Trigger**: Inbound call from unknown phone number via Exotel SIP stream, or ad webhook hit on `/webhooks/leads`.
- **Payload Fields**: `{ "phone_e164": str, "tenant_id": str, "name": str, "source": str, "requirement": str }`.
- **CRM Mapping**: Target `POST /api/v1/leads` or `POST /api/v1/webhooks/incoming-lead`.
- **Idempotency Key**: `voice_lead_{lead_id}`.
- **Retry Rule**: Postgres transactional outbox table with BullMQ worker retry; up to 5 attempts.

### I3: Call Started, Answered, Completed (Voice → CRM)
- **Trigger**: Telephony provider webhook on Voice Platform (`api/src/routes/telephony.ts:217-340`).
- **Payload Fields**: `{ "call_id": str, "provider_call_id": str, "status": "ringing"|"answered"|"completed"|"failed", "duration_seconds": int, "cost_telephony": float, "started_at": iso8601, "ended_at": iso8601 }`.
- **CRM Mapping**: Updates `call_sessions` table (`call_sessions.status`, `call_sessions.duration_seconds`).
- **Missing in CRM**: CRM needs an authenticated webhook receiver `POST /api/v1/webhooks/voice-telemetry`.
- **Idempotency Key**: `call_status_{call_id}_{status}`.

### I4: Transcript, Summary, Lead Profile & Score (Voice → CRM)
- **Trigger**: Voice call ends, LiveKit Python agent flushes turn-by-turn dialogue, and Prompt 14 lead scoring evaluates profile (`agent/lead_scoring.py`).
- **Payload Fields**:
  ```json
  {
    "call_id": "call_123",
    "lead_id": "lead_456",
    "summary": "Caller looking for 3BHK in Gachibowli, budget ₹1.2 Cr...",
    "score": "HOT",
    "score_reasons": ["site_visit_booked", "budget_and_bhk_set"],
    "profile": { "bhk": 3, "budget_max_lakhs": 125, "timeline_months": 2, "visit_intent": "yes" },
    "messages": [
      { "speaker": "AI", "text": "నమస్కారం అండి...", "translation_en": "Hello...", "start_time": 0.0, "end_time": 3.2 }
    ]
  }
  ```
- **CRM Mapping**: `conversation_messages` (batch insert), `call_outcome_intelligence`, and `leads.profile`.
- **Idempotency Key**: `voice_intel_{call_id}`.
- **Retry Rule**: BullMQ retry with exponential backoff (up to 5 attempts).

### I5: Site Visit Booked or Changed by Voice Agent (Voice → CRM)
- **Trigger**: Python LiveKit agent calls `book_site_visit(date, time_slot)` tool (`agent/tools.py`).
- **Payload Fields**: `{ "lead_id": str, "organization_id": str, "date": "YYYY-MM-DD", "time_slot": "HH:MM", "notes": str }`.
- **CRM Mapping**: `appointments` table (`appointments.scheduled_at`, `status = "CONFIRMED"`).
- **Idempotency Key**: `voice_apt_{lead_id}_{date}_{time_slot}`.
- **Retry Rule**: 3 retries; if rejected, agent informs caller in Telugu to pick another slot.

### I6: Callback Requested by Agent (Voice → CRM)
- **Trigger**: Python LiveKit agent calls `request_callback(preferred_time, preferred_date)` tool (`agent/tools.py:120-160`).
- **Payload Fields**: `{ "callback_id": str, "lead_id": str, "tenant_id": str, "requested_for": iso8601, "reason": str }`.
- **Handling**: Voice Platform is the authoritative engine for callbacks (Prompt 16 BullMQ job `callback:<id>` enforcing 09:00–21:00 window). Voice Platform pushes scheduled callback record to CRM for display in dashboard.
- **Idempotency Key**: `voice_cb_{callback_id}`.

### I7: Not Interested & DNC Sync in Both Directions (Both)
- **Trigger**:
  - Voice agent calls `add_to_dnc()` or `mark_not_interested()`.
  - CRM operator marks lead as DNC in UI.
- **Payload Fields**: `{ "phone_e164": str, "tenant_id": str, "reason": str, "action": "ADD_DNC"|"NOT_INTERESTED" }`.
- **CRM Mapping**: Update `leads.status = "NOT_INTERESTED"`.
- **Voice Platform Mapping**: Insert into `dnc_numbers` table (`dncService.ts:15-35`).
- **Idempotency Key**: `dnc_{tenant_id}_{phone_e164}`.
- **Risk (High)**: Regulatory violation if DNC fails to sync and outbound agent calls the lead again. Immediate bidirectional webhook sync with dead-letter queue.

### I8: Consent Records & Legal Proof (Both)
- **Trigger**:
  - Website lead form submission with explicit consent checkbox.
  - Inbound/outbound voice call AI disclosure acknowledgement.
- **Payload Fields**: `{ "phone_e164": str, "tenant_id": str, "channel": "VOICE"|"WHATSAPP", "consent_text": str, "ip_address": str, "timestamp": iso8601 }`.
- **Handling**: Voice platform `consent_logs` table is the immutable legal system of record. Replicated to CRM for audit export.
- **Idempotency Key**: `consent_{tenant_id}_{phone}_{timestamp}`.

### I9: WhatsApp Message Sent & Delivery Status (Both)
- **Trigger**: Post-call follow-up trigger in CRM or Meta webhook status callback (`follow_up.py:144`).
- **Payload Fields**: `{ "message_id": str, "lead_id": str, "status": "SENT"|"DELIVERED"|"READ"|"FAILED", "provider_message_id": str }`.
- **CRM Mapping**: `follow_up_messages` table.
- **Idempotency Key**: `wa_{message_id}_{status}`.

### I10: User & Role Mapping Between Systems (CRM → Voice)
- **Specification**: CRM owns user login, password hashing, and roles (`User`, `AdminUser`). The Voice Platform API acts as an internal microservice protected by `x-internal-token`. Portal users do not log directly into the Voice Platform API.

### I11: Tenant Mapping (1 CRM Org = 1 Voice Tenant) (CRM → Voice)
- **Specification**: Strict 1:1 mapping between `organizations.id` in CRM and `tenants.id` in Voice Platform. When a master client is created via Super Admin (`company.py:296`), a webhook calls Voice Platform `POST /internal/tenants` with `{ "id": org.id, "name": org.name, "concurrency_limit": org.concurrency_limit }`.

### I12: Re-Sync & Conflict Handling After an Outage (Both)
- **Specification**: Both systems record `updated_at` timestamps on all entities. In the event of network partition or API downtime:
  - Both systems expose a cursor-based reconciliation endpoint: `GET /reconcile?since={timestamp}`.
  - A scheduled reconciliation cron runs hourly, comparing entity checksums and replaying missed events through idempotent consumers.
