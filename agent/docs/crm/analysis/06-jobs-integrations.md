# 06 - Background Jobs, Queues & Integrations Architecture

This document catalogs every background job, polling worker, and event bus mechanism in `agent-repo`, followed by an audit of all third-party integrations.

---

## 1. Background Queues, Workers & Event Buses (R7)

### 1.1 Outbound Call Queue Worker (`backend/app/services/call_queue_service.py`)
- **Queue Mechanism**: Persistent database table `call_jobs` (`models.py:434-461`).
- **Worker Execution**: An `asyncio.Task` (`_worker_loop`) spawned during FastAPI lifespan startup (`backend/app/main.py:46`).
- **Schedule / Polling**: Polls every **2.0 seconds** (`POLL_INTERVAL_SECONDS = 2.0`) (`call_queue_service.py:32`).
- **Claim Batch Size**: Claims up to 20 eligible jobs per tick (`limit = 20`) from top 200 candidates (`call_queue_service.py:128-136`).
- **Concurrency Control**: Enforces tenant concurrency limit dynamically: `org.concurrency_limit` (default 5). Calculates active running jobs per organization (`_org_in_flight`) and skips claims if tenant concurrency is exhausted (`call_queue_service.py:150-154`).
- **Idempotency**: Strict unique key enforcement via `idempotency_key` column (`call_jobs.idempotency_key`). Enqueueing an existing key returns the existing job immediately without creating duplicate tasks (`call_queue_service.py:53-63`).
- **Retry Rule & Backoff**: Bounded retries up to `max_attempts` (default 3) (`call_queue_service.py:33`). On failure, applies exponential backoff: `delay = 30 * (2 ** attempts)` seconds (`call_queue_service.py:220-225`).
- **Crash Recovery**: Stale job recovery function (`recover_stale_jobs`) resets jobs stuck in `RUNNING` for over **15 minutes** (`STALE_RUNNING_SECONDS = 15 * 60`) back to `QUEUED` (`call_queue_service.py:100-117`).
- **Failure Handling**: When `attempts >= max_attempts`, status transitions to `FAILED`, with `last_error` populated.

### 1.2 In-App WebSocket Event Bus (`backend/app/api/websocket.py`)
- **Event Bus Mechanism**: In-memory connection manager (`ConnectionManager`) with optional Redis pub/sub bridge.
- **Trigger**: System events emitted by `lead_orchestrator.py:348` and `applications.py:360`.
- **Event Types**: `call_started`, `call_updated`, `call_completed`, `transfer_initiated`.
- **Scalability Limitation**: If multiple Uvicorn worker processes run, in-memory sets will not broadcast across workers unless `REDIS_URL` is active.

### 1.3 Scheduled Crons / Periodic Reminders
- **Status**: **NOT PRESENT.**
- **Finding**: There is no Celery, APScheduler, or Cron service. Delayed reminders (such as follow-up 24 hours later) cannot run.

---

## 2. Third-Party Integration Audit (Complete, Partial, Stubs) (R7)

| Service / Provider | Purpose | Completeness Status | Code Location | Evidence & Gap Details |
| :--- | :--- | :---: | :--- | :--- |
| **Plivo Telephony** | Outbound Carrier PSTN Calling | **PARTIAL** | `backend/app/services/plivo_service.py:19-65` | Real HTTP call to Plivo API exists (`plivo_service.py:57`), but defaults to a local simulator returning `mode: simulated` and mock call UUIDs when credentials are empty (`plivo_service.py:34-44`). Inbound XML webhook (`webhooks.py:67`) returns basic Speak/Dial XML. |
| **Sarvam AI** | Telugu TTS & STT Models | **PARTIAL** | `backend/app/services/sarvam_service.py:21-120` | REST endpoints for `/text-to-speech` and `/speech-to-text` are implemented via `httpx`. However, the core conversation flow uses a **hardcoded 7-turn Telugu script generator** (`sarvam_service.py:134-197`) rather than live bidirectional streaming. |
| **LiveKit WebRTC** | Media Server / Audio Streams | **STUB** | `backend/app/services/livekit_service.py:1-52` | **100% Simulated Stub**. No LiveKit Python SDK (`livekit-server-sdk` or `livekit-agents`) is imported. It returns fake random tokens (`lk_token_...`), a hardcoded 18ms latency, and `"sip_trunk_bridged": True` (`livekit_service.py:28-49`). |
| **Google Cloud Firestore** | Realtime Database & Multi-Tenant Sync | **COMPLETE** | `backend/app/core/firebase.py:30-83`, `backend/app/services/firestore_service.py:16-160` | Full `firebase-admin` initialization and bidirectional schema replication across 7 collections. |
| **Meta WhatsApp Cloud API** | Post-Call Brochure & Location Dispatch | **COMPLETE** | `backend/app/services/whatsapp_service.py:99-190` | Production-grade implementation using Meta Graph API v19.0. Sends text, media documents, and interactive templates with consent checks. |
| **MSG91 SMS Gateway** | Indian DLT TRAI Approved SMS | **COMPLETE** | `backend/app/services/sms_service.py:87-140` | Dispatches flow payloads to `control.msg91.com/api/v5/flow/` with DLT template ID and header support. |
| **Twilio SMS** | International SMS Gateway | **COMPLETE** | `backend/app/services/sms_service.py:142-185` | Calls Twilio Messages REST API with Basic Auth and status callback URLs. |
| **Resend** | Transactional Client Onboarding Emails | **COMPLETE** | `backend/app/services/email_service.py:96-145` | Real HTTP POST to `api.resend.com/emails` with HTML branding templates. |
| **SMTP (Gmail / Custom)**| Fallback Transactional Email | **COMPLETE** | `backend/app/services/email_service.py:147-185` | Standard Python `smtplib` connection over TLS port 587. |
| **Client CRM Webhook** | Pushing Qualified Leads to External CRM | **COMPLETE** | `backend/app/services/crm_sync_service.py:20-80` | Dispatches `voice_lead.converted` JSON payload containing lead, transcript, and intelligence summary to builder webhooks. |
