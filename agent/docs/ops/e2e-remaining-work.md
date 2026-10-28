# Remaining End-to-End Work to Pilot with a Paying Builder

Updated 2026-10-24 after **Prompt 28** (Website Lead Intake, API Keys, Automatic Outreach, Results Webhook, R1 Security Hardening).  
Sources: Codebase audit, `docs/crm/analysis/12-target-architecture.md`, `scripts/live_readiness.py`, `scripts/e2e_website_lead.py`.  
Effort Scale: **S** ≤ 8 h, **M** 8–24 h, **L** 24–80 h, **XL** > 80 h.  
Priority: **P0** (Must-have before first live call with paying builder), **P1** (Should-have before onboarding builder #2), **P2** (Operational maturity).  
Owner: **Code** (engineer/agent), **Owner** (founder/business operations), **External** (telephony carriers, client builder, Meta).

---

## 1. Definition of "Pilot-Ready for First Paying Builder"

The platform is officially ready for a live pilot with a paying builder when all of the following hold on production infrastructure:

1. **Website Lead Outreach**: A visitor submits a lead on the builder's website; within 60 seconds (or configured delay), an outbound call reaches the customer in natural Telugu (`POST /api/v1/public/leads` -> `POST /service/leads` -> telephony provider).
2. **Results Delivered to CRM**: Call outcome, recording URL, audio waveform, structured intelligence (budget, timeline, intent), Telugu transcript, and site visit booking appear on the lead record in the CRM within 2 minutes of call completion without user refresh.
3. **Approved Builder Knowledge**: The AI agent speaks strictly from the builder's approved, published Telugu knowledge pack (e.g. Vennela Heights) and never quotes another builder's inventory, pricing, or discounts.
4. **TRAI & Regulatory Compliance**: Calls occur strictly within 09:00–21:00 IST. The greeting discloses AI identity in sentence 1. Cryptographic proof of consent is stored per lead. Opted-out numbers immediately sync to DNC.
5. **Telephony & Network Anchoring**: Runs on a low-latency server in India (AWS ap-south-1 Mumbai or GCP asia-south1) connected to production SIP/telephony (Vobiz or Exotel) with round-trip latency p95 < 1200 ms.
6. **Cost Recording & Unit Economics**: Every call records itemized costs (telephony, Sarvam STT, Gemini LLM, Sarvam TTS). A low balance triggers automated alerts and pauses dialing before negative balance.

---

## 2. Completed Capabilities (Prompts 21 through 28)

| ID | Prompt | Capability | Key Evidence / Verification |
|---|---|---|---|
| **D-18** | P22 | Live readiness validator & latency benchmarker | `scripts/live_readiness.py` (checks DNS, credentials, balance, ports, TTS latency) |
| **D-19** | P23 | Twilio Media Stream telephony provider | `api/src/telephony/twilioStream.ts`, `agent/tests/test_twilio_stream.py` |
| **D-20** | P24 | CRM Direct Call dialing & WebSocket audio bridge | `POST /api/v1/calls/direct`, `DirectCallPage.tsx` |
| **D-21** | P25 | Vobiz audio stream telephony integration | `api/src/telephony/vobizStream.ts`, `agent/vobiz_stream/session.py`, `scripts/vobiz_sim.py` |
| **D-22** | P26 | CRM Voice Service API & Cross-repo linkage | `POST /service/calls`, `crm_links` table, audio waveform player, call details drawer |
| **D-23** | P27 | Per-organization business profile & knowledge pack | `BusinessProfile` model, Telugu draft generator, publishing studio, version rollback, context snapshots |
| **D-24** | P28 | R1 Security hardening & tenant isolation | Table-driven cross-tenant test (`test_security_r1.py`), masked phone logging, startup refusal on missing/default secrets |
| **D-25** | P28 | API key architecture (`plk_pub_`, `plk_live_`) | HMAC-SHA256 storage, constant-time verification, 24h rotation grace period, origin validation (`ApiKeyPage.tsx`) |
| **D-26** | P28 | Public lead intake with cryptographic consent proof | `POST /api/v1/public/leads`, honeypot spam protection, 24h deduplication, SHA-256 consent hash |
| **D-27** | P28 | Automatic call dispatch & outbox webhook delivery | Postgres `crm_events_outbox`, HMAC-SHA256 signed `POST /api/v1/voice/events`, auto-appointment creation |
| **D-28** | P28 | Embeddable lead capture form script & HTML demo | `/embed/lead-form.js` (< 3KB gzipped), `docs/crm/examples/website-form.html`, full negative matrix in `scripts/e2e_website_lead.py` (12/12 PASS) |

---

## 3. Remaining Work List to Pilot

### Group 1: Must-Have Before First Customer Call (P0)

| ID | Area | Item | Deliverable | Acceptance Test | Owner | Effort |
|---|---|---|---|---|---|---|
| **P0-1** | Telephony | Production Telephony Account & KYC | Approved Vobiz or Exotel account with Indian DID/CLI, commercial rate per minute confirmed, funded balance | Outbound call placed to owner phone rings and establishes 2-way media stream | Owner, External | S |
| **P0-2** | Cloud Hosting | Mumbai Server Deployment (ap-south-1) | Docker Compose or systemd deployment on Ubuntu EC2 in Mumbai with public domain (`api.voice.domain.com`), valid TLS certificate | `curl https://api.voice.domain.com/healthz` returns 200 with < 30ms latency from Indian broadband | Code, Owner | M |
| **P0-3** | CRM Database | CRM SQLite to PostgreSQL Migration | Configure CRM backend `DATABASE_URL` to PostgreSQL instance, verify all models & indexes | `pytest agent-repo/backend/` passes against PostgreSQL; 20 concurrent lead writes succeed | Code | M |
| **P0-4** | Environment | Production Secret Provisioning | Populate production `.env` with strong random `SECRET_KEY`, `VOICE_SERVICE_KEY`, `ADMIN_BOOTSTRAP_PASSWORD`; disable dev OTP | App starts cleanly in `APP_ENV=production`; rejects default or empty secrets | Owner | S |
| **P0-5** | Agent Quality | Native Telugu Audio Tuning | Listen to 5 end-to-end calls over PSTN (8 kHz mu-law); calibrate pause thresholds and voice speed | Builder stakeholder signs off on audio clarity and respectful Telugu honorifics | Owner, External | S |
| **P0-6** | Commercial | Pilot Agreement & Pricing Sheet | Signed 1-page pilot trial agreement with builder covering call minutes, data consent, and lead privacy | Signed pilot agreement in repository / legal archive | Owner | S |

### Group 2: Should-Have Before Onboarding Second Customer (P1)

| ID | Area | Item | Deliverable | Acceptance Test | Owner | Effort |
|---|---|---|---|---|---|---|
| **P1-1** | WhatsApp | WhatsApp Site-Visit Confirmation | Meta Cloud API integration sending approved Telugu template message upon appointment booking | Booking site visit sends WhatsApp template to lead; Meta API returns `messages.status = delivered` | Code, Owner | M |
| **P1-2** | Storage | Recording S3 Storage & Retention Job | Automatic upload of completed call audio to private S3 bucket with 90-day lifecycle expiration rule | Recording plays back from S3 pre-signed URL; daily job purges files older than retention policy | Code | M |
| **P1-3** | Alerts | Telephony Balance & Service Alerting | Cron job checking Vobiz/Exotel and Sarvam balance hourly; sends Telegram/Slack alert if balance < ₹1,000 | Triggering simulated low balance alerts owner within 5 minutes | Code | S |
| **P1-4** | Multi-Project | Multi-Project Selection in Web Form | Support builders with 2+ active projects; dropdown in form dynamically maps lead to project knowledge pack | Submitting form with Project B causes agent to speak Project B facts | Code | M |
| **P1-5** | Telephony | Redial Policy for Unanswered Calls | Configurable retry policy (e.g. 3 attempts separated by 3 hours) for unanswered or busy calls | Lead with status `no_answer` gets scheduled for retry inside 09:00–21:00 window | Code | S |

### Group 3: Operational Maturity & Scale (P2)

| ID | Area | Item | Deliverable | Acceptance Test | Owner | Effort |
|---|---|---|---|---|---|---|
| **P2-1** | Telephony | Inbound DID Routing per Builder | Dedicated incoming virtual number per builder routing directly to builder's knowledge pack | Inbound caller hears greeting customized to builder DID | Code, Owner | M |
| **P2-2** | Agent Quality | LLM Fallback Provider | Automatic fallback from Gemini 2.5 Flash to Claude 3.5 Haiku or OpenAI GPT-4o-mini on provider timeout | Simulated 500 error on primary LLM switches to fallback within 1.5 seconds | Code | M |
| **P2-3** | Analytics | Cost & ROI Dashboard | Aggregate monthly spend per builder breakdown: telephony minutes + AI tokens vs appointments booked | Builder invoice export matches provider charges + platform margin | Code | S |
| **P2-4** | Operations | Multi-Agent Supervisor / Teamwork | Agent performance evaluations across 50 simulated calls with automated score benchmarking | Automated eval report generated weekly showing hallucination rate < 0.5% | Code | L |
