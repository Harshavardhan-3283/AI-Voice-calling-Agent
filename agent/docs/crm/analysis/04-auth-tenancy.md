# 04 - Authentication & Tenancy Architecture

This document describes how user identity, sessions, password security, tenant isolation, and role-based access control (RBAC) are designed and implemented in `agent-repo`.

---

## 1. Authentication Mechanics & Token Lifecycle (R5.1)

### 1.1 Sign-in Workflows
The CRM maintains two completely independent user registries and login entry points:
1. **Client Portal Users** (`POST /api/v1/auth/login` - `backend/app/api/v1/auth.py:47-83`):
   - Authenticates against the `users` table.
   - Looks up user by email (`User.email == email` or case-insensitive `ilike`).
   - Verifies password against `password_hash`.
   - Rejects deactivated client accounts: if `organization.status == "DEACTIVATED"`, login succeeds but outbound operations are blocked (`deps.py:50-52`).
   - Issues a Client JWT with payload claims: `sub` (user_id), `email`, `organization_id`, `role`, `must_change_password`, `exp` (`auth_service.py:74-83`).
2. **Company Super Admin Users** (`POST /api/v1/auth/admin/login` - `backend/app/api/v1/auth.py:190-222`):
   - Authenticates against the `admin_users` table.
   - Verifies password against `password_hash`.
   - Issues an Admin JWT with payload claims: `sub` (admin_id), `email`, `role`, `type: "admin_access"`, `exp` (`auth_service.py:97-106`).
   - Cross-portal boundary check: Admin tokens are explicitly forbidden from accessing client endpoints (`deps.py:36-40`), and client tokens are forbidden from accessing admin endpoints (`deps.py:86-90`).

### 1.2 Password Hashing Specification
- **Implementation**: `backend/app/services/auth_service.py:32-60`
- **Algorithm**: `PBKDF2-HMAC-SHA256`
- **Work Factor / Iterations**: `120,000` iterations (`_PBKDF2_ITERATIONS = 120_000`)
- **Salt Generation**: 16-byte cryptographically secure pseudorandom hex string (`secrets.token_hex(16)`)
- **Storage Format**: `pbkdf2_sha256${iterations}${salt}${hex_digest}`
- **Constant-Time Verification**: Uses Python's `hmac.compare_digest(digest, expected)` to mitigate timing attacks (`auth_service.py:57`).

### 1.3 Token Verification & Lifespan
- **Library**: `PyJWT 2.8.0` (`backend/requirements.txt:10`)
- **Signing Algorithm**: Symmetric `HS256` using `settings.SECRET_KEY` (`auth_service.py:82`)
- **Default Lifespan**: **7 days** (`ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7 = 10080 minutes`) (`config.py:33`).
- **Session Revocation**: **ABSENT**. Tokens are stateless JWTs without a database blacklist, token versioning, or Redis revocation check. If a user or admin account is compromised, issued tokens remain valid for up to 7 days unless the global `SECRET_KEY` is rotated.

---

## 2. Multi-Tenancy & Data Isolation Model (R5.2)

### 2.1 Tenancy Architecture
The CRM implements **Logical Multi-Tenancy via Column-Level Filtering (Shared Schema, Shared Database)**.
- Every tenant is represented as a row in the `organizations` table (`models.py:18-54`).
- Tenant-scoped records (`leads`, `call_sessions`, `appointments`, `applications`, `call_jobs`, `invoices`, `agent_configs`, `follow_up_messages`, `follow_up_settings`) contain an `organization_id` column referencing `organizations.id`.
- There are no separate database schemas (Postgres schemas) or separate database instances per tenant.

### 2.2 How Isolation is Applied in Code
In the client portal API, tenant isolation is enforced by the FastAPI dependency `require_client_org_id` (`backend/app/core/deps.py:105-123`):
```python
def require_client_org_id(current_user: User = Depends(get_current_user), organization_id: Optional[str] = Query(None)) -> str:
    token_org = current_user.organization_id
    if organization_id and organization_id not in ("ALL", "", token_org):
        raise HTTPException(status_code=403, detail="Cannot access another client's organization data")
    return token_org
```
The caller's authenticated `organization_id` is extracted directly from the verified JWT claims (`current_user.organization_id`) and injected into the route handler, which adds `.filter(Model.organization_id == org_id)`.

### 2.3 Unfiltered Query Vulnerabilities (Data Leaks)
While client list routes filter by `organization_id`, several detail queries do **not** verify tenant ownership, creating cross-tenant IDOR (Insecure Direct Object Reference) vulnerabilities:

| # | Unfiltered Query Location | Code Finding | Risk / Impact |
| :-: | :--- | :--- | :--- |
| 1 | `backend/app/api/v1/leads.py:105` | `db.query(Lead).filter(Lead.id == lead_id).first()` | **Critical**: Any user can retrieve the full chronological timeline, transcripts, and intelligence of any lead across any organization by guessing or passing their `lead_id`. |
| 2 | `backend/app/api/v1/applications.py:72` | `db.query(Application).filter(Application.id == app_id).first()` | **High**: Any client can view another tenant's website application submission details. |
| 3 | `backend/app/api/v1/appointments.py:104` | `db.query(Appointment).filter(Appointment.id == appointment_id).first()` | **High**: Read access to another client's booked appointment without `organization_id` check. |
| 4 | `backend/app/api/v1/appointments.py:135` | `db.query(Appointment).filter(Appointment.id == apt_id).first()` | **Critical**: Any tenant can update, reschedule, or cancel another tenant's appointment. |
| 5 | `backend/app/api/v1/calls.py:68` | `db.query(CallSession).filter(CallSession.id == call_id).first()` | `calls.py:71-72` checks `call.organization_id != org_id`, but does it in memory after querying the database. |
| 6 | `backend/app/api/v1/storage.py:59` | `db.query(CallSession).filter(CallSession.id == recording.call_session_id).first()` | Relies purely on HMAC recording token; no tenant check on the caller session. |

---

## 3. Role-Based Access Control (RBAC) (R5.3)

The CRM defines two tiers of roles:

### 3.1 Client Organization Roles (`User.role` - `models.py:63`)
| Role | Intended Permissions | Enforced in Code | Evidence |
| :--- | :--- | :---: | :--- |
| `ADMIN` | Full control over organization leads, calls, appointments, agent settings, and API keys. | **Partial** | Default role (`models.py:63`). Can change settings and trigger outbound calls. |
| `MANAGER` | View all calls, leads, analytics, and manage appointments. | **No** | Recognized as valid string, but no `@require_role("ADMIN")` checks exist on write routes. |
| `OPERATOR` | Execute manual instant dial calls, view active calls, and update appointment notes. | **No** | Treated identically to `ADMIN` on all client API routes. |
| `VIEWER` | Read-only access to dashboard charts, call logs, and appointment records. | **No** | Can execute write routes (e.g. `POST /api/v1/leads/instant-call`) if they hold a valid JWT. |

### 3.2 Company Super Admin Roles (`AdminUser.role` - `models.py:334`)
| Role | Intended Permissions | Enforced in Code | Evidence |
| :--- | :--- | :---: | :--- |
| `SUPER_ADMIN` | Master control across all tenant organizations, rate sheets, invoices, admin user creation, and database backups. | **Yes** | Can create clients, alter finance rates, and access company overview (`company.py:2090-2130`). |
| `ADMIN` | General platform management, client profile edits, and training room prompt overrides. | **Partial** | Router dependency checks `type == "admin_access"` (`deps.py:86`), but does not restrict specific admin sub-routes. |
| `FINANCE_ADMIN` | Invoice generation, payment periods, and rate plan management. | **No** | Defined in model comments (`models.py:334`) and dashboard UI (`company.py:2063`), but backend routes do not enforce fine-grained role checks. |
| `OPERATIONS_ADMIN` | Carrier integrations, queue worker status, and audit log inspection. | **No** | Defined in model comments, but not segregated at the API level. |
