# 01 - System Inventory & Architecture Components

This document details the software stack, process hierarchy, directory architecture, environment variables (100% coverage), and third-party integrations discovered in `agent-repo`.

---

## 1. Stack Detection (R2.1)

| Layer / Technology | Technology Identified | File Evidence | Notes |
| :--- | :--- | :--- | :--- |
| **Backend Language** | Python 3.10+ | `backend/requirements.txt:1-10` | Modern async Python with type annotations |
| **Backend Web Framework** | FastAPI 0.110+ / Starlette | `backend/requirements.txt:1`, `backend/app/main.py:2` | ASGI framework with Uvicorn |
| **Database (Primary)** | SQLite (dev) / PostgreSQL (prod) | `backend/app/core/config.py:26`, `backend/app/core/database.py:9-17` | Default SQLite `voice_crm.db`, URL configurable |
| **Database (Secondary/Realtime)**| Google Cloud Firestore | `backend/requirements.txt:9`, `backend/app/core/firebase.py:6-28` | Firebase Admin SDK + Web Firestore client |
| **ORM / Query Engine** | SQLAlchemy 2.0+ | `backend/requirements.txt:3`, `backend/app/models/models.py:1-18` | Declarative models with eager loading |
| **Data Validation / Typing** | Pydantic v2 (2.6+) | `backend/requirements.txt:4`, `backend/app/schemas/schemas.py:1-10` | Schema models and request parsing |
| **Queue / Asynchronous Worker** | Python `asyncio` task loop over SQLite `call_jobs` table | `backend/app/services/call_queue_service.py:1-35` | In-process worker with 2-second polling |
| **Cache / In-Memory Store** | Redis (pub/sub & websocket scaling) with in-memory fallback | `backend/app/core/config.py:29`, `backend/app/api/websocket.py:18-35` | Redis URL configurable; falls back to Python sets |
| **Frontend Language** | TypeScript ~6.0.2 / React 19.2.8 | `frontend/package.json:17-18,32` | Modern React 19 with strict TypeScript |
| **Frontend Framework & Build** | Vite 8.3.0 | `frontend/package.json:7-12,33` | Dual-port dev server (3000: client, 3001: admin) |
| **Styling & Design System** | Tailwind CSS 3.4.19 + PostCSS | `frontend/package.json:30-31`, `frontend/tailwind.config.js:1-20` | Utility CSS with custom real-estate slate palette |
| **Icons & Visualization** | Lucide React 1.48 + Recharts 3.10 | `frontend/package.json:16,19` | Dashboard analytics charts and SVG icons |
| **Excel Parsing** | SheetJS (`xlsx` 0.18.5) | `frontend/package.json:21`, `frontend/src/pages/LeadsPage.tsx:1-25` | Client-side bulk import parsing |
| **Frontend Linter** | Oxlint 1.81.0 | `frontend/package.json:10,29` | High-speed Rust-based linter |
| **Backend Test Runner** | Starlette TestClient / Python unittest | `backend/test_api.py:1-6`, `backend/test_security_isolation.py:1-18` | Offline test suites using local SQLite |

---

## 2. Directory Structure to Depth 3 (R2.2)

```
agent-repo/
├── README.md                      # High-level architecture and platform philosophy overview
├── firestore.rules                # Google Cloud Firestore client SDK access control rules
├── backend/                       # Python FastAPI backend application
│   ├── run.py                     # Entry point script starting Uvicorn server on port 8000
│   ├── requirements.txt           # Python dependency specification
│   ├── serviceAccountKey.json.example # Firebase service account template
│   ├── test_admin_api.py          # Regression tests for Company Admin routes
│   ├── test_api.py                # Regression tests for core API endpoints
│   ├── test_queue_billing.py      # Queue concurrency, backup, and billing tests
│   ├── test_security_isolation.py # Tenant isolation and authentication security tests
│   └── app/                       # Core backend package
│       ├── main.py                # FastAPI application initialization, CORS, routers, lifespan
│       ├── api/                   # API route handlers (REST v1 and WebSocket)
│       │   ├── v1/                # 15 domain routers (auth, company, leads, calls, etc.)
│       │   └── websocket.py       # Live call streaming WebSocket (/ws/live-calls)
│       ├── core/                  # Core configurations, database engine, auth deps, schema sync
│       │   ├── config.py          # Environment settings loader (Settings class)
│       │   ├── database.py        # SQLAlchemy engine, session maker, get_db dependency
│       │   ├── deps.py            # JWT token validation, require_client_org_id, require_admin
│       │   ├── firebase.py        # Firebase Admin SDK initialization and Firestore client
│       │   └── schema_migrate.py  # Dynamic ALTER TABLE migrations for SQLite
│       ├── models/                # SQLAlchemy database entities
│       │   ├── __init__.py        # Model registry exports
│       │   └── models.py          # 22 database table models
│       ├── schemas/               # Pydantic validation schemas
│       │   └── schemas.py         # Request and response schemas
│       └── services/              # Business logic, carrier integrations, and simulations
│           ├── admin_bootstrap.py # Default admin credential seeding
│           ├── analytics_service.py # Metrics aggregation and calculation
│           ├── auth_service.py    # Password hashing, JWT token creation/decoding
│           ├── call_queue_service.py # SQLite-backed outbound call queue worker
│           ├── crm_sync_service.py # Outbound CRM webhook dispatcher
│           ├── email_service.py   # Resend and SMTP email dispatcher
│           ├── firestore_service.py # SQL-to-Firestore synchronization
│           ├── follow_up_service.py # Post-call WhatsApp/SMS follow-up automation
│           ├── lead_orchestrator.py # Multi-turn call simulation & recording generator
│           ├── livekit_service.py # LiveKit room credential simulation
│           ├── plivo_service.py   # Plivo outbound PSTN dispatcher and simulator
│           ├── recording_tokens.py # HMAC token generator for audio URLs
│           ├── sarvam_service.py  # Sarvam AI TTS/STT and dialogue generator
│           ├── seed_data.py       # Default master rates and tenant seeding
│           └── sms_service.py     # MSG91 and Twilio SMS integration
└── frontend/                      # React 19 + TypeScript + Vite frontend application
    ├── index.html                 # HTML application mount root
    ├── package.json               # NPM scripts and dependency manifest
    ├── vite.config.ts             # Vite bundler configuration and proxy rules
    ├── tailwind.config.js         # Tailwind CSS styling tokens and breakpoints
    ├── tsconfig.json              # TypeScript project reference root
    ├── public/                    # Static public assets (icons.svg, favicon.svg)
    └── src/                       # Frontend application source
        ├── main.tsx               # Dual-portal bootstrapper (port 3001: admin, port 3000: client)
        ├── App.tsx                # Client CRM portal entry point and page routing
        ├── CompanyAdminApp.tsx    # Company Super Admin portal entry point and page routing
        ├── types/                 # TypeScript interfaces and data model types
        ├── utils/                 # Formatting, date helpers, waveform math
        ├── services/              # API clients, WebSocket listener, Firebase Web SDK, auth context
        ├── pages/                 # Client portal page views (Calls, Leads, Appointments, etc.)
        │   └── admin/             # Company Admin page views (Clients, Billing, Rates, Training, etc.)
        └── components/            # Reusable UI widgets, layout headers, modals, drawers
            ├── layout/            # Sidebar, Header, Navigation controls
            ├── calls/             # CallDetailDrawer, audio waveform player, transcript views
            ├── common/            # Status badges, tabs, metrics cards, buttons
            └── simulator/         # Interactive Live Call Simulator modal
```

---

## 3. Processes and Service Start Mechanisms (R2.3)

| Service / Process | Type | Start Command / Entrypoint | Configuration Source |
| :--- | :--- | :--- | :--- |
| **Backend REST API** | Web Server (ASGI) | `python run.py` (or `uvicorn app.main:app --port 8000`) (`backend/run.py:4`) | `backend/app/core/config.py:20-108` |
| **Call Queue Worker** | Background Async Loop | Spawned automatically within backend lifespan (`backend/app/main.py:38-48`) | `CALL_QUEUE_WORKER_ENABLED=true` (`call_queue_service.py:251`) |
| **Live Call WebSocket** | WebSocket Handler | Mounted on FastAPI server at `/ws/live-calls` (`backend/app/api/websocket.py:49`) | In-memory broadcast + Redis pub/sub |
| **Client Portal UI** | SPA Frontend | `npm run dev` (`vite --port 3000`) (`frontend/package.json:7`) | Vite dev server proxying `/api` to port 8000 |
| **Company Admin UI** | SPA Frontend | `npm run dev:admin` (`vite --port 3001`) (`frontend/package.json:8`) | Vite dev server on port 3001 |
| **Docker / Compose** | Container Daemon | **ABSENT** — No `Dockerfile` or `docker-compose.yml` found in `agent-repo` | Native Node and Python execution only |

---

## 4. Environment Variables Inventory (100% Coverage) (R2.4)

The codebase reads exactly **59 unique environment variables** across Python and TypeScript files.

| # | Variable Name | Read File & Line | Default Value | Purpose / Description |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `DATABASE_URL` | `backend/app/core/config.py:26` | `"sqlite:///./voice_crm.db"` | Relational database connection string (SQLite or PostgreSQL) |
| 2 | `REDIS_URL` | `backend/app/core/config.py:29` | `"redis://localhost:6379/0"` | Redis instance URL for WebSocket pub/sub scaling |
| 3 | `SECRET_KEY` | `backend/app/core/config.py:32` | `"super-secret-telephony-ai-key-2026-telugu-voice"` | Cryptographic secret for signing JWTs and audio recording tokens |
| 4 | `ACCESS_TOKEN_EXPIRE_MINUTES` | `backend/app/core/config.py:33` | `10080` (7 days) | Expiration window for JWT authorization tokens |
| 5 | `FRONTEND_CLIENT_URL` | `backend/app/core/config.py:34` | `"http://localhost:3000"` | Base URL for client web portal (used in onboarding emails) |
| 6 | `FRONTEND_ADMIN_URL` | `backend/app/core/config.py:35` | `"http://localhost:3001"` | Base URL for Company Admin portal |
| 7 | `CORS_ORIGINS` | `backend/app/core/config.py:37` | `"http://localhost:3000,http://localhost:3001,..."` | Comma-delimited list of allowed HTTP browser origins |
| 8 | `CALL_QUEUE_WORKER_ENABLED` | `backend/app/core/config.py:42` | `"true"` | Boolean flag controlling in-process outbound call worker loop |
| 9 | `SQLITE_BACKUP_DIR` | `backend/app/core/config.py:47` | `"./backups"` | Local filesystem directory for SQLite snapshot backups |
| 10 | `RESEND_API_KEY` | `backend/app/core/config.py:50` | `""` | API key for Resend transactional email platform |
| 11 | `RESEND_FROM` | `backend/app/core/config.py:51` | `"Agent CRM <onboarding@resend.dev>"` | Default RFC 5322 From address for Resend emails |
| 12 | `SMTP_HOST` | `backend/app/core/config.py:52` | `""` | Fallback SMTP host for email delivery |
| 13 | `SMTP_PORT` | `backend/app/core/config.py:53` | `587` | Port for SMTP server |
| 14 | `SMTP_USER` | `backend/app/core/config.py:54` | `""` | Username / email address for SMTP authentication |
| 15 | `SMTP_PASSWORD` | `backend/app/core/config.py:55` | `""` | Password or app password for SMTP authentication |
| 16 | `SMTP_FROM` | `backend/app/core/config.py:56` | `""` | Custom From address for SMTP messages |
| 17 | `SMTP_USE_TLS` | `backend/app/core/config.py:57` | `"true"` | Enable STARTTLS encryption for SMTP connections |
| 18 | `AUTH_DEV_EXPOSE_OTP` | `backend/app/core/config.py:58` | `"true"` | Return generated OTP in JSON response during dev onboarding |
| 19 | `SKIP_ONBOARDING_EMAIL` | `backend/app/core/config.py:60` | `"true"` | Bypass outbound email dispatch when creating new master clients |
| 20 | `DEFAULT_ORG_ID` | `backend/app/core/config.py:63` | `""` | Default fallback organization identifier |
| 21 | `DEFAULT_ORG_NAME` | `backend/app/core/config.py:64` | `""` | Default fallback organization display name |
| 22 | `RECORDING_STORAGE_TYPE` | `backend/app/core/config.py:67` | `"simulated_s3"` | Storage backend for audio recordings (`simulated_s3` or cloud) |
| 23 | `FIREBASE_PROJECT_ID` | `backend/app/core/config.py:71` | `"voice-agent-16078"` | Google Cloud / Firebase project identifier |
| 24 | `FIREBASE_CREDENTIALS_PATH` | `backend/app/core/config.py:72` | `"serviceAccountKey.json"` | Relative path to Google service account private key file |
| 25 | `FIREBASE_STORAGE_BUCKET` | `backend/app/core/config.py:73` | `"voice-agent-16078.appspot.com"` | Cloud Storage bucket name for audio and documents |
| 26 | `USE_FIREBASE_DB` | `backend/app/core/config.py:74` | `"true"` | Toggle for synchronizing data to Cloud Firestore |
| 27 | `PLIVO_AUTH_ID` | `backend/app/core/config.py:77` | `""` | Plivo Telephony Account Auth ID |
| 28 | `PLIVO_AUTH_TOKEN` | `backend/app/core/config.py:78` | `""` | Plivo Telephony Auth Token |
| 29 | `PLIVO_PHONE_NUMBER` | `backend/app/core/config.py:79` | `"+918045689000"` | Outbound caller ID number for Plivo PSTN calls |
| 30 | `TELEPHONY_WEBHOOK_SECRET` | `backend/app/core/config.py:81` | `""` | HMAC-SHA256 secret for verifying incoming carrier webhooks |
| 31 | `SARVAM_API_KEY` | `backend/app/core/config.py:84` | `""` | Sarvam AI subscription key for Telugu speech models |
| 32 | `SARVAM_TTS_MODEL` | `backend/app/core/config.py:85` | `"bulbul:v2"` | Sarvam Bulbul Text-to-Speech model version |
| 33 | `SARVAM_STT_MODEL` | `backend/app/core/config.py:86` | `"saaras:v2"` | Sarvam Saaras Speech-to-Text model version |
| 34 | `SARVAM_DEFAULT_VOICE` | `backend/app/core/config.py:87` | `"pavithra"` | Default Telugu TTS speaker voice name |
| 35 | `LIVEKIT_URL` | `backend/app/core/config.py:90` | `"wss://livekit.agent.io"` | LiveKit WebSocket media server URL |
| 36 | `LIVEKIT_API_KEY` | `backend/app/core/config.py:91` | `"devkey"` | LiveKit developer API access key |
| 37 | `LIVEKIT_API_SECRET` | `backend/app/core/config.py:92` | `"secret"` | LiveKit developer API access secret |
| 38 | `WHATSAPP_PHONE_NUMBER_ID` | `backend/app/core/config.py:95` | `""` | Meta WhatsApp Cloud API registered Phone Number ID |
| 39 | `WHATSAPP_ACCESS_TOKEN` | `backend/app/core/config.py:96` | `""` | System User Permanent Access Token for Meta Graph API |
| 40 | `WHATSAPP_WEBHOOK_VERIFY_TOKEN` | `backend/app/core/config.py:97` | `"kn_wa_verify"` | Verification token for incoming Meta WhatsApp webhooks |
| 41 | `SMS_PROVIDER` | `backend/app/core/config.py:100` | `"MSG91"` | Primary Indian SMS provider gateway (`MSG91` or `TWILIO`) |
| 42 | `MSG91_AUTH_KEY` | `backend/app/core/config.py:101` | `""` | Authentication key for MSG91 REST API |
| 43 | `MSG91_SENDER_ID` | `backend/app/core/config.py:102` | `"KARNIP"` | 6-character TRAI DLT approved Header / Sender ID |
| 44 | `MSG91_DLT_TEMPLATE_ID` | `backend/app/core/config.py:103` | `""` | TRAI DLT approved Telugu/English template ID |
| 45 | `TWILIO_ACCOUNT_SID` | `backend/app/core/config.py:104` | `""` | Twilio Account SID for international SMS |
| 46 | `TWILIO_AUTH_TOKEN` | `backend/app/core/config.py:105` | `""` | Twilio Auth Token |
| 47 | `TWILIO_FROM_NUMBER` | `backend/app/core/config.py:106` | `""` | Twilio registered phone number |
| 48 | `FIREBASE_SERVICE_ACCOUNT_JSON` | `backend/app/core/firebase.py:44` | `None` | Inlined JSON string for Firebase credentials |
| 49 | `CLIENT_CRM_WEBHOOK_URL` | `backend/app/services/crm_sync_service.py:18` | `""` | Fallback HTTP URL for external CRM sync dispatch |
| 50 | `ADMIN_BOOTSTRAP_EMAIL` | `backend/app/services/admin_bootstrap.py:15` | `None` | Initial Super Admin login email address |
| 51 | `ADMIN_BOOTSTRAP_PASSWORD` | `backend/app/services/admin_bootstrap.py:18` | `"Harsha@3283"` | Initial Super Admin login password |
| 52 | `ADMIN_BOOTSTRAP_NAME` | `backend/app/services/admin_bootstrap.py:19` | `"Harsha Vardhan"` | Initial Super Admin display name |
| 53 | `WHATSAPP_GRAPH_VERSION` | `backend/app/services/whatsapp_service.py:15` | `"v19.0"` | Meta Graph API endpoint version |
| 54 | `VITE_FIREBASE_API_KEY` | `frontend/src/services/firebase.ts:19` | `"AIzaSyA_VOICE_AGENT_16078"` | Firebase Web API key for frontend Firestore connection |
| 55 | `VITE_FIREBASE_AUTH_DOMAIN` | `frontend/src/services/firebase.ts:20` | `"voice-agent-16078.firebaseapp.com"` | Firebase Auth domain for frontend |
| 56 | `VITE_FIREBASE_PROJECT_ID` | `frontend/src/services/firebase.ts:21` | `"voice-agent-16078"` | Google Cloud project ID for Web SDK |
| 57 | `VITE_FIREBASE_STORAGE_BUCKET`| `frontend/src/services/firebase.ts:22` | `"voice-agent-16078.appspot.com"` | Cloud Storage bucket for frontend file operations |
| 58 | `VITE_FIREBASE_MESSAGING_SENDER_ID`| `frontend/src/services/firebase.ts:23` | `"160780000000"` | Cloud Messaging sender identifier |
| 59 | `VITE_FIREBASE_APP_ID` | `frontend/src/services/firebase.ts:24` | `"1:160780000000:web:voiceagent16078"` | Firebase Web App client ID |

---

## 5. Third-Party Services Called by Code (R2.5)

| Service Category | Service Provider | Implementation File | Python / NPM Library | Real vs Simulated Behavior |
| :--- | :--- | :--- | :--- | :--- |
| **Telephony** | Plivo | `backend/app/services/plivo_service.py:19-65` | `httpx` | **Simulated fallback**: returns `mode: simulated` with synthetic call UUID unless `PLIVO_AUTH_ID` is set (`plivo_service.py:34-44`). |
| **Voice AI / STT / TTS** | Sarvam AI | `backend/app/services/sarvam_service.py:21-65` | `httpx` | **Simulated fallback**: generates static 7-turn Telugu script (`sarvam_service.py:134-197`) unless `SARVAM_API_KEY` is provided. |
| **Realtime WebRTC** | LiveKit | `backend/app/services/livekit_service.py:18-49` | Built-in Python `os.urandom` | **100% Simulated Stub**: no actual LiveKit SDK; returns synthetic tokens (`token_sim = lk_token_...`) and fake 18ms latency. |
| **Database & Sync** | Google Cloud Firestore | `backend/app/core/firebase.py:6-73`, `frontend/src/services/firebase.ts:1-25` | `firebase-admin` (Python), `firebase/firestore` (JS) | **Real SDK implementation**: connects to GCP Firestore project `voice-agent-16078` if credentials exist; otherwise degrades gracefully. |
| **Messaging / WhatsApp** | Meta WhatsApp Cloud API | `backend/app/services/whatsapp_service.py:99-170` | `httpx` | **Real HTTP calls**: sends POST requests to `https://graph.facebook.com/v19.0/{id}/messages` with template, document, and text payloads. |
| **Messaging / SMS** | MSG91 | `backend/app/services/sms_service.py:87-140` | `httpx` | **Real HTTP calls**: dispatches DLT-compliant SMS via `https://control.msg91.com/api/v5/flow/`. |
| **Messaging / SMS** | Twilio | `backend/app/services/sms_service.py:142-185` | `httpx` | **Real HTTP calls**: dispatches international SMS via `https://api.twilio.com/2010-04-01/`. |
| **Transactional Email** | Resend | `backend/app/services/email_service.py:96-145` | `httpx` | **Real HTTP calls**: dispatches HTML onboarding emails via `https://api.resend.com/emails`. |
| **Fallback Email** | SMTP (e.g. Gmail) | `backend/app/services/email_service.py:147-185` | Python standard library `smtplib`, `email` | **Real network protocol**: connects over standard TLS SMTP port 587. |
| **External CRM Sync** | Webhook Dispatcher | `backend/app/services/crm_sync_service.py:20-76` | `httpx` | **Real HTTP calls**: POSTs `voice_lead.converted` payload to custom CRM endpoint. |
