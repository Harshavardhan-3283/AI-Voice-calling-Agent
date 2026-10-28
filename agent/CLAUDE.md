# VOICE_AGENT

Telugu-first AI voice agent for real-estate builders (AP/Telangana): qualifies leads,
books site visits, schedules callbacks. Phone calls go through Exotel (Voicebot stream).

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
  - `exotel_stream/` Exotel Voicebot WebSocket server (`server.py` aiohttp, `session.py`,
    `audio_io.py`; design A: AgentSession with custom audio I/O, no LiveKit room)
  - `tools.py`, `safety.py`, `normalizer.py`, `audio_cache.py`, `echo_guard.py`,
    `lead_scoring.py`, `metrics_tracker.py`, `providers/sarvam.py`, `evals/` (harness)
  - `scripts/exotel_sim.py` (stream simulator), `scripts/fake_exotel.py` (fake Exotel REST + callbacks + stream)
- `api/` Node/Express/TypeScript API
  - `src/routes/internal.ts` (agent-facing, incl. `/internal/calls/stream-start`), `src/routes/telephony.ts` (status webhook),
    `src/routes/crm.ts` (CRM integration API `/crm/v1`, `CRM_API_TOKEN`)
  - `src/services/` (callService, dncService, phoneNumberService, ...)
  - `src/dialer/` (BullMQ queue, worker, gate, sweeper/reconciler, provider credit block)
  - `src/telephony/` (provider interface, mock, exotel SIP provider - not used, exotel_stream provider)
  - `src/prompts/real_estate_prompt.ts` (system prompt, greeting templates)
  - `migrations/` (node-pg-migrate)
- `infra/docker-compose.yml` Postgres 5434, Redis 6379
- `docs/telephony/` Exotel/Twilio/Vobiz flow, questions, status mapping, first live call
- `docs/crm/` CRM integration, lead intake, business profile, `analysis/`
- `docs/ops/` database & R2, compliance, remaining work
- `../database/database.sql` CRM portal (PostgreSQL `voice_crm`); `../database/voice_agent.sql` engine DB only
- `scripts/` run-local.sh, live_readiness.py
