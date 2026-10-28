# 08 - Quality, Security & Compliance Risk Assessment

This document evaluates the software quality, security posture, data protection compliance, and architectural risks in `agent-repo`.

---

## 1. Quality & Security Ratings (R9)

| Evaluation Area | Rating | Evidence & Justification |
| :--- | :---: | :--- |
| **1. Tests** | **ACCEPTABLE** | Backend contains 18 test functions across 4 files (`test_api.py`, `test_admin_api.py`, `test_queue_billing.py`, `test_security_isolation.py`). Tests run offline using Starlette `TestClient` and SQLite. However, Frontend test suite is **ABSENT** (0 tests). |
| **2. Type Safety & Linting** | **ACCEPTABLE** | Frontend enforces TypeScript `strict: true` (`tsconfig.app.json:6`) and uses Oxlint (`package.json:29`). Backend uses Pydantic schemas in `schemas.py`, but has no mypy, flake8, or ruff configuration. |
| **3. Error Handling & Logging** | **WEAK** | Uncaught exceptions log via `logger.warning`/`logger.exception`. However, personal data is logged in plaintext: caller phone numbers (`plivo_service.py:35`), lead names (`crm_sync_service.py:77`), and customer emails (`email_service.py:138,175`). |
| **4. Write Route Input Validation** | **WEAK** | Out of 45 write routes (POST, PUT, PATCH, DELETE), **24 are validated** via Pydantic or file upload models, while **21 are unvalidated** (accepting raw dicts or untyped JSON) (`03-api-inventory.csv`). |
| **5. Write Route Authorisation** | **ACCEPTABLE** | 37 Company Admin routes enforce `get_current_admin` (`company.py:23`). Client write routes enforce `require_client_org_id` or API keys. However, individual appointment updates (`appointments.py:135`) fail to verify tenant ownership. |
| **6. Security Controls & Hardening** | **WEAK** | Rate limiting is **ABSENT**; CSRF protection is **ABSENT**; security headers (HSTS, CSP) are **ABSENT**; session tokens have an excessive 7-day lifespan with no revocation mechanism (`config.py:33`). |
| **7. Performance & Query Scalability**| **WEAK** | N+1 queries exist inside loops (e.g. `claim_next_jobs` queries `Organization` for every candidate job: `call_queue_service.py:144`); several listing routes lack pagination (`agent.py:70`, `campaigns.py:22`). |
| **8. DPDP Act Privacy Compliance** | **WEAK** | Consent is stored as arbitrary JSON flags without tamper-evident audit logs (`lead_orchestrator.py:134-137`); right to erasure, data retention policies, and data export endpoints are **ABSENT**. |
| **9. Dependency Health** | **GOOD** | Lean dependency tree: 10 backend packages (`requirements.txt`), 16 frontend dependencies (`package.json`). All major libraries (FastAPI, SQLAlchemy, React 19, Tailwind) are modern and actively maintained. |
| **10. Documentation Accuracy** | **ACCEPTABLE** | `README.md` provides an impressive overview of portal architecture and telemetry philosophy, but describes Plivo, LiveKit, and Sarvam as active production services when they are largely simulated stubs. |

---

## 2. Top 10 Most Serious Findings (R9)

### 1. Cross-Tenant IDOR on Lead Timelines (Severity: CRITICAL)
- **Evidence**: `backend/app/api/v1/leads.py:105`
  ```python
  lead = db.query(Lead).filter(Lead.id == lead_id).first()
  ```
- **Finding**: Route `GET /api/v1/leads/{lead_id}/timeline` does not filter by `organization_id` or verify user ownership. Any authenticated user can read full call recordings, transcripts, intelligence summaries, and personal data of another builder's leads by guessing or enumerating the `lead_id`.
- **Fix in one sentence**: Add `Lead.organization_id == org_id` to the filter query and inject `org_id: str = Depends(require_client_org_id)`.

### 2. Cross-Tenant Appointment Modification & Deletion (Severity: CRITICAL)
- **Evidence**: `backend/app/api/v1/appointments.py:135`
  ```python
  apt = db.query(Appointment).filter(Appointment.id == apt_id).first()
  ```
- **Finding**: Route `PUT /api/v1/appointments/{apt_id}` fetches and modifies appointments without scoping the query to the authenticated client's `organization_id`. A tenant can modify, reschedule, or cancel another builder's site visits.
- **Fix in one sentence**: Scope the lookup with `Appointment.organization_id == org_id` and return HTTP 404 if not found.

### 3. Hardcoded Default JWT Secret & Admin Password (Severity: HIGH)
- **Evidence**: `backend/app/core/config.py:32`, `backend/app/services/admin_bootstrap.py:18`
- **Finding**: If `SECRET_KEY` or `ADMIN_BOOTSTRAP_PASSWORD` are not explicitly defined in the environment, the backend falls back to predictable hardcoded literals (`super-secret-telephony-ai-key-2026-telugu-voice` and `Harsha@3283`).
- **Fix in one sentence**: Enforce mandatory environment variables on startup in production, raising an immediate error if defaults are detected.

### 4. Plaintext PII Leakage in System Logs (Severity: HIGH)
- **Evidence**: `backend/app/services/plivo_service.py:35`, `backend/app/services/crm_sync_service.py:77`, `backend/app/services/email_service.py:138,175`
- **Finding**: Customer phone numbers, full names, and email addresses are printed directly into server logs in plaintext.
- **Fix in one sentence**: Apply phone and email masking helpers (e.g., `+91*****1234`) to all logging statements before output.

### 5. Excessive 7-Day JWT Token Expiry with No Revocation (Severity: MEDIUM)
- **Evidence**: `backend/app/core/config.py:33` (`ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7`)
- **Finding**: Tokens are valid for 7 days without a server-side revocation list or token blacklist. A compromised credential cannot be revoked without rotating the global secret.
- **Fix in one sentence**: Reduce access token expiry to 60 minutes, implement refresh tokens, and check a Redis revocation blacklist on sensitive routes.

### 6. LiveKit Media Server is a Simulated Stub (Severity: MEDIUM)
- **Evidence**: `backend/app/services/livekit_service.py:28-49`
- **Finding**: The CRM portal does not connect to LiveKit. It generates pseudo-random token strings with Python `os.urandom` and simulates latency, lacking WebRTC media handling.
- **Fix in one sentence**: Replace the stub with official LiveKit Server SDK calls pointing to the voice platform's LiveKit instance.

### 7. Hardcoded Dialogue Generator Replaces Real Speech Models (Severity: MEDIUM)
- **Evidence**: `backend/app/services/sarvam_service.py:134-197`
- **Finding**: The instant call flow does not stream audio through Sarvam AI or an LLM; it returns a static, hardcoded 7-turn Telugu conversation array.
- **Fix in one sentence**: Delegate voice orchestration entirely to the voice platform's LiveKit Python agent instead of synthesizing static dialog arrays in the CRM.

### 8. N+1 Database Queries Inside Queue Worker (Severity: MEDIUM)
- **Evidence**: `backend/app/services/call_queue_service.py:144`
- **Finding**: For each claimed call job candidate in `claim_next_jobs`, the worker executes `db.query(Organization).filter(...).first()`, issuing up to 200 separate SQL queries per loop tick.
- **Fix in one sentence**: Batch-load all required organizations in a single query using `Organization.id.in_(org_ids)`.

### 9. Absence of Rate Limiting on Public Submission Endpoints (Severity: MEDIUM)
- **Evidence**: `backend/app/api/v1/applications.py:255` (`POST /api/v1/applications/submit`)
- **Finding**: The public contact form endpoint has no IP rate limiting, allowing automated bot scripts to spam the database and trigger outbound telephony calls.
- **Fix in one sentence**: Implement a Redis-backed token bucket rate limiter (e.g., 5 submissions per IP per hour) on public form endpoints.

### 10. Complete Absence of Frontend Test Suites (Severity: LOW)
- **Evidence**: `frontend/package.json:6-12`
- **Finding**: The frontend codebase has 17,249 lines of TypeScript/React code with zero unit, integration, or end-to-end tests.
- **Fix in one sentence**: Configure Vitest and React Testing Library in `frontend/package.json` and add smoke tests for the primary dashboard drawers and authentication flows.
