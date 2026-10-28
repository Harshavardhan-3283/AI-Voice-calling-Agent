# Lead Intake, API Keys & Security Discovery

## 1. Existing API Key Implementation

- **Location:** `agent-repo/backend/app/models/models.py:24` and `agent-repo/backend/app/api/v1/applications.py:87-175`.
- **Storage:** Stored as a single plain text string in `organizations.api_key` (format `kn_live_{32 hex}`).
- **Key Types:** Only a single server key per organization. No distinction between secret keys and browser publishable keys.
- **Origins & Scopes:** No origin allowlist, no scopes, no expiry, no rotation grace period.
- **Verification:** Plain equality check `Organization.api_key == effective_api_key` (`applications.py:280`), vulnerable to timing attacks.
- **Frontend Display:** `agent-repo/frontend/src/pages/ApiKeyPage.tsx:1-120` displays the full unmasked key stored in the database.

---

## 2. Public Routes

Existing endpoints accessible without user JWT:
1. `POST /api/v1/applications/submit` (`agent-repo/backend/app/api/v1/applications.py:247`): Accepts `X-API-Key` header or `api_key` in payload.
2. `POST /api/v1/applications/webhook` (`agent-repo/backend/app/api/v1/applications.py:410`): Accepts `X-API-Key` header.
3. `POST /api/v1/webhooks/telephony` (`agent-repo/backend/app/api/v1/webhooks.py:16`): Validates optional `X-Telephony-Signature`.
4. `GET /api/v1/storage/recordings/{recording_id}/stream` (`agent-repo/backend/app/api/v1/storage.py:59`): Validates signed HMAC token query parameter.
5. `GET /api/v1/storage/recordings/{recording_id}/download` (`agent-repo/backend/app/api/v1/storage.py:79`): Validates signed HMAC token query parameter.

---

## 3. Lead Model Fields

- **Model:** `Lead` (`agent-repo/backend/app/models/models.py:76-95`).
- **Columns:**
  - `id`: `String(64)` primary key UUID
  - `organization_id`: `String(64)` foreign key to `organizations.id`
  - `name`: `String(255)`
  - `phone`: `String(32)`
  - `email`: `String(255)`
  - `company`: `String(255)`
  - `requirement`: `String(512)`
  - `source`: `String(64)` (default "Website Form")
  - `status`: `String(64)` (default "NEW")
  - `custom_fields`: `JSON` (default dict)
  - `created_at`: `DateTime`
  - `updated_at`: `DateTime`
- **Missing Columns for R3/R4:**
  - `consent_record`: structured consent metadata (consent text, SHA-256 hash, hashed IP, user agent, origin, timestamp).
  - `call_status`: state tracking for automatic calling (`pending_dispatch`, `queued`, `scheduled`, `calling`, `completed`, `skipped`, `failed`, `dispatch_failed`).
  - `dispatch_attempts`: retry counter for voice platform connectivity.
  - `last_dispatched_at`: timestamp of dispatch to voice platform.
  - `speed_to_lead_seconds`: time elapsed between form intake and provider dial request.
  - `crm_project_id`: linked real-estate project from Prompt 27.

---

## 4. Consent Fields

- **Current State:** The database has no dedicated consent columns.
- **Intake Validation:** `InstantCallPayload` in `leads.py:240` previously checked an ephemeral `consent_to_call: bool = True` field in request validation, but never persisted consent proof, consent text hash, or client IP/user-agent context.
- **Voice Platform State:** `consent_logs` table (`api/migrations/1700000000005_consent_logs.js`) exists with columns `id`, `lead_id`, `source`, `consent_text`, `ip_address`, `user_agent`, `created_at`.

---

## 5. Lead Dispatch to Dialer Today

1. **Instant Calling Route:** `POST /api/v1/leads/instant-call` (`leads.py:322`).
2. **Normalisation:** `_normalise_indian_mobile` (`leads.py:208`) validates 10 digits starting with 6–9.
3. **Dispatch:** `_trigger_voice_service_call` (`leads.py:215`) calls `voice_service_client.dial_lead()` (`voice_service_client.py:68`) hitting `POST /service/leads/instant-call` with headers `X-Service-Key` and `X-Crm-Org-Id`.
4. **Voice Platform Gate:**
   - Evaluates `gate.checkLead(lead, "outbound")` (`api/src/dialer/gate.ts`).
   - Checks: Calling window (09:00 to 21:00 IST), DNC list, Dev allowlist (`DIAL_ALLOWLIST`), tenant concurrency limit, and active business profile (`no_business_profile`).
   - If passed, enqueues BullMQ job on `dialQueue` (`api/src/dialer/queue.ts`).

---

## 6. Hard-coded Secrets and Fallback Locations (File:Line)

- `agent-repo/backend/app/core/config.py:25` (`_DEV_RANDOM_SECRET = secrets.token_urlsafe(48)`)
- `agent-repo/backend/app/core/config.py:27-30` (`LEAKED_DEFAULT_SHA256 = {...}`)
- `agent-repo/backend/app/core/config.py:51` (`SECRET_KEY = os.getenv("SECRET_KEY") or _DEV_RANDOM_SECRET`)
- `agent-repo/backend/app/core/config.py:113` (`PLIVO_PHONE_NUMBER = os.getenv("PLIVO_PHONE_NUMBER", "+918045689000")`)
- `agent-repo/backend/app/core/config.py:125-126` (`LIVEKIT_API_KEY = "devkey"`, `LIVEKIT_API_SECRET = "secret"`)
- `agent-repo/backend/app/core/config.py:131` (`WHATSAPP_WEBHOOK_VERIFY_TOKEN = "kn_wa_verify"`)
- `agent-repo/backend/app/core/config.py:136` (`MSG91_SENDER_ID = "KARNIP"`)
- `agent-repo/backend/app/core/config.py:164-167` (Only checks `APP_ENV == "production"`; fails to check non-development environments like `staging` or `test`)
- `agent-repo/backend/app/services/admin_bootstrap.py:14, 16` (`_PRIMARY_ADMIN_ID`, `_PRIMARY_ADMIN_EMAIL`)
- `agent-repo/backend/app/services/admin_bootstrap.py:19` (`_PRIMARY_ADMIN_PASSWORD = os.getenv("ADMIN_BOOTSTRAP_PASSWORD", "").strip()`)
