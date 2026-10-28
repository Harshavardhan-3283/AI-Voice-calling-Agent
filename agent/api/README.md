# Voice Agent API

Node.js + Express + TypeScript backend service for lead intake, dialer queue orchestration, compliance verification, and telephony webhooks.

## Database Migrations & Seeding

Postgres (Docker) runs on port **5434** to avoid port collisions with any local PostgreSQL instances.

- `npm run migrate` - Apply all pending database migrations (`api/migrations`)
- `npm run migrate:down` - Roll back the latest migration
- `npm run seed` - Seed the demo tenant ("Aparna Enterprises Hyderabad") and demo voice agent ("Maya - Telugu Real Estate Advisor")

## Scripts

- `npm run dev` - Start development server with live reload via nodemon and tsx
- `npm run worker` - Start BullMQ outbound dialer worker (`src/dialer/worker.ts`)
- `npm run build` - Compile TypeScript to `dist/`
- `npm start` - Run compiled server from `dist/`
- `npm test` - Run test suite with Vitest against isolated `TEST_DATABASE_URL`
- `npm run lint` - Lint source code with ESLint

## BullMQ Outbound Dialer & Compliance Gate

1. **Intake to Queue & Job ID Rules**:
   - Webhooks (`POST /webhooks/leads`) and CSV uploads (`POST /leads/upload`) create leads with consent logs and enqueue an immediate `dial-lead` job in BullMQ (target call start: < 30 seconds).
   - **First dial**: Uses `lead.id` as the BullMQ job ID to guarantee idempotency and prevent duplicate dialing.
   - **Retries & Reschedules**: Always use unique job IDs (`<leadId>:attempt-<n>:<timestamp>`, `<leadId>:retry-concurrency:<timestamp>`, `<leadId>:resched:<timestamp>`), preventing BullMQ from silently dropping jobs via job ID deduplication.
2. **Pre-Dial Gate Checks (in strict evaluation order)**:
   - **Check 1 (Dev Allowlist)**: When `NODE_ENV !== "production"`, numbers not on `DIAL_ALLOWLIST` are blocked (`dial_gate_blocked`).
   - **Check 2 (DNC Re-check)**: Re-evaluates `dnc_numbers` at dial time in case the customer registered after intake (`dial_gate_blocked`).
   - **Check 3 (Calling Hours Window)**: Verifies current time in `Asia/Kolkata` is within `09:00 - 21:00`. If outside, the job is rescheduled to the next window start.
   - **Check 4 (Attempt Limit & Increment)**: If `attempts >= 3`, the lead is marked `exhausted` (`dial_gate_exhausted`). `leads.attempts` is strictly incremented when a dial is **started** (not on failure callback), preventing lost callbacks from causing endless redials.
   - **Check 5 (Concurrency Cap)**: Active calls (`queued`, `ringing`, `answered`) are counted toward `MAX_CONCURRENT_CALLS`. If full, re-queues to retry in 10 seconds.
3. **Status Vocabulary**:
   - Single canonical vocabulary across DB, gate, providers, and webhooks: `queued`, `ringing`, `answered`, `completed`, `no-answer`, `busy`, `failed`.
   - Active calls for concurrency gating = `queued`, `ringing`, `answered` (with `in-progress` eliminated and mapped to `answered`).
4. **Stuck-Call Sweeper**:
   - BullMQ repeatable job (`sweep-stuck-calls`) running every 60 seconds.
   - Marks calls as `failed` with reason `stale` if queued or ringing for > 2 minutes, or answered for > 15 minutes.
   - Logs an audit event to `call_events` (`call_stale_swept`).
5. **Speed-to-Lead Metric**:
   - On dial start, computes the exact elapsed seconds between `lead.created_at` and `dial_initiated` timestamp.
   - Recorded in `call_events` under `dial_initiated` with `speed_to_lead_seconds` and `speed_to_lead_ms` to prove the 30-second target.

## Endpoints

| Method | Endpoint | Description | Auth / Headers |
|---|---|---|---|
| `GET` | `/health` | Health check with live pings to Postgres & Redis | None |
| `POST` | `/webhooks/leads` | Create lead, log consent, enqueue dial job (DNC & 24h duplicate check) | `x-api-key: <API_KEY>` |
| `POST` | `/leads/upload` | Bulk upload leads via CSV (`name, phone, project, consent_source`) | `x-api-key: <API_KEY>` |
| `POST` | `/webhooks/telephony/status` | Idempotent telephony status callback from provider | `x-telephony-secret: <SECRET>` |
| `GET` | `/calls` | List calls with pagination (`page`, `limit`, `status`, `outcome`) | None |
| `GET` | `/calls/:id` | Fetch single call details with chronological events | None |
| `POST` | `/internal/calls/:id/events` | Log call events (turn latency, speech start/end) | `x-internal-token: <TOKEN>` |
| `POST` | `/internal/calls/:id/outcome` | Update call outcome, duration, costs, and transcripts | `x-internal-token: <TOKEN>` |
| `POST` | `/dnc` | Register phone number into Do Not Call list | `x-api-key: <API_KEY>` |
| `GET` | `/dnc` | List all Do Not Call registered numbers | `x-api-key: <API_KEY>` |
