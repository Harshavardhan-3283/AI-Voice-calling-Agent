# 14 - Open Questions & Strategic Decisions for the Owner

The following questions are ordered by architectural criticality and blocking priority. Answers from the owner are required before production deployment.

---

## 1. Legal Licensing & Author IP Permission (BLOCKING)
- **Question**: Has author Harshavardhan-3283 provided written assignment or an explicit software licence (e.g. MIT, Proprietary Commercial Assignment) for the codebase in `agent-repo`?
- **Why it matters**: `agent-repo` currently contains **no licence file** (`00-summary.md`). Under Indian copyright law, all rights are reserved by the original author. Commercial reuse without written agreement exposes the business to legal injunctions or IP disputes.

---

## 2. Long-Term Maintenance & Code Ownership (BLOCKING)
- **Question**: Who will maintain the Python FastAPI backend and React frontend of `agent-repo` following handover? Will the author remain involved as a contractor, or will our internal team take full ownership of both stacks?
- **Why it matters**: The combined platform spans two backend languages (TypeScript on Node.js and Python 3.11) and two database layers (PostgreSQL and Google Cloud Firestore). If our team of 1–3 engineers owns the entire platform, consolidating or standardizing deployment pipelines is essential to prevent operational burnout.

---

## 3. Database Hosting Strategy & SQLite Migration (BLOCKING)
- **Question**: Where will the production databases be hosted, and when can we migrate the CRM from local SQLite to managed PostgreSQL (e.g., Supabase, AWS RDS, or GCP Cloud SQL)?
- **Why it matters**: The CRM defaults to SQLite (`sqlite:///./voice_crm.db`). SQLite will lock and fail under concurrent lead uploads and background dialing across 20 tenants. PostgreSQL must be provisioned before onboarding live builders.

---

## 4. Multi-Tenancy Commercial Requirements (BLOCKING)
- **Question**: Is multi-tenant commercial SaaS isolation required on Day 1 (selling to multiple competing real-estate builders in Hyderabad), or will the system launch with a single builder first?
- **Why it matters**: If multi-tenant from Day 1, the cross-tenant IDOR vulnerabilities identified in `08-quality-security.md` (e.g., `leads.py:105`, `appointments.py:135`) must be resolved before any external user accesses the portal to prevent builder lead data leakage.

---

## 5. Google Cloud Firestore Dependency (HIGH)
- **Question**: Do you want to retain Google Cloud Firestore for frontend real-time updates, or should we replace Firestore with standard WebSockets / Server-Sent Events (SSE) connected directly to PostgreSQL?
- **Why it matters**: Firestore introduces a secondary cloud dependency, separate client SDK rules (`firestore.rules`), and dual-write complexity (`firestore_service.py`). Replacing it with our existing WebSocket server would reduce cloud vendor costs and eliminate dual-write sync failures.

---

## 6. Telephony Carrier Choice (HIGH)
- **Question**: The CRM codebase includes stubs for **Plivo** (`plivo_service.py`), whereas our voice platform is built on **Exotel SIP Dynamic Trunking**. Should we standardize 100% of carrier voice traffic on Exotel?
- **Why it matters**: Maintaining two carrier integrations doubles telecom maintenance and compliance overhead. We recommend deprecating the Plivo stub in favor of our existing Exotel trunk.

---

## 7. Meta WhatsApp Business Account (WABA) Setup (MEDIUM)
- **Question**: Will each builder organization provide their own Meta WhatsApp Business Account Phone Number ID and System User token, or will the platform send WhatsApp follow-ups from a centralized brand number?
- **Why it matters**: `follow_up_settings` supports per-tenant WhatsApp credentials (`whatsapp_phone_number_id`, `whatsapp_access_token`). Centralized sending simplifies setup but requires generic branding; per-builder numbers require Meta business verification for each client.

---

## 8. Confirmation of Scale Targets (MEDIUM)
- **Question**: Do the scale targets in section 2.4 (20 builders, 100,000 leads, 20 concurrent calls, 50 portal users, <300 ms response time) match your 6-month growth plan?
- **Why it matters**: These metrics dictate our database indexing, Redis memory sizing, and LiveKit server bandwidth allocation.
