# VOICE_AGENT

Telugu-first AI voice agent for real-estate builders (AP/Telangana): qualifies leads,
books site visits, schedules callbacks. Phone calls go through Vobiz (bidirectional WebSocket stream);
Exotel and Twilio support was removed on 2026-11-01.

## Rules
- Never print or write secret values (.env values, API keys, tokens, Authorization headers).
  Refer to variables by name only. Log phone numbers with the last 4 digits only.
- Do not commit, push or rewrite history; the owner commits.
- This project lives in the `agent/` folder of the CRM repo (https://github.com/Harshavardhan-3283/Agent).
  The CRM (`../backend`, `../frontend`) is built by a partner; leave its files alone unless asked.
- New environment variables go into `.env.example` with no value. Do not edit `.env`.
- Add new DB migrations only; never edit an applied migration.

## Test commands
Start Postgres (port 5434) and Redis first: `docker compose -f infra/docker-compose.yml up -d`

Agent (Python 3.11, venv `agent/.venv`):
- `cd agent && .venv/bin/ruff check .`
- `cd agent && .venv/bin/pytest -q -W error::RuntimeWarning`

API (Node, TypeScript):
- `cd api && npx vitest run` (uses the `voice_agent_test` database; migrates it first)
- `cd api && npx tsc --noEmit`
- `cd api && npx eslint .`

Local stack: `scripts/run-local.sh` or `scripts/start-all.sh`; live checks: `agent/.venv/bin/python scripts/live_readiness.py`.

## Folder map
- `agent/` Python voice worker
  - `main.py` TeluguVoiceAgent (browser/LiveKit path)
  - `call_stream/` Vobiz call stream server (`server.py` aiohttp `/vobiz/stream`, `session.py`, `audio_io.py`,
    `protocols.py`; design A: AgentSession with custom audio I/O, no LiveKit room)
  - `tools.py`, `safety.py`, `spoken_lines.py` (LLM instructions; no fixed lines or clips), `normalizer.py`,
    `echo_guard.py`, `lead_scoring.py`, `metrics_tracker.py`, `providers/sarvam.py` (voice per language), `evals/`
  - `scripts/vobiz_sim.py` (stream simulator), `scripts/fake_vobiz.py` (fake Vobiz REST + callbacks + stream),
    `scripts/make_demo_calls.py` (sample calls per language and business)
- `api/` Node/Express/TypeScript API
  - `src/routes/internal.ts` (agent-facing, incl. `/internal/calls/stream-start`), `src/routes/telephony.ts` (status webhook),
    `src/routes/crm.ts` (CRM integration API `/crm/v1`, `CRM_API_TOKEN`)
  - `src/services/` (callService, dncService, phoneNumberService, ...)
  - `src/dialer/` (BullMQ queue, worker, gate, sweeper/reconciler, provider credit block)
  - `src/telephony/` (provider interface, mock, vobiz_stream provider), `src/routes/vobiz.ts` (Vobiz webhooks)
  - `src/prompts/real_estate_prompt.ts` (system prompt, greeting templates)
  - `migrations/` (node-pg-migrate)
- `infra/docker-compose.yml` Postgres 5434, Redis 6379
- `docs/telephony/` Vobiz stream protocol (`vobiz-stream.md`) and test-call runbook (`vobiz-test-call.md`)
- `docs/crm/` CRM integration, lead intake, business profile, `analysis/`
- `docs/ops/` database & R2, compliance, remaining work
- `../database/database.sql` CRM portal (PostgreSQL `voice_crm`); `../database/voice_agent.sql` engine DB only
- `scripts/` run-local.sh, live_readiness.py, latency_report.py (per-turn latency from `logs/stream.log`),
  recording_gaps.py (caller-stops → agent-starts gaps from call recordings); `agent/scripts/voice_samples.py`
  (Telugu voice/temperature samples to choose by ear)
