# CRM Instant Call with the voice platform

```mermaid
sequenceDiagram
  participant U as CRM user/browser
  participant C as CRM backend
  participant V as Voice platform /service
  participant P as Fake/telephony provider
  U->>C: POST instant-call (JWT, consent)
  C->>C: Create CRM queued call
  C->>V: POST instant-calls (service key + CRM org)
  V->>V: DNC, allowlist, hours, concurrency gates
  V->>P: Start call after gates pass
  C-->>U: CRM call id
  U->>C: Poll call detail
  C->>V: GET call detail while active
  V-->>C: status and transcript turns
  V-->>C: final status, recording metadata, summary
  C->>C: Save final snapshot and transcript
  U->>C: GET recording with Range
  C->>V: Authenticated recording proxy
  V-->>C: audio bytes
  C-->>U: audio bytes
```

## Configuration

Set these only in the CRM backend environment: `VOICE_PLATFORM_ENABLED=true`, `VOICE_API_URL=http://127.0.0.1:3000`, `VOICE_SERVICE_KEY`, `VOICE_ORG_ID`, and optionally `VOICE_TIMEOUT_SECONDS=8`. The CRM reads `VOICE_SERVICE_KEY` from its backend process environment in `app/core/config.py`; it must never appear in frontend environment files.

On the voice platform set `VOICE_SERVICE_KEY`, configure the CRM-org-to-tenant link, and (for recordings) use `RECORD_CALLS=true`, `RECORDINGS_DIR`, `RECORDING_FORMAT`, and `RECORDING_RETENTION_DAYS`.

## Local operation

Start PostgreSQL and Redis: `docker compose -f infra/docker-compose.yml up -d`.

Start the voice platform with `scripts/run-local.sh`. Start the CRM backend from `agent-repo/backend` with `USE_FIREBASE_DB=false .venv/bin/python run.py`; start the CRM frontend from `agent-repo/frontend` with `npm run dev`.

## Owner real-call checklist

Do not use this checklist until the owner has opened both public tunnels and configured Vobiz (`TELEPHONY_PROVIDER=vobiz_stream`). Set `VOICE_PLATFORM_ENABLED=true` in the CRM backend and `RECORD_CALLS=true` in the voice platform. Log in to the CRM, use the allowlisted owner number, check consent, place the call, answer it, and verify queued/ringing/in-progress/completed status, both transcript speakers, the booking/outcome, and the stereo recording. Check only redacted application logs for the CRM call id and voice call id.

## Privacy and limits

Recordings are playable only through a CRM-authorized proxy and are governed by the voice platform retention setting. The voice greeting must announce recording before audio is retained. **NEEDS NATIVE REVIEW:** `ఈ కాల్ నాణ్యత కోసం రికార్డ్ చేయబడుతుంది అండి.`

The real-call procedure and live CRM UI are not run by this backend change; use fakes for automated tests. Firestore sync is intentionally off for local operation.
