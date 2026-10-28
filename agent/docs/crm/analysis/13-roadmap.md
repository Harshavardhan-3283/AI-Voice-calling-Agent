# 13 - Phased Integration Roadmap & Prompt Strategy

This document outlines a phased 6-week engineering roadmap to integrate the CRM (`agent-repo`) with the Telugu Voice AI Platform (`/api`, `/agent`) and defines the strategy for planned prompts (Prompts 14 to 18).

---

## 1. Planned Voice Platform Prompts: Keep, Change, or Drop (R14)

| Prompt ID & Title | Decision | Architectural Rationale |
| :--- | :---: | :--- |
| **Prompt 14: Lead Profile Capture & Score** | **KEEP** | **Reason**: Prompt 14 implements deterministic lead qualification scoring (HOT, WARM, COLD) and extracts structured BHK, budget, and timeline facts with verified caller word evidence. The CRM currently only stores unstructured text summaries. Keep Prompt 14 in the Voice Platform to compute scores, and sync the resulting structured profile to `leads.profile` in the CRM. |
| **Prompt 15: WhatsApp Follow-Up Engine** | **CHANGE** | **Reason**: The CRM already has a production-grade Meta WhatsApp Cloud API client (`whatsapp_service.py`), message history logs (`follow_up_messages`), and template configuration screens (`follow_up_settings`). Instead of building a redundant WhatsApp dispatcher in the Voice Platform from scratch, change Prompt 15 to focus on the boundary bridge: have the Voice Platform emit a `call.completed` event containing qualification data, triggering the CRM's existing WhatsApp engine. |
| **Prompt 16: Callbacks That Call Back** | **KEEP** | **Reason**: Prompt 16 was just completed and verified (187 passing tests). It enforces the 09:00–21:00 IST calling hours window, BullMQ delayed job persistence, 2-hour retry on no-answer, and DNC cancellation. The CRM has zero delayed callback scheduler logic. Keep Prompt 16 as the authoritative callback engine and sync callback status to the CRM dashboard. |
| **Prompt 17: Voice Platform Dashboard** | **DROP** | **Reason**: The planned minimal Vite dashboard in `/dashboard` is rendered obsolete by the CRM's React 19 / Tailwind portal in `agent-repo/frontend`. The CRM already includes multi-tenant company admin onboarding, real-estate call tables, interactive waveform seeking, Telugu transcript drawers, and SheetJS Excel bulk uploading. Dropping Prompt 17 avoids hundreds of hours of duplicate UI engineering. |
| **Prompt 18: System Hardening & Security** | **CHANGE** | **Reason**: Originally intended only for the Voice Platform API. Change Prompt 18's scope to prioritize fixing the critical vulnerabilities discovered in `agent-repo`: patch cross-tenant IDOR bugs (`leads.py:105`, `appointments.py:135`), eliminate hardcoded fallback secrets, add PII masking to logs, and migrate CRM SQLite to PostgreSQL. |

---

## 2. Phased Integration Roadmap (R14)

### Phase 1: End-to-End Vertical Slice (Weeks 1–2)
- **Primary Goal**: Deliver a single working flow: a lead created in the CRM initiates a real Exotel call via the Voice Platform, and the completed call outcome and audio link appear in the CRM lead drawer.
- **Tasks**:
  1. Fix critical IDOR vulnerabilities in CRM `leads.py:105` and `appointments.py:135` (Effort: **S** - 6h).
  2. Implement `POST /internal/dial` endpoint in Voice Platform API accepting `crm_lead_id` (Effort: **S** - 6h).
  3. Update CRM `call_queue_service.py` to dispatch real dial requests to Voice Platform instead of the simulated orchestrator (Effort: **M** - 12h).
  4. Implement `POST /api/v1/webhooks/voice-telemetry` in CRM to ingest call duration, status, and recording URL (Effort: **M** - 12h).
  5. Mount Voice Platform Exotel audio recording stream into CRM `CallDetailDrawer.tsx` (Effort: **S** - 8h).
- **Dependencies**: Exotel SIP credentials, LiveKit agent running locally or in staging.
- **Risks**: Network latency between CRM backend and Voice Platform API.
- **Measurable Exit Test**:
  ```bash
  # Execute end-to-end integration test script:
  # 1. Creates lead via POST /api/v1/leads
  # 2. Clicks instant-dial
  # 3. Simulates answered Exotel call
  # 4. Asserts that GET /api/v1/calls returns status='COMPLETED' and duration > 0
  npm run test:integration:slice
  ```

---

### Phase 2: Transcripts, Intelligence & Site Visit Booking (Weeks 3–4)
- **Primary Goal**: Automatically populate the CRM's Telugu transcript drawer and site visit calendar from live voice agent calls.
- **Tasks**:
  1. Connect Voice Platform LiveKit Python agent turn-completion events to CRM `conversation_messages` batch insert (Effort: **M** - 16h).
  2. Wire Prompt 14 Lead Profile & Score (HOT/WARM/COLD) into CRM `call_outcome_intelligence` (Effort: **M** - 12h).
  3. Wire voice agent tool `book_site_visit` to create verified `appointments` in CRM and Firestore (Effort: **S** - 8h).
  4. Wire voice agent tool `request_callback` to Voice Platform Prompt 16 BullMQ callback queue (Effort: **M** - 12h).
- **Dependencies**: Phase 1 completion, active Sarvam AI STT/TTS keys.
- **Risks**: High concurrency when writing multi-turn transcripts to SQLite (mitigated by Phase 3 Postgres migration).
- **Measurable Exit Test**:
  ```bash
  # Verify appointment created and transcript turns populated:
  curl -s -H "Authorization: Bearer $CLIENT_TOKEN" http://localhost:8000/api/v1/appointments | jq '.[0].title'
  # Expected output: "Site Visit - Booked by Telugu Voice Agent"
  ```

---

### Phase 3: Compliance & Database Hardening (Weeks 5–6)
- **Primary Goal**: Migrate CRM to PostgreSQL, enforce DNC and calling hours, and eliminate security findings.
- **Tasks**:
  1. Migrate CRM backend from SQLite to PostgreSQL; configure connection pooling and indexes (Effort: **M** - 18h).
  2. Synchronize DNC additions bidirectionally: ensure any number marked DNC in Voice Platform or CRM immediately blocks dials (Effort: **M** - 12h).
  3. Implement phone number and email masking in all backend log statements (Effort: **S** - 6h).
  4. Connect Voice Platform `consent_logs` table to CRM legal export drawer (Effort: **S** - 8h).
  5. Trigger CRM's existing WhatsApp follow-up engine upon call completion with verified consent (Effort: **M** - 14h).
- **Dependencies**: PostgreSQL instance provisioned, Meta WhatsApp Cloud API credentials.
- **Risks**: TRAI DLT template registration delays for Indian SMS.
- **Measurable Exit Test**:
  ```bash
  # Attempt dial on DNC number; verify rejection:
  curl -X POST http://localhost:3000/internal/dial -d '{"phone_e164": "+919999999999"}'
  # Expected HTTP 403: {"error": "DNC_REJECTED"}
  ```
