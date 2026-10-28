# 11 - Architecture Options & Scored Evaluation

This document evaluates four distinct integration architectures for uniting the CRM (`agent-repo`) and the Telugu Voice AI Platform (`/api`, `/agent`).

---

## 1. Description of the Four Architectural Options (R12)

- **Option A (CRM is System of Record)**: The CRM owns all databases and entities. The Voice Platform is a subordinate media/telephony microservice called by the CRM to place calls and report outcomes.
- **Option B (Voice Platform is System of Record)**: The Voice Platform API (Node/Postgres) owns all database tables and business logic. The CRM's Python backend is deprecated or reduced to a pass-through proxy; the CRM React UI talks directly to the Voice Platform API.
- **Option C (Single Shared Database)**: Both the Voice Platform (Node/TS) and the CRM (Python FastAPI) connect directly to the same PostgreSQL database instance, sharing tables (`leads`, `calls`, `organizations/tenants`).
- **Option D (Two Systems with Event-Driven Link)**: Each system maintains its own authoritative database (Voice Platform owns carrier telephony, DNC, consent, and LiveKit streams; CRM owns leads, appointments, user auth, and billing). An asynchronous, idempotent outbox pattern (via BullMQ or webhooks) synchronizes state bidirectionally.

---

## 2. Weighted Criteria & Scoring Matrix (R12.1, R12.2)

Scale: **1** (Poor / High Risk) to **5** (Strong / Optimal).

| Evaluation Criteria | Weight | Option A (CRM Master) | Option B (Voice Master) | Option C (Shared DB) | Option D (Event-Driven Link) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **1. Coupling & Independent Deployment** | 15% | 3 | 2 | 1 | **5** |
| **2. Effort to First Working End-to-End Flow** | 15% | 2 | 2 | 4 | **4** |
| **3. Tenant Isolation & Data Safety** | 15% | 2 | 4 | 2 | **4** |
| **4. Compliance Fit (Consent, DNC, Hours)** | 15% | 2 | 5 | 3 | **5** |
| **5. Ability to Scale to Target (2.4)** | 10% | 2 | 4 | 2 | **5** |
| **6. Fit with Current Code of Both Systems** | 10% | 3 | 2 | 3 | **4** |
| **7. Reversibility of Decision** | 10% | 3 | 1 | 1 | **5** |
| **8. Operational Simplicity (1–3 Person Team)** | 10% | 3 | 2 | 4 | **3** |
| **Weighted Total** | **100%** | **2.50** | **2.85** | **2.55** | **4.35** |

---

## 3. Detailed Scoring Evidence & Trade-Off Analysis (R12.2, R12.3)

### Option A: CRM is System of Record (Score: 2.50 / 5.00)
- **Why it scored poorly**:
  - **Compliance Fit (2/5)**: The CRM lacks DNC tables, lacks Calling Hour window guards (09:00–21:00 IST), and has no structured consent audit log. Trying to enforce Indian telecom compliance in the third-party Python code requires major rewrites of `call_queue_service.py`.
  - **Data Safety (2/5)**: The CRM currently suffers from severe cross-tenant IDOR vulnerabilities (`leads.py:105`, `appointments.py:135`) and plaintext PII logging.
  - **Scale (2/5)**: Default SQLite database locks under concurrent write loads; no connection pooling or migration tooling.
- **What it breaks or costs**: Requires discarding the Voice Platform's battle-tested compliance engine and reimplementing Exotel status mappings, billing pulses, and retry rules in Python.

### Option B: Voice Platform API is System of Record (Score: 2.85 / 5.00)
- **Why it scored poorly**:
  - **Fit with Code (2/5) & Effort (2/5)**: The CRM frontend is tightly coupled to 91 FastAPI endpoints with specific JSON response shapes, PyJWT admin auth tokens, and Firestore synchronization. Rewriting the Voice Platform (Node/Express) to implement all 91 CRM routes would require over 300 hours of development.
  - **Reversibility (1/5)**: Complete rewrite of backend APIs is effectively irreversible.
- **What it breaks or costs**: Breaks the entire Super Admin portal (`CompanyAdminApp.tsx`), billing calculations, and client form generators unless reimplemented from scratch in Node/TypeScript.

### Option C: Single Shared Database (Score: 2.55 / 5.00)
- **Why it scored poorly**:
  - **Coupling & Independence (1/5)**: Extreme database coupling. Two different ORMs (Prisma/Knex/Raw SQL in TypeScript and SQLAlchemy in Python) sharing tables leads to schema drift, uncoordinated migrations, lock contention, and race conditions.
  - **Reversibility (1/5)**: Merging database schemas across languages is nearly impossible to cleanly separate later.
  - **Safety & Isolation (2/5)**: CRM has no migration framework (uses raw `ALTER TABLE` in `schema_migrate.py`), creating schema corruption risks in PostgreSQL.
- **What it breaks or costs**: Fast initial prototype, but high maintenance overhead and inevitable lockouts when both Python and Node workers write to the same `leads` and `calls` tables.

### Option D: Two Systems with Event-Driven Link (RECOMMENDED — Score: 4.35 / 5.00)
- **Why it won**:
  - **Coupling & Deployment (5/5)**: The CRM and Voice Platform deploy independently. If the CRM is updated or restarted, live phone calls on Exotel and LiveKit continue uninterrupted.
  - **Compliance Fit (5/5)**: The Voice Platform maintains absolute authority over Indian telecom compliance (09:00–21:00 calling hours, DNC check before every dial, immutable consent logging, speed-to-lead tracking).
  - **Fit with Current Code (4/5)**: Preserves 100% of the CRM's rich frontend UI, Super Admin portal, and SheetJS uploader, while preserving 100% of the Voice Platform's real telephony, LiveKit Python agents, and BullMQ workers.
  - **Reversibility (5/5)**: Clean boundary contracts (JSON webhooks with idempotency keys) can be modified, replaced, or swapped with minimal friction.
- **What it costs**: Requires maintaining a reliable asynchronous outbox queue (BullMQ) and implementing the 12 connection contracts mapped in `10-integration-map.md`.

---

## 4. Final Recommendation

> **Recommendation**: Adopt **Option D (Two Systems with Event-Driven Link)**.
>
> The CRM (`agent-repo`) acts as the **Sales Operations & Master Admin System of Record** (owning Builder onboarding, lead intake, site visit calendars, and prompt customization).
>
> The Voice Platform (`/api`, `/agent`) acts as the **Autonomous Telephony & Compliance Engine** (owning Exotel SIP streams, live speech models, LiveKit agent rooms, DNC enforcement, and call outcome intelligence).
