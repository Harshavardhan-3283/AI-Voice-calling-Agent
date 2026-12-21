# Project Status: Telugu-English Voice Agent

Audit date: 2026-12-18
Branch: `phase-1` at `64469a0`
Scope: repository code and docs. No live Vobiz, Sarvam, or Cartesia call was made.

## 1. Executive Summary

### What the project currently does

This repository contains a CRM and a voice-calling platform for real-estate lead qualification. The code includes a Vobiz call API and webhook path, a bidirectional WebSocket media server, Sarvam streaming speech recognition and LLM integrations, Cartesia streaming speech synthesis, per-project training context and response-grounding checks, call actions such as booking/callback/DNC/transfer, call/transcript/recording persistence, a CRM API, and React admin/client portals.

The voice path is implemented in code, but a live end-to-end call has not been verified in this audit. The example configuration selects the mock telephony provider; a real deployment must configure the Vobiz provider and public webhook/stream URLs. The frontend typecheck currently fails, and the API integration suite could not reach its required local database.

### Estimated completion

**About 70%.** Most major product components and the principal call pipeline are present, including grounding, project context, action tools, call state, transcript/recording handling, and CRM views. The estimate remains below production-ready because there is no verified live phone acceptance, mixed Telugu-English audio quality is unverified, the frontend has TypeScript errors, latency is constrained by full-turn grounding, and provider-specific cost/persistence/deployment readiness has gaps.

### Can it currently make or receive a real phone call?

**Not verified.** The repository contains outbound Vobiz call creation and answer/stream handlers, plus inbound-answer handling for recognized numbers. The configured example defaults to mock telephony, required production settings were not verified in this audit, and no real call was placed or received.

## 2. Architecture and Call Flow

### System architecture

- **CRM UI:** React/Vite admin and client portals. Training Room captures business/project facts, persona, language, guardrails, and conversation actions.
- **CRM backend:** FastAPI stores organizations, projects, leads, training configuration, calls, users, and CRM data. Current code/config uses PostgreSQL; this conflicts with the older SQLite statement in root `AGENTS.md`.
- **Voice API:** Express/TypeScript with PostgreSQL and Redis/BullMQ. It accepts CRM/service requests, applies dial gates, creates calls, calls Vobiz, receives callbacks, serves agent context/actions, and syncs call events back to CRM.
- **Voice worker:** Python LiveKit Agents components are used inside a custom aiohttp Vobiz stream server. The Vobiz call-stream path is the principal phone path; a separate LiveKit room/SIP/browser entrypoint also exists.
- **Providers:** Vobiz telephony, Sarvam STT and LLM, Cartesia TTS by default. These are external integrations; live credentials/service behavior were not tested.

### End-to-end call flow

```text
CRM lead / manual call
  -> FastAPI resolves organization + project Training Room snapshot
  -> Voice API (/service or /crm/v1)
  -> dial gate -> BullMQ worker (queued path) or instant-call dispatcher
  -> Vobiz outbound call
  -> Vobiz answer callback returns bidirectional <Stream> XML
  -> WSS /vobiz/stream -> CallStreamServer -> CallStreamSession
  -> 8 kHz G.711 mu-law decode -> PCM audio frames -> VAD / Sarvam streaming STT
  -> language controller + conversation memory/stage/state + project vocabulary/context
  -> Sarvam LLM + action tools
  -> full-turn project claim validation -> speech normalizer
  -> Cartesia streaming TTS -> audio framing/encoding -> Vobiz playAudio -> caller
  -> caller audio / barge-in can trigger Vobiz clearAudio and invalidate the active turn
  -> callbacks, outcomes, transcript, metrics, and optional recording -> Voice Postgres
  -> CRM event outbox / signed webhook -> FastAPI CRM records and dashboards
```

Relevant code: `agent/api/src/routes/vobiz.ts`, `agent/api/src/dialer/worker.ts`, `agent/api/src/telephony/vobiz_stream.provider.ts`, `agent/agent/call_stream/server.py`, `session.py`, `protocols.py`, `audio_io.py`, `agent/agent/main.py`, `providers/sarvam.py`, `providers/cartesia.py`, and `training_grounding.py`.

## 3. Feature Status Table

| Feature | Status | Evidence |
|---|---|---|
| Telephony | Partially implemented; live behavior not verified | Vobiz outbound call API, answer/status/transfer routes and inbound answer handler in `agent/api/src/telephony/vobiz_stream.provider.ts` and `agent/api/src/routes/vobiz.ts`; WebSocket server in `agent/agent/call_stream/server.py`. Example `TELEPHONY_PROVIDER` is `mock`. |
| STT | Implemented in code; real audio accuracy not verified | `SarvamSTTProvider` in `agent/agent/providers/sarvam.py` uses streaming `saaras:v4`; `CallStreamSession` creates it at 8 kHz for telephony. |
| LLM | Implemented in code; live model response quality not verified | `SarvamLLMProvider`, `main.py::build_voice_agent`, and `format_system_prompt`; optional fallback model and timeout adapter. |
| TTS | Implemented in code; pronunciation/prosody not verified | `CartesiaTTSProvider` streams Cartesia Sonic audio by default; optional Sarvam TTS fallback is gated off by default in `agent/agent/providers/cartesia.py`. |
| Barge-in | Implemented in code; carrier handset timing not verified | `StreamAudioOutput.clear_buffer()` sends clear audio and invalidates the active turn; interruption handling is wired in `session.py` and `main.py`. |
| Recording | Partially implemented | `CallRecorder` writes stereo audio locally; `session.py` saves only after the recording notice is confirmed and otherwise discards it. Voice API stores files under `RECORDINGS_DIR` and has retention logic in `callRecordService.ts`; durable cloud storage/backup was not verified. Recording is enabled by code default unless explicitly disabled. |
| Transcripts | Implemented with loss risks | `TranscriptWriter` batches async writes, has a bounded queue, drops the oldest turn on overflow, and does not retry a failed batch. API persistence and CRM views exist. |
| Database | Implemented | Voice API uses PostgreSQL migrations and Redis/BullMQ; CRM config/schema uses PostgreSQL. Root `AGENTS.md` still says SQLite by default, so that document is stale. |
| Dashboard | Implemented, build/typecheck currently blocked | React/Vite admin/client UI includes leads, calls, analytics, training, and call details in `frontend/src/`. Frontend TypeScript has three current diagnostics listed in Section 7. |
| Authentication | Implemented with deployment configuration required | CRM JWT/role checks and production startup validation; voice API internal/service/webhook authentication in `agent/api/src/middleware/auth.ts` and related routes; service-to-service secrets must be configured. |
| Analytics | Partially implemented | Turn timing, token/audio character counters, event history, call outcomes, and dashboard APIs exist. TTS cost is calculated using the Sarvam TTS rate even though Cartesia is the default provider, so current TTS cost estimates are not provider-accurate. |
| Deployment | Partially implemented (local/dev) | Docker Compose for PostgreSQL/Redis and local start/tunnel scripts exist. Production IaC, HA/failover, autoscaling, centralized monitoring/alerting, and live-call acceptance evidence were not found. |

## 4. Actual Voice Configuration

### Vobiz

- `agent/api/src/telephony/vobiz_stream.provider.ts` creates outbound calls using the Vobiz Call API. `agent/api/src/routes/vobiz.ts` returns stream XML on answer and handles status and transfer callbacks.
- Audio path is bidirectional WebSocket at `/vobiz/stream`; the stream worker decodes/encodes 8 kHz G.711 mu-law and exchanges PCM frames. The status callback has per-call token checks and optional Vobiz signature enforcement.
- `TELEPHONY_PROVIDER` defaults to `mock` in the example; real calls require setting the Vobiz provider, Vobiz credentials, public API URL, and public WSS stream URL. `VOBIZ_REQUIRE_SIGNATURE` is configurable; public deployment must explicitly validate the desired signature policy.
- Inbound answer code exists, but inbound number provisioning/routing and real inbound calls were not verified.

### Sarvam STT

- Provider: Sarvam streaming STT via the LiveKit Sarvam plugin.
- Model: `saaras:v4` by default (`STT_ENGINE=v4`); a realtime v3 path remains selectable.
- Telephony sample rate: 8 kHz. The provider also accepts 16 kHz.
- Language: call/Training Room language by default, normally `te-IN`; `STT_LANGUAGE` can override. `STT_AUTO_DETECT` defaults off. Explicit language switches update STT and reconnect the stream.
- Locked-language turns use `transcribe`; auto/unknown language uses `codemix`. V4 config enables high VAD sensitivity and flush signaling. Project vocabulary is applied after STT because the code comments note V4 does not accept prompt hints.
- API key variable name: `SARVAM_API_KEY`.

### LLM

- Provider/model: Sarvam OpenAI-compatible chat API; default model `sarvam-105b-conversations` through `LLM_MODEL`.
- Base URL can be set with `SARVAM_LLM_BASE_URL`. The configured timeout defaults to 4000 ms; completion length is controlled by `LLM_MAX_COMPLETION_TOKENS`. `LLM_FALLBACK_MODEL` is optional.
- No explicit LLM temperature is passed by `SarvamLLMProvider`; **temperature is not configured in this code path**. The `TTS_TEMPERATURE` setting is for Sarvam TTS, not LLM generation.
- Prompt content is formed from the call-context `system_prompt` in `agent/agent/main.py::format_system_prompt`; Training Room data is compiled by `backend/app/services/training_context.py` and voice API prompt construction in `agent/api/src/prompts/dynamic_business_prompt.ts`.
- Action tools in `agent/agent/tools.py` include appointment/site-visit booking, callback, transfer, not-interested, DNC, and end-call flows. Exact tool availability depends on the call context and enabled actions.

### Cartesia TTS

- Default provider: Cartesia (`TTS_PROVIDER` defaults to `cartesia` in `agent/agent/providers/__init__.py`). Sarvam Bulbul is selectable with `TTS_PROVIDER=sarvam`.
- Default Cartesia model: `sonic-3.6` (`CARTESIA_MODEL`). Language defaults to Telugu (`te`); language-specific voice IDs can be configured using `CARTESIA_VOICE_TE`, `CARTESIA_VOICE_EN`, and `CARTESIA_VOICE_HI`, with language defaults in `cartesia.py`.
- Telephony sample-rate default is 8 kHz (`TTS_SAMPLE_RATE`). Speed uses `CARTESIA_SPEED` when set, otherwise the session pace (default 0.92 on the Vobiz stream path). Sonic speed is clamped by code.
- `CARTESIA_PRONUNCIATION_DICT_ID` is optional and has no configured default in the template. Live pronunciation results were not tested.
- Cartesia credentials are read by its SDK from `CARTESIA_API_KEY`.

### Telugu-English, Telugu script, pronunciation

- `LanguageController` in `agent/agent/language_controller.py` distinguishes natural Telugu-English code-switching from explicit requests to change language. Telugu is the normal primary language; explicit switching persists for the rest of the call. Supported explicit language codes include Telugu, English, Hindi, Tamil, Kannada, Malayalam, and Marathi.
- `speech_normalizer.py` and `normalizer.py` normalize Indian currency, amounts, numbers, dates, times, phone-like sequences, punctuation, and selected technical terms; project/company names can be transliterated and passed to TTS.
- This is partial language support, not proof of robust Tenglish recognition. Automatic STT detection is off by default; V4 uses language-locked `transcribe` unless configured otherwise. Acoustic accuracy for local names, Telugu-English mixing, accents, numbers, and neighborhoods was not verified.

### Latency and cost optimizations

- Streaming STT and TTS, 20 ms input frames, clause/sentence chunking, short micro-acknowledgements while an answer is pending, name prewarming, context prewarming, turn fencing, and audio clear on interruption are implemented.
- `agent/agent/main.py::tts_node()` calls `stream_grounded_text(..., atomic_turn=True)`. The full LLM response is buffered and checked before substantive speech is released. This protects prices/project claims but adds full-generation latency. A micro-ack helps perceived silence; it does not reduce answer-generation time.
- `PREEMPTIVE_GENERATION` is off by default. Enabling low-latency streaming must preserve the offering/price grounding protections.
- Metrics count STT seconds, LLM tokens, and TTS characters, but `metrics_tracker.py` prices TTS using `SARVAM_TTS_RATE_PER_10K_CHARS` regardless of the selected provider. Cost per minute is therefore not reliable for Cartesia calls. No verified cost-per-minute benchmark was found.

## 5. Important Files

| File/folder | What it does / entry point |
|---|---|
| `agent/api/src/index.ts` | Starts the Express voice API and registers routes. |
| `agent/api/src/routes/vobiz.ts` | Vobiz answer, status, inbound, and transfer webhook handlers. |
| `agent/api/src/telephony/vobiz_stream.provider.ts` | Outbound Vobiz call, call status, transfer, and hangup API client. |
| `agent/api/src/dialer/worker.ts` | BullMQ outbound/callback worker and call dispatch path. |
| `agent/api/src/dialer/gate.ts` | Call eligibility/compliance gates. |
| `agent/api/src/services/callService.ts` | Voice API call context, action, and outcome persistence. |
| `agent/api/src/services/crmOutboxService.ts` | Asynchronous signed CRM event delivery. |
| `agent/agent/call_stream/server.py` | aiohttp health and Vobiz WebSocket server; port configured by stream settings, documented default 8765. |
| `agent/agent/call_stream/session.py` | Per-call context, audio, provider/session setup, greeting, actions, transcript, recording, and finalization. |
| `agent/agent/call_stream/protocols.py` | Vobiz stream message parsing, auth token checks, and audio framing helpers. |
| `agent/agent/call_stream/audio_io.py` | PCM frame input/output, playback marks, interruption clearing, and stream timing. |
| `agent/agent/main.py` | `TeluguVoiceAgent`, prompts, language/state handling, STT/LLM/TTS nodes, and LiveKit entrypoint. |
| `agent/agent/providers/sarvam.py` | Sarvam STT, LLM, and optional TTS provider implementations. |
| `agent/agent/providers/cartesia.py` | Cartesia Sonic streaming TTS and optional fallback wrapper. |
| `agent/agent/training_spec.py`, `training_grounding.py` | Project-scoped structured facts, response claim validation, and grounded streaming. |
| `agent/agent/language_controller.py`, `speech_normalizer.py`, `normalizer.py` | Language switching and spoken-text normalization. |
| `backend/app/api/v1/agent.py`, `backend/app/services/training_context.py` | CRM Training Room endpoints and per-project call context construction. |
| `backend/app/services/voice_platform_service.py`, `lead_orchestrator.py` | CRM integration and lead-to-call orchestration. |
| `frontend/src/pages/TrainingRoomPage.tsx` | Admin Training Room authoring UI. |
| `frontend/src/main.tsx`, `App.tsx`, `CompanyAdminApp.tsx` | Frontend entrypoint and admin/client routing. |
| `agent/api/migrations/`, `database/` | Voice/CRM schema assets and DB scripts. |
| `agent/scripts/start-all.sh`, `start-all.ps1`, `live_readiness.py` | Local stack/tunnel operations and voice readiness checks. |
| `architecture-review/` | Mermaid pipeline/data-flow diagrams and a code review report. Some exact values in these docs are stale; runtime code is the source of truth. |

## 6. Environment Variables and Integrations

Only variable names are listed here; no values are reproduced.

### Required for the configured live voice path

- Voice API/runtime: `DATABASE_URL`, `REDIS_URL`, `API_BASE_URL`, `INTERNAL_API_TOKEN`, `API_KEY_FOR_WEBHOOKS`, `TELEPHONY_WEBHOOK_SECRET`, `SARVAM_API_KEY`, `CARTESIA_API_KEY`, `CRM_API_TOKEN`, `VOICE_SERVICE_KEY`, `VOICE_WEBHOOK_SECRET`.
- Vobiz/public routing: `TELEPHONY_PROVIDER`, `VOBIZ_AUTH_ID`, `VOBIZ_AUTH_TOKEN`, `VOBIZ_FROM_NUMBER`, `PUBLIC_API_URL`, `PUBLIC_STREAM_URL`, `DIAL_ALLOWLIST`.
- CRM production: `DATABASE_URL`, `SECRET_KEY`, `TELEPHONY_WEBHOOK_SECRET`; OAuth/email/WhatsApp variables are conditional on those integrations being enabled.
- Frontend Firebase configuration names appear in `frontend/.env.example`: `VITE_FIREBASE_PROJECT_ID`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_STORAGE_BUCKET`, `VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_MESSAGING_SENDER_ID`, `VITE_FIREBASE_APP_ID`. Whether every portal needs Firebase at runtime is **Not verified**.

The voice API's `live_readiness.py` lists the Vobiz and service-auth variables it expects for its full live readiness check. `CARTESIA_API_KEY` is separately required when Cartesia is selected.

### Undocumented or confusing configuration

- Runtime references not found in `agent/.env.example` include `STT_LANGUAGE`, `SARVAM_LLM_BASE_URL`, `GREETING_ALLOW_INTERRUPTIONS`, `PREEMPTIVE_GENERATION`, `SIP_RING_TIMEOUT_SECONDS`, `SITE_VISIT_START_HOUR`, `SITE_VISIT_END_HOUR`, `STREAM_CHUNK_BYTES`, `STREAM_SERVER_PORT`, `VOBIZ_HANGUP_ON_RING_SECONDS`, and `CRM_BACKEND_URL`.
- `STT_PROVIDER` is present in the example file, but the phone-session setup directly constructs `SarvamSTTProvider`; no STT provider switching based on that variable was found.
- `TTS_MODEL` describes a Sarvam/Bulbul model, while the default provider is Cartesia and reads `CARTESIA_MODEL`. This can lead to configuring the wrong model variable.
- Root `AGENTS.md` says CRM SQLite is the default, but current backend config and schema use PostgreSQL. `agent/agent/README.md` also describes Sarvam Bulbul as the main TTS and an old LiveKit pipeline; this conflicts with the current Cartesia/Vobiz stream path.
- External services present in code: Vobiz, Sarvam, Cartesia, PostgreSQL, Redis, the CRM HTTP API, and optional LiveKit. Optional integrations also include Google OAuth, email (Resend/SMTP), WhatsApp, and SMS providers. Firebase settings exist, but backend code labels Firebase as unused for the database.

## 7. How to Run and Test

### Commands found in repository docs

From the repository root:

```bash
docker compose -f agent/infra/docker-compose.yml up -d
agent/scripts/start-all.sh --daemon
```

Windows documentation also points to `agent/scripts/start-all.ps1 -WithTunnels`. Agent/README commands include `docker compose -f infra/docker-compose.yml up -d`, then in `agent/api/` run `npm install`, `npm run migrate`, `npm run seed`, `npm run dev`, and `npm run worker`; in `agent/agent/`, create a Python 3.11 venv and run `python main.py dev`. CRM docs describe `cd backend && pip install -r requirements.txt && python run.py`; frontend package scripts use `npm run dev` for the client (port 3002) and `npm run dev:admin` (port 3001). These setup commands were read from docs/package files, not run as part of this audit.

For live Vobiz, Vobiz must reach public HTTPS callbacks and a public WSS `/vobiz/stream`; the repository's Windows launcher has a tunnel option. Tunnels are development plumbing, not a production deployment plan.

### Checks run and results

| Check | Result |
|---|---|
| Voice worker: `pytest -q -W error::RuntimeWarning -p no:cacheprovider` | **PASS: 461 passed** (85.19 s). Providers are mostly mocked/unit-level; this is not live-call evidence. |
| Voice worker Ruff | **Not run successfully:** Ruff is not installed in the existing worker venv. No packages were installed. |
| Voice API: `vitest run` | **FAIL during test setup:** test DB migration could not run because local Postgres at port 5434 was unavailable. Redis and CRM Postgres ports checked in this environment were also unavailable. |
| Voice API: `tsc --noEmit` | **PASS.** |
| Frontend Oxlint | **PASS.** |
| Frontend TypeScript: `tsc --noEmit -p tsconfig.app.json` | **FAIL: 3 diagnostics.** `CallDetailDrawer.tsx:111` (TS2367), `InstantDialerPage.tsx:471` (TS2367), and `InstantDialerPage.tsx:3287` (TS2322). The first two compare disjoint boolean/status types; the last passes an async options-taking function where a button mouse handler is expected. |
| CRM/backend test suite | **Not run.** Its test configuration creates/uses a SQLite test DB; this audit avoided touching that database. |
| API/frontend production builds | **Not run.** Build scripts write `dist` or build artifacts, and only `PROJECT_STATUS.md` was permitted to be created/updated. |
| Live readiness / real Vobiz, Sarvam, Cartesia call | **Not run.** No live-provider acceptance was attempted. |

## 8. Problems and Risks

1. **Frontend compile blocker:** the three TypeScript errors in Section 7 block a clean frontend typecheck and may block its production build.
2. **Real telephony is unverified and mock is the example default:** provider credentials, Vobiz number/routing, signature enforcement, public callback reachability, stream connection, inbound routing, and transfer bridge audio all need real acceptance tests.
3. **Latency versus grounding:** `atomic_turn=True` buffers the complete LLM answer for project fact checks before TTS. This reduces unsupported project claims but means TTS streaming does not make the first substantive response arrive before the model finishes. Micro-ack is only a perceived-latency aid.
4. **TTS cost reporting mismatch:** `metrics_tracker.py` uses Sarvam TTS rates for cost calculation while Cartesia is the default speech provider. Cost analytics can be materially wrong for Cartesia usage.
5. **Transcript durability:** `TranscriptWriter` drops the oldest turn when its bounded queue fills and logs/abandons failed batches rather than retrying them. A transient API outage or sustained backlog can lose transcript turns.
6. **Recording privacy and storage:** recording is enabled by code default unless disabled; code requires the recording notice to have played before saving, but operators should explicitly configure consent, retention, access, and backups. Files are written to local storage; production object-storage durability was not verified.
7. **Hard-coded WhatsApp verification fallback:** `backend/app/services/whatsapp_service.py` supplies a non-empty default webhook verification token when its environment variable is absent. Require an explicit secret or disable the webhook in production.
8. **Configuration/docs drift:** root `AGENTS.md` describes SQLite for CRM, while current backend code uses PostgreSQL; `agent/agent/README.md` describes older Sarvam TTS/LiveKit paths; several runtime variables are absent from `agent/.env.example`; model and provider variable names can be confused.
9. **No live quality/cost evidence:** real Sarvam recognition on Vijayawada/Hyderabad speech, Cartesia Telugu-English prosody, names/localities, INR/area/BHK pronunciation, Vobiz jitter, first-response latency, real barge-in and transfer bridging are Not verified.
10. **Public deployment readiness:** local Docker services and scripts are present, but production infrastructure, secret management/rotation evidence, durable queue/transcript behavior under failures, alerting, provider fallback drills, load tests, and backup/restore acceptance were not found or not verified.

## 9. Missing for Production

- A controlled live-call acceptance matrix for both making and receiving calls, carrier callbacks, no-answer/busy/decline, transfer, disconnect, recording notice, transcript persistence, and recovery after API/provider outages.
- Human-reviewed Telugu-English speech evaluation with speakers/accent samples relevant to Vijayawada and Hyderabad; measure STT word error rate and TTS comprehension for project names, local place names, prices, rupees/lakhs/crores, square feet, BHK, dates, times, and English technical terms.
- A configured and tested Cartesia pronunciation dictionary (or verified normalization/voice strategy) for project/person/locality names; listening tests for Telugu-script and Romanized English mixed in one sentence.
- End-to-end latency targets and telemetry for answer-to-first-audio, caller-stop-to-first-response, LLM time-to-first-token, TTS first byte, and barge-in audible stop. Preserve whole-turn grounding while evaluating safe streaming approaches.
- Provider-specific cost accounting (Cartesia and Sarvam rates), cost per connected minute by language/turn length, and budget controls. Current TTS price formula does not match the default provider.
- Durable transcript writes with retry/idempotency and alerting; explicit recording opt-in policy, secure durable storage, retention/deletion, restore tests, and access audit.
- Clean frontend typecheck/build; full voice API tests against isolated Postgres/Redis; CRM test suite; production migration/rollback and deployment runbooks.
- Production-ready deployment/operations plan: managed databases/cache, TLS/WSS routing, service health/readiness, worker scaling, secrets management, rate limits, call concurrency/circuit-breakers, monitoring, incident response, and backup/restore drills.

## 10. Next 5 Tasks

| Priority task | Why it matters | Likely files | Difficulty | Expected benefit |
|---|---|---|---|---|
| 1. Resolve the three frontend TypeScript errors and verify the frontend build | Current portal typecheck fails; this can block build/release and hides integration regressions. | `frontend/src/components/calls/CallDetailDrawer.tsx`, `frontend/src/pages/InstantDialerPage.tsx`, related call/status types | Easy–Medium | A clean frontend typecheck/build and reliable admin/client release artifact. |
| 2. Run a controlled live Vobiz acceptance matrix with Sarvam and Cartesia | Code-level mocks cannot prove carrier callbacks, audio quality, transfer bridge, recording, or real endpoints. | `agent/scripts/live_readiness.py`, `agent/agent/call_stream/`, `agent/api/src/routes/vobiz.ts`, test/runbook docs | Hard | Establish whether real inbound/outbound calls work and expose carrier/provider-specific failures. |
| 3. Measure and reduce caller-stop-to-first-audio latency while retaining grounding | Whole-turn claim validation delays substantive speech; perceived micro-ack does not improve actual answer latency. | `agent/agent/main.py`, `training_grounding.py`, `call_stream/session.py`, latency scripts | Hard | Quantified latency improvement without leaking wrong project prices/facts. |
| 4. Benchmark Telugu-English pronunciation and tune speech normalization/dictionary | Language code and normalizer support do not prove natural, understandable audio for local names, amounts, and mixed scripts. | `agent/agent/speech_normalizer.py`, `normalizer.py`, `providers/cartesia.py`, `agent/.env.example`, voice evals | Medium–Hard | Better caller comprehension and fewer mispronounced names/numbers for AP/Telangana users. |
| 5. Fix cost attribution and make transcript/recording persistence production-durable | Current Cartesia costs are priced as Sarvam; bounded transcript writes can lose turns; recordings are local. | `agent/agent/metrics_tracker.py`, `call_stream/transcript_writer.py`, `call_stream/recorder.py`, `agent/api/src/services/callRecordService.ts` | Medium–Hard | Trustworthy unit economics and resilient, auditable call records. |
