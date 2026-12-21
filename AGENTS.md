# AGENTS.md

Context for AI coding agents (Antigravity, Claude Code, Codex, Cursor, ...). Read this first.

## What this repo is

One repo for a Telugu-first AI voice agent for real-estate builders (AP/Telangana) and its CRM:

| Folder | What | Owner |
|---|---|---|
| `backend/` | CRM backend (FastAPI, PostgreSQL `voice_crm` by default on port 5432), port 8000 | Harshavardhan-3283 (partner) |
| `frontend/` | CRM frontend (React + Vite), port 3001 via `start-all.sh` | Harshavardhan-3283 (partner) |
| `agent/` | Voice platform: `api/` (Node/TS API + dialer, port 3000), `agent/` (Python voice worker, Vobiz call stream server port 8765), `infra/`, `scripts/`, `docs/` | Sai Gagan |
| `database/` | SQL schema / seed / recreate scripts for both PostgreSQL databases (voice and CRM) | shared |

GitHub: https://github.com/Harshavardhan-3283/Agent (`main`).

## The move (2026-10-28)

Until 2026-10-27 the voice platform was a separate repo (Sai-Gagan77/voice-agent, now abandoned; ignore it) with the CRM as a submodule `agent-repo/`. On 2026-10-28 it was moved into this repo (commit `148990d`). Older conversations, notes and docs may use the old paths:

| Old path (standalone repo) | New path (this repo) |
|---|---|
| `api/` | `agent/api/` |
| `agent/` (Python worker) | `agent/agent/` |
| `scripts/`, `docs/`, `infra/`, `.env`, `.env.example` | `agent/scripts/`, `agent/docs/`, `agent/infra/`, `agent/.env`, `agent/.env.example` |
| `database/` | `database/` (repo root) |
| `agent-repo/backend/`, `agent-repo/frontend/` | `backend/`, `frontend/` |
| `CLAUDE.md`, `README.md` | `agent/CLAUDE.md`, `agent/README.md` |

On Sai Gagan's Mac the old standalone folder, with old git history and call recordings, is `~/Developer/VOICE_AGENT_old`.

## Rules

- Never print or write secret values (`.env` values, API keys, tokens, Authorization headers). Refer to variables by name only. Log phone numbers with the last 4 digits only.
- Do not commit, push or rewrite history unless the owner asks.
- Voice-platform work happens in `agent/`. Leave the partner's `backend/` and `frontend/` alone unless asked.
- New environment variables go into the matching `.env.example` with no value. Do not edit `.env` files.
- Add new DB migrations only (`agent/api/migrations/`); never edit an applied migration.
- Full voice-platform rules, folder map and test commands: `agent/CLAUDE.md`.

## Run and test

```bash
docker compose -f agent/infra/docker-compose.yml up -d     # Postgres 5434, Redis 6379
agent/scripts/start-all.sh --daemon                        # all services; also stop | status | logs
cd agent/agent && .venv/bin/pytest -q -W error::RuntimeWarning
cd agent/api && npx vitest run && npx tsc --noEmit
```

## Open issues (2026-10-28)

- **CRM database is PostgreSQL** since partner commit `281f84e`: `voice_crm` on local Postgres port 5432 (`DATABASE_URL` in `backend/.env`, default in `backend/app/core/config.py`), schema `database/database.sql`, applied by `backend/scripts/setup_postgres_crm.py` (never `--drop` a shared DB). The old SQLite `voice_crm.db` is no longer used.
- **CRM voice integration** (`ddd7598` had the new files but not the edits to existing ones) was re-applied and merged with the partner's subscription/permission work in the commit after `5523c76`: multi-language in Instant Call/Leads, the 5 `VOICE_*` settings, admin Training Room with voice sync, real calls via `/service`.
- **CRM client portal** opens on any port except 3001 (3001 is always the admin portal, `frontend/src/main.tsx`); locally it runs on 3002 because the voice API uses 3000.
- All API tests and voice-worker tests pass (2026-11-01). Calling hours (09:00-21:00 IST) are off by default since 2026-11-02 (`ENFORCE_CALLING_HOURS=true` turns them on); duplicate-call rules are on (`ENFORCE_DUPLICATE_CHECKS=false` for testing only).
- `agent/agent/requirements.txt` pins exact versions (2026-11-01), `httpx` included.
