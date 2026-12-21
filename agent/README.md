# Telugu Real Estate AI Voice Agent Platform (Phase 1)

Outbound AI voice agent platform built for Indian real estate businesses. It qualifies incoming leads within 30 seconds using natural spoken Telugu ("Tenglish"), handles site visit bookings, and complies with telephony regulations.

---

## Structure

This project is the `agent/` folder of the CRM repository (https://github.com/Harshavardhan-3283/Agent):

```text
Agent/                        # CRM repo root
├── backend/                  # CRM backend (FastAPI)
├── frontend/                 # CRM frontend (React)
├── database/                 # SQL schema / seed / recreate scripts for both databases
└── agent/                    # this project (voice platform)
```

Inside `agent/` (all commands in this README run from here unless noted):

```text
.
├── .env.example              # Central environment variables template
├── infra/
│   └── docker-compose.yml    # PostgreSQL 16 & Redis 7 for local dev
├── api/                      # Node.js + Express + TypeScript API (Dialer, Webhooks, Compliance)
│   ├── src/index.ts
│   ├── package.json
│   ├── tsconfig.json
│   ├── nodemon.json
│   └── eslint.config.mjs
├── agent/                    # Python voice runtime: Vobiz WebSocket, Sarvam STT/LLM, Cartesia TTS
│   ├── main.py
│   ├── call_stream/          # Call stream server (Vobiz WebSocket stream)
│   ├── pyproject.toml
│   └── requirements.txt
├── scripts/                  # start-all.sh, run-local.sh, run-crm.sh, sims, live checks, DB backup
└── docs/
    ├── telephony/            # Vobiz stream protocol and test-call runbook
    ├── crm/                  # CRM integration, lead intake, business profile, analysis/
    └── ops/                  # Database & R2, compliance, remaining work
```

This project lives in the `agent/` folder of the CRM repository (https://github.com/Harshavardhan-3283/Agent); the CRM itself (`backend/`, `frontend/`) is in the parent folder. Before moving or sharing this project, read [Handoff Notes & Known Issues](#handoff-notes--known-issues-as-of-2026-10-28).

---

## Prerequisites

- **Node.js**: v20+ (tested with v26)
- **Python**: 3.11 (accessible via `python3.11` or `uv`)
- **Docker & Docker Compose**: For local Postgres & Redis
- **uv** (recommended for Python dependency management)

---

## Quickstart / Starting Everything Locally

### 1. Environment Configuration

Copy the root environment example to your local `.env` files as needed:

```bash
cp .env.example .env
```

### 2. Infrastructure (PostgreSQL & Redis)

Start PostgreSQL and Redis in detached mode:

```bash
docker compose -f infra/docker-compose.yml up -d
```

Verify services:
```bash
docker compose -f infra/docker-compose.yml ps
```

To stop:
```bash
docker compose -f infra/docker-compose.yml down
```

### 3. API Service (`/api`)

```bash
cd api
npm install
npm run migrate
npm run seed
npm run dev

# In a separate terminal, start the BullMQ dialer worker:
npm run worker
```

- Health check: `http://localhost:3000/health`
- Tests: `npm test`
- Lint: `npm run lint`
- Build: `npm run build`

### 4. Voice Agent Worker (`/agent`)

Create a Python 3.11 virtual environment and run the worker:

```bash
cd agent
uv venv --python 3.11
source .venv/bin/activate
uv pip install -r requirements.txt
python main.py dev
```

Lint with Ruff:
```bash
ruff check .
```

### 5. Everything at once

```bash
scripts/start-all.sh          # all services (stop | status | restart | logs)
```

Windows (PowerShell, from the repo root): `.\agent\scripts\start-all.ps1 -WithTunnels` starts the
public tunnels and all services; the same `stop | status | restart | logs` commands work.

---

## Hello Check Commands

Run these to verify each component without running background servers:

1. **Infra**: `docker compose -f infra/docker-compose.yml config`
2. **API**: `cd api && npm run lint && npm run build`
3. **Agent**: `cd agent && ruff check . && pytest tests/`

---

## Handoff Notes & Known Issues (as of 2026-10-28)

Read this before moving this project to another machine or repo, or handing it to someone else.

### 1. CRM repo: voice integration is only partly merged

The commit `ddd7598` "Voice agent integration: API keys, business profile, public leads, voice events, training room" is on `main` in https://github.com/Harshavardhan-3283/Agent. However, it only added **new** files. The edits to existing CRM files that connect them were never committed, so `git pull` succeeds but the features do not work:

| Missing on CRM `main` | Effect |
|---|---|
| `class ApiKey`, `DncAuditLog`, `BusinessProfile`, `BusinessProfileProject` and `CrmProfileVersion` in `backend/app/models/models.py` | `business_profile.py`, `api_keys.py`, `public_leads.py`, `voice_events.py` and `schema_migrate.py` import them, so the CRM backend **fails at startup** (confirmed 2026-10-28: `ImportError: cannot import name 'BusinessProfile'`) |
| `VOICE_PLATFORM_ENABLED`, `VOICE_API_URL`, `VOICE_SERVICE_KEY`, `VOICE_ORG_ID`, `VOICE_TIMEOUT_SECONDS` in `backend/app/core/config.py` | `voice_service_client.py` reads them, so instant calls and training-concept sync to this platform fail. Because `VOICE_SERVICE_KEY` is missing, `voice_events.py` also checks signatures against its hardcoded fallback secret, so signed voice events from this platform are rejected |
| 9 functions in `frontend/src/services/api.ts`: `getBusinessProfile`, `saveBusinessProfile`, `publishBusinessProfile`, `generateProfileDraft`, `getProfileVersionHistory`, `rollbackProfileVersion`, `previewProfileKnowledge`, `getTrainingRoom`, `saveTrainingConcept` | The new pages call functions that do not exist (type-check fails) |
| Import and route for `VoiceAgentKnowledgePage` in `frontend/src/App.tsx` | Business Profile page is unreachable |
| `'training-room'` page and menu entry for `pages/admin/TrainingRoomPage.tsx` in `frontend/src/CompanyAdminApp.tsx` | Admin Training Room page is unreachable |

The working versions are in the history of the old standalone repo https://github.com/Sai-Gagan77/voice-agent, commit `417d890`, under `agent-repo/` (for example `git show 417d890:agent-repo/backend/app/models/models.py` in a clone of that repo). The missing `config.py` settings and `backend/.env.example` entries also exist as uncommitted edits in the original CRM clone on Sai Gagan's machine. Port the missing pieces onto the **latest** CRM `main`; do not copy whole files over, because the CRM has since changed `models.py`, `App.tsx` and others (subscriptions, projects, team).

There are now **two** Training Room pages in the CRM: the partner's `pages/TrainingRoomPage.tsx` (wired into `App.tsx` and the sidebar) and ours `pages/admin/TrainingRoomPage.tsx` (not wired). Agree with the CRM owner which one to keep.

### 2. Sharing this project (zip or copy)

Share only tracked files (for example, from the repo root: `git archive --format=zip -o agent.zip HEAD`). Do **not** include:

- `.env`: holds every API key. Send it separately over a private channel, never by email or inside the zip.
- `recordings/`, `backups/`, `logs/`: real customer calls and phone numbers.
- `agent/.venv`, `api/node_modules`: built for one machine. Reinstall them on the new one.

### 3. Setting up on a new machine

- **Windows:** all scripts (`scripts/*.sh`, `../database/**/*.sh`) are bash and use `.venv/bin/python`. Run the project inside WSL2 (Ubuntu), with Docker Desktop using the WSL backend. PowerShell will not work.
- **Install:** Node 20+, Python 3.11, Docker. Then `cd api && npm install`, and create `agent/.venv` and install `agent/requirements.txt` (see Quickstart).
- **Database starts empty:** `docker compose -f infra/docker-compose.yml up -d`, then `cd api && npm run migrate && npm run seed`. Leads, business profiles and call history from another machine are not copied over.
- **Vobiz:** calls reach this machine through public URLs (`PUBLIC_API_URL`, `PUBLIC_STREAM_URL`). On a new machine, start the tunnels (`scripts/start-tunnels.sh`), update those values in `.env` and the Vobiz application URLs, then restart. Only one machine can receive Vobiz calls at a time.
- **CRM ↔ voice platform:** both sides must agree on these values (the CRM part works only after the `config.py` fix above):

  | CRM backend `.env` | This project's `.env` |
  |---|---|
  | `VOICE_PLATFORM_URL`, `VOICE_API_URL` | this API's base URL |
  | `VOICE_PLATFORM_TOKEN` | same value as `CRM_API_TOKEN` (`/crm/v1`) |
  | `VOICE_SERVICE_KEY` | same value as `VOICE_SERVICE_KEY` (`/service`, header `X-Service-Key`) |
  | `VOICE_PLATFORM_ENABLED=true`, `VOICE_ORG_ID` | n/a |

  Voice events sent to the CRM are signed with `VOICE_WEBHOOK_SECRET`, or `VOICE_SERVICE_KEY` when that is unset (`api/src/services/crmOutboxService.ts`). One of these must be configured on the voice API and shared with the CRM backend; event delivery is skipped when neither is set.
- **Ports:** the voice API and the CRM frontend both default to port 3000. Run one of them on another port (`scripts/start-all.sh` puts the CRM frontend on 3001).
- **CRM location:** `scripts/start-all.sh`, `scripts/run-crm.sh`, and `scripts/e2e_website_lead.py` find the CRM via `CRM_DIR` if set, else an `agent-repo/` folder inside this project, else the parent folder (the normal layout: this project is `agent/` inside the CRM repo). CRM schema is `../database/database.sql` (`voice_crm`); Voice Agent schema is `../database/voice_agent.sql`. If no CRM is found, `start-all.sh` skips it.

More open items: [docs/ops/e2e-remaining-work.md](docs/ops/e2e-remaining-work.md).
