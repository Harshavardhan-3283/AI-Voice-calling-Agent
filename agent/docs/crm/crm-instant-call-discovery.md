# CRM instant-call discovery

Verified 2026-10-23 against the checked-out `agent-repo` CRM.

## Location and request path

- The Instant Call screen is [InstantDialerPage.tsx](/Users/gagangreeshma/Developer/VOICE_AGENT/agent-repo/frontend/src/pages/InstantDialerPage.tsx:70). Its manual submit builds the request at lines 410–467.
- The frontend client posts JSON to `POST /api/v1/leads/instant-call` in [api.ts](/Users/gagangreeshma/Developer/VOICE_AGENT/agent-repo/frontend/src/services/api.ts:283).
- The backend route and request model are in [leads.py](/Users/gagangreeshma/Developer/VOICE_AGENT/agent-repo/backend/app/api/v1/leads.py:179). JWT organization scoping comes from `require_client_org_id`; a body organization id for another tenant is rejected.
- Call details and recordings are already organization-scoped in [calls.py](/Users/gagangreeshma/Developer/VOICE_AGENT/agent-repo/backend/app/api/v1/calls.py:82).

## Existing simulation

With the new feature flag off, the route remains on the existing `LeadOrchestrator.execute_instant_lead_call` path. It creates a CRM lead/call, uses the CRM's Plivo/LiveKit/Sarvam service abstractions, generates a scripted Telugu dialogue, persists messages, a simulated recording and call intelligence, and may create an appointment. See [lead_orchestrator.py](/Users/gagangreeshma/Developer/VOICE_AGENT/agent-repo/backend/app/services/lead_orchestrator.py:70).

The older external integration is `/crm/v1`, controlled by `VOICE_PLATFORM_URL` and `VOICE_PLATFORM_TOKEN` in [voice_platform_service.py](/Users/gagangreeshma/Developer/VOICE_AGENT/agent-repo/backend/app/services/voice_platform_service.py:1). It is retained separately for compatibility.

## CRM data used

The route reads/writes `leads`, `call_sessions`, `conversation_messages`, `call_recordings`, `call_outcome_intelligence`, and `appointments`; models are in [models.py](/Users/gagangreeshma/Developer/VOICE_AGENT/agent-repo/backend/app/models/models.py:74). The CRM's SQLite evolution mechanism is [schema_migrate.py](/Users/gagangreeshma/Developer/VOICE_AGENT/agent-repo/backend/app/core/schema_migrate.py:1), not Alembic.

## New `/service` path

When `VOICE_PLATFORM_ENABLED=true`, the backend validates consent and an Indian mobile, creates its own queued `call_sessions` row, and makes a signed server-to-server request to the voice platform. It stores only the voice call id and a final snapshot; detail reads merge turns while a call is live, and recording bytes are proxied after local organization authorization. The browser never receives the service key or voice URL.

## Security observations

- Client routes use the JWT organization at [deps.py](/Users/gagangreeshma/Developer/VOICE_AGENT/agent-repo/backend/app/core/deps.py:91); the call route filters by that same organization.
- `config.py` has development fallback credential-like settings at [config.py](/Users/gagangreeshma/Developer/VOICE_AGENT/agent-repo/backend/app/core/config.py:125), [config.py](/Users/gagangreeshma/Developer/VOICE_AGENT/agent-repo/backend/app/core/config.py:126), and [config.py](/Users/gagangreeshma/Developer/VOICE_AGENT/agent-repo/backend/app/core/config.py:131). Values intentionally omitted.
- UNVERIFIED: Firestore sync remains optional and has not been exercised in this change; this work runs with `USE_FIREBASE_DB=false`.
