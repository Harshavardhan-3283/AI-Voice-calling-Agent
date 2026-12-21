# AI Voice Agent Architecture Findings & Blocker Audit

**Repository audited & hardened:** `c:\Users\GAGAN-APS\Documents\voice\AI-Voice-calling-Agent`  
**Audit / Release Verification Date:** 2026-12-17  
**Release Classification:** **Release-Candidate** *(Automated & unit/integration hardened; live PSTN acceptance pending)*  
**Scope:** End-to-end inspection and blocker remediation across client portal (`frontend/`), CRM backend (`backend/`), voice platform API & BullMQ dialer (`agent/api/`), real-time voice worker & telephony stream server (`agent/agent/`), PostgreSQL/Redis data stores, and AI providers (`Sarvam`, `Cartesia`, `Vobiz`).

> [!IMPORTANT]
> Every finding and status below reflects **actual code verified in the repository and observed automated test outputs**. Live PSTN calls against production Vobiz / Sarvam / Cartesia endpoints were **not** placed during this verification; real-carrier behaviour (`media jitter`, `Cartesia mixed Telugu-English prosody`, `live Vobiz webhook latency`, `real-phone barge-in timing`, `live <Dial> two-way human transfer bridge audio`) remains explicitly marked **`UNVERIFIED`**.

---

## 1. Executive Architecture Summary

The platform splits responsibilities across four runtime tiers:
1. **Client & Admin UI (`frontend/`)**: React + Vite portal ([TrainingRoomPage.tsx](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/frontend/src/pages/TrainingRoomPage.tsx)) authors Step 01 (Business Knowledge & Offerings), Step 02 (AI Persona, Lead Capture & Guardrails), and Step 03 (Conversation Flow & Actions), compiling both a structured `training_data` object and a Markdown `concept` string.
2. **CRM Control Plane (`backend/`, FastAPI + CRM Postgres `:5432`)**: Validates and stores per-project training config in `projects.training_profile` and `agent_configs` ([agent.py](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/backend/app/api/v1/agent.py)), resolves call snapshots via [resolve_call_training](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/backend/app/services/training_context.py) and [build_training_spec](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/backend/app/services/training_context.py), and triggers voice sync/dial calls over HTTPS via [voice_service_client.py](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/backend/app/services/voice_service_client.py) and [lead_orchestrator.py](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/backend/app/services/lead_orchestrator.py).
3. **Voice Platform API & Dialer (`agent/api/`, Node.js/TypeScript + Voice Postgres `:5434` + Redis `:6379`)**:
   - Exposes `/service/*` ([service.ts](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/api/src/routes/service.ts)), `/crm/v1/*` ([crm.ts](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/api/src/routes/crm.ts)), `/webhooks/vobiz/*` ([vobiz.ts](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/api/src/routes/vobiz.ts)), and `/internal/*` ([internal.ts](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/api/src/routes/internal.ts)).
   - Enforces compliance gates ([evaluateDialGate](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/api/src/dialer/gate.ts)), queues BullMQ jobs (`dial-lead`, `dial-callback`), dispatches outbound Vobiz calls ([VobizStreamProvider](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/api/src/telephony/vobiz_stream.provider.ts)), resolves immutable/project-scoped contexts ([getCallContext](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/api/src/services/callService.ts)), and delivers async CRM events via `crm_events_outbox` ([crmOutboxService.ts](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/api/src/services/crmOutboxService.ts)).
4. **Voice Worker (`agent/agent/`, Python 3.12 + LiveKit Agents SDK)**:
   - **Primary Telephony Path**: [CallStreamServer](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/agent/call_stream/server.py) (`:8765`, `/vobiz/stream`) -> [CallStreamSession](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/agent/call_stream/session.py) -> `LiveKit AgentSession` + `TeluguVoiceAgent` ([main.py](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/agent/main.py)).
   - **Secondary LiveKit Room Path** (Browser Test / SIP): [entrypoint](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/agent/main.py) -> unified `create_call_safety_manager()` + `build_voice_agent()` factory *(full parity with `CallStreamSession._init_agent_session()`)*.

---

## 2. Actual Call Execution Sequence

1. **Lead Origination & Pre-Dial Check**: Lead created or clicked in CRM UI -> FastAPI [leads.py](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/backend/app/api/v1/leads.py) / [lead_orchestrator.py](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/backend/app/services/lead_orchestrator.py) calls `resolve_call_training(db, org_id, project_id)` -> sends `concept`, `welcome_message`, `agent_name`, `crm_project_id`, and structured `training_spec` via `POST /service/instant-calls` (sync gate + DB insert + async dispatch) or `POST /crm/v1/dial` (creates lead + enqueues BullMQ `dial-lead`).
2. **Dialer Worker Execution**: [processDialJob](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/api/src/dialer/worker.ts#L300) fetches lead (including `leads.crm_project_id`), checks credit block, evaluates `evaluateDialGate()`, inserts `calls` (`status='queued'`) + `dial_initiated` event in a DB transaction, and calls [dispatchOutboundCall](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/api/src/dialer/dispatch.ts#L81) -> `VobizStreamProvider.startOutboundCall()` (`POST {VOBIZ_API_BASE_URL}/api/v1/Account/{auth_id}/Call/`). Updates call `status='ringing'`.
3. **Answer Webhook & Media Socket**: When callee answers, Vobiz POSTs `/webhooks/vobiz/answer?call_id=...&token=...` ([vobiz.ts](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/api/src/routes/vobiz.ts#L103)), which returns `<Stream>` XML pointing to `PUBLIC_STREAM_URL` (`agent/call_stream/server.py` WebSocket `:8765`).
4. **Stream Initialization & Greeting**: `CallStreamSession.handle_start()` checks prewarm cache or calls `POST /internal/calls/stream-start` ([streamStartService.ts](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/agent/api/src/services/streamStartService.ts) -> `getCallContext()`), marks call `answered`, instantiates `create_call_safety_manager(timing_config=TimingConfig.from_env())` and `build_voice_agent(self.context, ...)` (shared factory with LiveKit `entrypoint()`), claims `CallStateMachine.try_claim_greeting()`, waits ~`1.0s` stabilization (`GREETING_STABILIZATION_SECONDS`), checks if caller already spoke first, and plays the opening greeting.
5. **Real-Time Audio Loop**: Incoming 8kHz G.711 mulaw (`VobizProtocol`) decodes to PCM16 -> `StreamAudioInput` (320-byte / 20ms frames) -> Silero VAD + `SarvamSTTProvider` (`saaras:v4`) -> `on_user_turn_completed()` (explicit language switch -> script filter -> project vocabulary -> low-confidence check -> echo/filler/interruption classification -> `ConversationMemory` + `ConversationStageController`) -> `llm_node()` (`turn_id`-fenced Sarvam `sarvam-105b-conversations`, with runtime system notes inserted before the trailing caller/tool message) -> `tts_node()` (`validate_response_claims` gateway -> `normalize_speech` -> Cartesia `sonic-3.6`) -> `StreamAudioOutput` -> `VobizProtocol` (`playAudio` / `clearAudio` + `PlayedStream` checkpoint marks).
6. **Live Transfer Lifecycle & Completion**: `transfer_to_human()` validates `human_transfer_enabled` and E.164 `human_transfer_number`, calls `ApiClient.transfer_call()` -> `POST /internal/calls/:id/transfer` (logs `transfer_requested`) -> `VobizStreamProvider.transferCall()` (on 2xx logs `transfer_accepted`, on error/timeout logs `transfer_failed`) -> AI ends its leg with outcome `"transfer_initiated"` (speaking only a connecting/hold message, never claiming completed connection). When Vobiz fetches `POST /webhooks/vobiz/transfer` (logs `transfer_ringing`), it returns `<Dial action=".../webhooks/vobiz/transfer-status" method="POST">`; Vobiz's `/webhooks/vobiz/transfer-status` callback logs `transfer_connected` + `transfer_completed` (`calls.outcome='transferred'`, `leads.status='transferred'`) on bridged answer, or `transfer_failed` (`calls.outcome='transfer_failed'`) on busy/no-answer/rejection. On normal tool or silence endings (`appointment_booked`, `callback_scheduled`, `not_interested`, `no_response`, `"disconnected"`), `CallStreamSession.finalize_call()` persists lead profile, recording metadata, transcript turns, costs, and final outcome, enqueueing CRM webhook events via `crm_events_outbox`.

---

## 3. Component-to-File Mapping

| Component | Primary Module(s) | Key Functions / Classes |
|---|---|---|
| Client Training UI | `frontend/src/pages/TrainingRoomPage.tsx` | `buildConceptText`, `validateTraining`, `handleSaveAndPublish` |
| CRM Training API | `backend/app/api/v1/agent.py` | `save_my_training_concept`, `_resolve_training_config` |
| CRM Training Compiler | `backend/app/services/training_context.py` | `resolve_call_training`, `build_training_spec`, `spoken_identity` |
| CRM Voice Client & Orchestrator | `backend/app/services/voice_service_client.py`, `lead_orchestrator.py` | `create_instant_call`, `sync_training_concept`, `_dial_via_voice_platform` |
| Voice Platform Service & CRM APIs | `agent/api/src/routes/service.ts`, `crm.ts`, `internal.ts` | `/service/instant-calls`, `/crm/v1/dial`, `/internal/calls/stream-start` |
| Training Persistence & Prompt Builder | `agent/api/src/services/trainingConceptService.ts`, `prompts/dynamic_business_prompt.ts` | `saveTrainingConcept`, `buildDynamicBusinessSystemPrompt` |
| Dialer Queue & Worker | `agent/api/src/dialer/queue.ts`, `worker.ts`, `gate.ts`, `dispatch.ts` | `processDialJob`, `processCallbackJob`, `evaluateDialGate`, `dispatchOutboundCall` |
| Context & Outcome Services | `agent/api/src/services/callService.ts`, `streamStartService.ts`, `crmOutboxService.ts` | `getCallContext`, `buildCallContextPayload`, `updateCallOutcome`, `recordCallAction`, `startStreamCall` |
| Vobiz Webhooks & Provider | `agent/api/src/telephony/vobiz_stream.provider.ts`, `routes/vobiz.ts` | `VobizStreamProvider.startOutboundCall`, `/webhooks/vobiz/answer` |
| Stream Server & Session | `agent/agent/call_stream/server.py`, `session.py`, `audio_io.py`, `protocols.py` | `CallStreamServer`, `CallStreamSession`, `StreamAudioInput`, `StreamAudioOutput`, `VobizProtocol` |
| Agent Runtime & Controls | `agent/agent/main.py`, `language_controller.py`, `conversation_state.py`, `call_lifecycle.py` | `TeluguVoiceAgent`, `LanguageController`, `ConversationMemory`, `ConversationStageController`, `CallStateMachine`, `TimingConfig` |
| Grounding & Normalization | `agent/agent/training_spec.py`, `training_grounding.py`, `normalizer.py`, `speech_normalizer.py` | `parse_training_spec`, `validate_response_claims`, `stream_grounded_text`, `normalize_speech`, `normalize_indian_speech` |
| Safety, Echo & Tools | `agent/agent/safety.py`, `echo_guard.py`, `tools.py` | `CallSafetyManager`, `EchoGuard`, `classify_interruption_utterance`, `create_call_tools` |
| AI Provider Adapters | `agent/agent/providers/sarvam.py`, `cartesia.py`, `fallback_tts.py` | `SarvamSTTProvider`, `SarvamLLMProvider`, `CartesiaTTSProvider`, `CartesiaWithSarvamFallback` |

---

## 4. Important Functions & Responsibilities

- **`resolve_call_training` (`backend/app/services/training_context.py`)**: Resolves project `AgentConfig`, concatenates non-failed `KnowledgeDocument` rows for that project, extracts `spoken_identity`, builds structured `training_spec`, and refuses fallback to org-level `AgentConfig` for non-default projects.
- **`evaluateDialGate` (`agent/api/src/dialer/gate.ts`)**: Enforces (1) dev `DIAL_ALLOWLIST`, (2) `dnc_numbers`, (3) IST calling window, (4) attempt cap `< 3`, (5) project-specific `project_training_profiles` / `profile_projects` / org profile existence, (6) tenant concurrency limit (`retry_10s`).
- **`getCallContext` (`agent/api/src/services/callService.ts`)**: Freezes/reads `training_concept`, `training_spec_json`, `training_version`, `facts_hash`, and `language_mode` **fail-closed**: rejects (`null`) when a project-scoped call lacks project configuration, references a foreign tenant's `crm_project_id`, or omits `crm_project_id` on an organization without an explicit `is_default=true` project (never substituting org defaults or another project's training).
- **`validate_response_claims` & `stream_grounded_text` (`agent/agent/training_grounding.py`)**: Whole-response atomic pre-TTS claim validation gateway (`atomic_turn=True` in `main.py::tts_node()`) inspecting demo leaks, Never-Say rules, contacts/URLs, unsupported discounts/guarantees/EMIs, clause-level multi-offering comparison pricing, cross-sentence pronouns & `"other one"` switches via `ConversationMemory.active_offering`, rates/EMIs, and unapproved money figures; replaces the entire blocked reply with Step 02 `unknown_strategy` before any text reaches TTS.
- **`LanguageController` (`agent/agent/language_controller.py`)**: Pins primary language from Step 02, permits natural English tech terms inside `te-IN` without auto-switching, and switches persistently only on explicit caller requests (`detect_explicit_language_switch`).
- **`ConversationMemory` & `ConversationStageController` (`agent/agent/conversation_state.py`)**: Tracks collected customer slots, requirement corrections, disclosed facts/prices, semantic repetition checks, and Step 03 stage directives.
- **`CallStateMachine` & `TimingConfig` (`agent/agent/call_lifecycle.py`)**: Coordinates monotonic `turn_id` fencing, duplicate-greeting locking, superseded LLM merge, split silence budgets, and disconnect state transitions.

---

## 5. Key Data Structures & Database Tables

- **Database Migrations (`agent/api/migrations/`)**: `1790766132194_initial-schema.js` through `1790766132212_project-training-isolation.js` define `tenants`, `agents`, `leads` (includes `crm_project_id`, `preferred_language`, `profile`, `score`), `calls` (includes frozen snapshot columns `training_concept`, `training_welcome`, `training_agent_name`, `crm_project_id`, `training_spec_json`, `facts_hash`, `profile_version_id`, `profile_project_id`), `project_training_profiles`, `business_profile_versions`, `profile_projects`, `callbacks`, `call_events`, `call_recordings`, `transcript_turns`, `dnc_numbers`, `phone_numbers`, and `crm_events_outbox`.
- **`CallContext` (`agent/api/src/services/callService.ts`)**: `call_id`, `tenant_id`, `lead_id`, `direction`, `call_type`, `project`, `company_name`, `agent_name`, `voice`, `language_mode`, `system_prompt`, `project_facts`, `greeting_templates`, `crm_project_id`, `training_spec`, `training_version`, `facts_hash`, `visit_hours`.
- **`TrainingSpec` (`agent/agent/training_spec.py`)**: Holds Step 01 (`company_name`, `project_name`, `industry`, `description`, `address_locations`, `working_hours`, `offerings: list[OfferingSpec]`, `faqs: list[FAQSpec]`, `benefits`, `terms_conditions`, `reference_links`), Step 02 (`agent_name`, `agent_role`, `voice_language`, `primary_objective`, `welcome_message`, `questions_to_ask`, `collected_fields`, Guardrails/Never-Say/Objections/Unknown), Step 03 (`opening_instructions`, `stages: list[StageSpec]`, `closing_instructions`, booking/callback/human-transfer flags), and isolation metadata (`organization_id`, `crm_project_id`, `training_version`, `facts_hash`).

---

## 6. Tenant / Project Context Propagation

1. `TrainingRoomPage.tsx` scopes API calls by `?project_id=...`.
2. `backend/app/api/v1/agent.py` scopes `AgentConfig` & `Project` by `(org_id, pid)` and pushes `crm_project_id`, `is_default`, `training_spec` to `agent/api`.
3. `trainingConceptService.ts` isolates non-default projects in `project_training_profiles` (`(tenant_id, crm_project_id)`) without mutating shared `agents` or default `business_profile_versions`.
4. `instantCallService.ts` & `dialer/worker.ts` freeze `training_concept`, `training_spec_json`, `crm_project_id`, `company_name`, `project_name` onto the `calls` row.
5. `callService.ts::getCallContext` reads the frozen call snapshot and fails closed (`null`) for unconfigured projects, foreign-tenant `crm_project_id`s, and missing `crm_project_id`s when no `is_default=true` project exists (verified in `business_profile.test.ts` and `training_isolation.test.ts`).
6. `CallStreamSession._init_agent_session()` and LiveKit `entrypoint()` both call shared `create_call_safety_manager()` + `build_voice_agent(context, ...)` -> `TeluguVoiceAgent` -> `TrainingSpec` -> `ConversationMemory(tenant_id, project_id, training_version)`.

---

## 7. Training Room Configuration Flow

- **Step 01**: Persisted in `projects.training_profile['training_data']['step1']` + compiled `concept`. Passed as structured `training_spec.offerings[]` (including stable `id`: `"off_1"`, ...), `faqs[]`, plus multi-line Markdown text (`_parse_offerings_from_text()` parses both `- Name (Price)` and `Offering N:\n- Price:` forms). **Pricing isolation** is enforced in `validate_response_claims()` across exact names, paraphrased token overlap, and single-offering caller pronouns.
- **Step 02**: Persisted in `step2` + `AgentConfig` (`_resolve_training_config()` returns `None` for unconfigured non-default or foreign projects and surfaces `project_configured=False` / `missing_project_configuration=True`). Reaches runtime prompt and `TrainingSpec` (`agent_name`, `voice_language`, `questions_to_ask`, `unknown_strategy`, `forbidden_never_say_terms`).
- **Step 03**: `stages`, `opening_instructions`, `closing_instructions`, `human_transfer_enabled`, and E.164 `human_transfer_number` are exposed in `TrainingRoomPage.tsx`, validated with `422` in `backend/app/api/v1/agent.py`, persisted in `training_spec`, and enforced by `ConversationStageController` + `create_call_tools()`. Booking, callback, and live transfer booleans physically gate runtime tools.

---

## 8. Provider Configuration & Fallback Behaviour

| Layer | Provider Adapter | Runtime Model Invoked | Key Runtime Parameters | Fallback / Error Behaviour |
|---|---|---|---|---|
| **LLM** | `SarvamLLMProvider` (`providers/sarvam.py`) | `sarvam-105b-conversations` (`usable_llm_model` maps retired `30b`/`2b` names) | `base_url=https://api.sarvam.ai/v1`, `timeout=LLM_TIMEOUT_MS` (4000ms), `max_completion_tokens=250`, `parallel_tool_calls=False` | Optional `LLM_FALLBACK_MODEL` via LiveKit `FallbackAdapter`; `llm_node` falls back to `Agent.default.llm_node` only if custom wrapper raised before yielding |
| **STT** | `SarvamSTTProvider` (`providers/sarvam.py`) | `saaras:v4` (`sarvam.STT`) by default; `STTRealtime` (`v3`) only if `STT_ENGINE!=v4` | `language=te-IN/en-IN/hi-IN` (`unknown` if auto), `mode=transcribe` when locked (`codemix` if unlocked/`v3`), `sample_rate=8000\|16000`, `high_vad_sensitivity=True`, `flush_signal=True`, SDK `supports_prompt=False` | `stt_node` automatically reconnects dropped WebSockets (`0.1s` delay) and recycles WS on `request_stt_reconnect()` |
| **TTS** | `CartesiaTTSProvider` (`providers/cartesia.py`) | `sonic-3.6` (`cartesia.TTS`) | `encoding=pcm_s16le`, `sample_rate=8000` (stream) / `24000` (browser default), `speed=[0.6..2.0]`, optional `pronunciation_dict_id`, `SentenceTokenizer(min_sentence_len=1)` | `CartesiaWithSarvamFallback` is **disabled by default** (`TTS_ALLOW_PROVIDER_FALLBACK="false"`) to prevent silent voice/model switching |
| **Telephony** | `VobizStreamProvider` (`vobiz_stream.provider.ts`) | Vobiz Call API (`/api/v1/Account/{id}/Call/`) + WS `<Stream>` | `8kHz` `audio/x-mulaw`, `bidirectional=true`, `time_limit=1800`, HMAC + per-call token auth | Credit block (401/402/403) pauses dialer (`provider_blocked`); API timeout marks `unknown` -> `reconcileOutboundCalls()` |

---

## 9. Confirmed Audit Status of Known Blockers (`B1`–`B6`)

Inspected directly against current code (**Green = Resolved & Connected**, **Amber = Partial / Environment-Dependent**, **Red = Confirmed Active Gap**):

| ID | Blocker Scope | Current Code Reality & Verification | Status |
|---|---|---|---|
| **B1** | Structured Training Room JSON vs prompt parsing | **Resolved**: Both `CallStreamSession._init_agent_session()` (`session.py`) and `main.py::entrypoint()` now use shared `build_voice_agent()` + `create_call_safety_manager()`, passing structured `CallContext` (`training_spec` JSON with `offerings[].id`, `faqs[]`, `stages[]`). `_parse_offerings_from_text()` also parses `TrainingRoomPage.tsx`'s multi-line `Offering N:` format as backup. Parity verified by `test_unified_agent_factory_and_timing_parity`. | **GREEN (Resolved & Tested)** |
| **B2** | Streaming validation, offering-price isolation, discounts/guarantees, EMI, unknown response | **Resolved in code & tests**: `training_grounding.py` enforces `offerings[].id`, paraphrased overlap (`_match_offerings_in_text`), clause-level comparison checks (`1,50,000` comma-safe), `ConversationMemory.active_offering` & `"other one"` switching, digitless EMI blocking, and `atomic_turn=True` whole-response validation in `main.py::tts_node()` before any TTS audio is emitted. Live Sarvam 105B acoustic behavior remains `UNVERIFIED` without live PSTN calls. | **PASS (unit) / UNVERIFIED (live)** |
| **B3** | Tenant/project propagation, fail-closed dialer & context gates, Step 03 transfer UI | **Resolved**: `_resolve_training_config()` (`backend/app/api/v1/agent.py`) returns `None` + `missing_project_configuration=True` for unconfigured non-default or foreign projects; `callService.ts::getCallContext` fails closed (`null`) on foreign or unconfigured projects or missing `crm_project_id` when no default exists; `TrainingRoomPage.tsx` Step 03 UI + `422` validation expose `human_transfer_enabled` & `human_transfer_number`. Verified by `backend/test_training_project_isolation.py`, `business_profile.test.ts`, and `training_isolation.test.ts` (`8/8` pass). | **PASS (unit/integration)** |
| **B4** | Language switching, premature script filter, STT config | **Resolved in code & tests**: Shared `build_voice_agent()` initializes `LanguageController` from `TrainingSpec.voice_language` *before* turn handling on both Vobiz and LiveKit paths; explicit switches update `LanguageController`, STT (`switch_stt_language` + `request_stt_reconnect`), TTS, and `normalize_speech()` while keeping Tenglish code-switching intact. `saaras:v4` SDK limitation (`supports_prompt=False`) remains mitigated by post-STT `apply_project_vocabulary()`. Live carrier speech accuracy is `UNVERIFIED`. | **GREEN (code) / UNVERIFIED (live)** |
| **B5** | Cartesia Sonic 3.6 config & Indian number normalization | `CartesiaTTSProvider` passes `speed`, `pronunciation_dict_id`, `SentenceTokenizer`, and disables silent Sarvam fallback by default (`TTS_ALLOW_PROVIDER_FALLBACK="false"`); `speech_normalizer.py` + `normalizer.py` handle `en-IN`, `hi-IN`, and `te-IN` Indian currency/numbers/dates/times/phones/tech terms. `CARTESIA_PRONUNCIATION_DICT_ID` is unset in `.env` by default (`dict=none`), and live Cartesia `sonic-3.6` Indian audio quality is **`UNVERIFIED` without live PSTN playback**. | **GREEN (code) / UNVERIFIED (audio)** |
| **B6** | Memory, stage control, call state, turn fencing, split silence timers, 6-state human transfer | **Resolved in code & tests**: Unified `create_call_safety_manager()` attaches `TimingConfig.from_env()` split timers to both paths; `StreamAudioOutput.clear_buffer()` records `last_cancel_latency_ms` & triggers `CallStateMachine.invalidate_turn("barge_in_clear_buffer")` (`< 200ms` verified in async 10-step pipeline test); 6-state human transfer lifecycle (`transfer_requested` -> `transfer_accepted` -> `transfer_ringing` -> `transfer_connected` -> `transfer_completed` / `transfer_failed`) implemented across `tools.py`, `/internal/calls/:id/transfer`, `/webhooks/vobiz/transfer`, and `/webhooks/vobiz/transfer-status` (`<Dial action>` callback). Live PSTN carrier ringing, human answer audio bridge, and audible interruption stop remain **`UNVERIFIED`**. | **PASS (unit/integration) / UNVERIFIED (live PSTN)** |

---

## 10. Remaining Operational Constraints & Notes

1. **SDK / Environment Constraints**:
   - Sarvam `saaras:v4` (`livekit-plugins-sarvam==1.8.3`) sets `supports_prompt=False`; domain vocabulary injection operates post-STT via `apply_project_vocabulary()`.
   - `CARTESIA_PRONUNCIATION_DICT_ID` is unset in default `.env`; Cartesia `sonic-3.6` currently relies on `speech_normalizer.py` + `normalizer.py`.
   - `TTS_ALLOW_PROVIDER_FALLBACK="false"` strictly pins Cartesia `sonic-3.6` (no silent fallback to Sarvam Bulbul on HTTP 402/outage unless explicitly opted in).
2. **Pre-existing Upstream API Test Failures Resolved**: Fixed `CONCURRENCY_LIMIT_REACHED` status (`422` in `instantCallService.ts`) and `e2e_vobiz.test.ts` timing/outcome expectations (`19/19` test files, `176/176` Vitest tests pass).

---

## 11. Unverified Behaviours (Live PSTN & Provider Audio)

- Real-world Sarvam `saaras:v4` accuracy on mixed Telugu-English, Hindi, and accented telephony audio over 8kHz G.711 mulaw (`UNVERIFIED` — no live PSTN calls placed).
- Real-world Cartesia `sonic-3.6` pronunciation fidelity across Telugu-English sentences, Indian names, numbers, emails, URLs, and technical terms without an active `CARTESIA_PRONUNCIATION_DICT_ID` (`UNVERIFIED`).
- End-to-end live PSTN timing metrics (`150-250ms` VAD barge-in, `100-200ms` Vobiz `clearAudio` audible cut-off latency at caller's handset, `1.0s` answer stabilization) (`UNVERIFIED`).
- Live Vobiz `<Dial action>` webhook delivery & two-way bridge audio when a human agent answers, declines, or times out (`UNVERIFIED` on PSTN; webhook state transitions verified in `transfer.test.ts`).

---

## 12. Release Validation Matrix (`PASS` / `FAIL` / `UNVERIFIED`) & 15-Gate Checklist

> **Recommended Release Classification:** **Release-Candidate** (do NOT promote to production until the 4 live PSTN acceptance scenarios in Section 11 are executed and observed on real mobile calls).

### Engineering Deliverable Status

| Requirement | Verification Evidence / Observed Command Result | Status |
|---|---|---|
| **P0 — Unify Agent Initialization** | Shared `build_voice_agent()` & `create_call_safety_manager()` wired in `main.py::entrypoint()` and `CallStreamSession._init_agent_session()`; verified in `test_unified_agent_factory_and_timing_parity` + `test_turn_risks.py` | **PASS** |
| **P0 — Honest 6-State Human Transfer** | `TrainingRoomPage.tsx` UI + E.164 `422` + `tools.py` (`transfer_initiated`) + `/internal/calls/:id/transfer` (`transfer_requested` -> `transfer_accepted`) + `/webhooks/vobiz/transfer` (`transfer_ringing`) + `/webhooks/vobiz/transfer-status` (`transfer_connected`/`transfer_completed` vs `transfer_failed`); verified in `transfer.test.ts`, `test_multi_industry_playbooks.py`, `test_master_voice_architecture.py` | **PASS (unit/integration)** / **UNVERIFIED (live PSTN)** |
| **P0 — Fail-Closed Project Isolation** | `_resolve_training_config()` (`backend/app/api/v1/agent.py`) + `getCallContext()` (`callService.ts`) reject foreign, unconfigured non-default, and unconfigured project-less orgs; verified in `test_training_project_isolation.py` (`2/2`), `business_profile.test.ts`, and `training_isolation.test.ts` (`8/8`) | **PASS** |
| **P1 — Whole-Response & Adversarial Grounding** | `atomic_turn=True` in `tts_node()` + clause-level comparisons + `"other one"` context + digitless EMI blocking; verified in `test_p1_adversarial_grounding_and_whole_response_atomic_gate` | **PASS (unit)** / **UNVERIFIED (live LLM)** |
| **P1 — Interruption & Audio Cancellation** | Full 10-step async barge-in chain (`StreamAudioOutput.clear_buffer()`, Vobiz `clearAudio`, queue drain, `last_cancel_latency_ms < 200ms`, `CallStateMachine` turn fencing); verified in `test_full_async_barge_in_audio_cancellation_pipeline` | **PASS (unit/async)** / **UNVERIFIED (live handset audio)** |
| **P1 — Language Switching** | `LanguageController` explicit switches update STT (`request_stt_reconnect()`), LLM directives, `normalize_speech()`, and TTS while preserving Tenglish; verified offline | **PASS (unit)** / **UNVERIFIED (live audio)** |
| **P1 — Provider & Speech Quality** | Indian currency/lakhs/crores/dates/phones/tech-term normalization + SDK configs tested offline; live telephony audio & acoustic evaluation not run | **PASS (unit)** / **UNVERIFIED (live audio)** |
| **P2 — Full Regression & Type Checks** | `frontend`: `npx tsc --noEmit` (**exit 0**); `backend`: `pytest test_training_project_isolation.py` (**2 passed**); `agent/api`: `npx tsc --noEmit` & `npx vitest run --no-file-parallelism` (**19 files / 176 passed**); `agent/agent`: `pytest -q -W error::RuntimeWarning` (**458 passed**) | **PASS** |
| **P2 — Controlled Live PSTN Acceptance Tests** | Live carrier Vobiz PSTN calls to real mobile numbers not executed in this environment | **UNVERIFIED** |

### Production Release Gates (15-Gate Audit Tracker)

| # | Gate | Offline / Automated Code Status | Live PSTN Release Status |
|---|---|---|---|
| 1 | **Project isolation** (fail-closed) | **PASS** (`backend` + `business_profile.test.ts` + `training_isolation.test.ts`) | **UNVERIFIED** (live concurrent calls) |
| 2 | **Training Room grounding** (all 9 adversarial cases, atomic turn) | **PASS** (`test_master_voice_architecture.py` + `test_training_grounding.py`) | **UNVERIFIED** (live Sarvam 105B) |
| 3 | **Step 02 guardrails** (Never-Say, unknown strategy, transfer toggle) | **PASS** (unit tests) | **UNVERIFIED** (live call) |
| 4 | **Step 03 conversation flow** (`ConversationStageController`) | **PASS** (unit tests) | **UNVERIFIED** (live call) |
| 5 | **Language switching** (Te/En/Hi + Tenglish) | **PASS** (unit tests) | **UNVERIFIED** (accented live audio) |
| 6 | **Speech normalization** (Rs, lakhs, crores, dates, phones, tech) | **PASS** (unit tests) | **UNVERIFIED** (`CARTESIA_PRONUNCIATION_DICT_ID` unset) |
| 7 | **Interruption & cancellation** (10-step async chain) | **PASS** (`test_full_async_barge_in_audio_cancellation_pipeline`) | **UNVERIFIED** (carrier buffer & handset) |
| 8 | **Silence handling** (greeting 3s/5s/5s, mid-call 4.5s/6s, hold 25s) | **PASS** (`test_safety.py` + `test_voicemail.py`) | **UNVERIFIED** (live carrier PSTN) |
| 9 | **Human transfer** (all 6 states: requested->accepted->ringing->connected/completed or failed) | **PASS** (`transfer.test.ts`) | **UNVERIFIED** (real phone bridge audio) |
| 10 | **Call finalization** (transcripts, recordings, outcomes, outbox) | **PASS** (`e2e_vobiz.test.ts`) | **UNVERIFIED** (live PSTN) |
| 11 | **Provider failures** (Sarvam/Cartesia/Vobiz timeouts & errors) | **PASS** (mocked HTTP/abort tests) | **UNVERIFIED** (live provider outages) |
| 12 | **Concurrent calls** (tenant isolation & concurrency gate) | **PASS** (`service_api.test.ts`) | **UNVERIFIED** (live concurrent trunks) |
| 13 | **Regression suites** (`frontend`, `backend`, `agent/api`, `agent/agent`) | **PASS** (0 / 2 / 176 / 458) | **PASS** (automated) |
| 14 | **Live PSTN acceptance** (4 controlled real-phone calls) | Not executed | **UNVERIFIED (Required Gate)** |
| 15 | **Release observability** (call ID, turn ID, transfer & error events) | **PASS** (logged in tests) | **UNVERIFIED** (live call audit trail) |
