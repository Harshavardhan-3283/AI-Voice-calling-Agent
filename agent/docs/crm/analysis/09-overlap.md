# 09 - Capability Overlap, Functional Gaps & Scale Targets

This document maps all entities and capabilities between the Voice Platform (`/api`, `/agent`) and the CRM (`agent-repo`), identifies valuable CRM features not present in the voice platform, and evaluates the CRM against the scale targets.

---

## 1. Capability & Entity Overlap Matrix (R10.1)

| Capability / Entity | CRM Equivalent | CRM Completeness | Recommended Source of Truth | Architectural Rationale |
| :--- | :--- | :---: | :---: | :--- |
| **Leads** | `Lead` (`leads.py`) | **FULL** | **CRM** | The CRM owns lead lifecycle, customer contact details, qualification status, and SheetJS bulk CSV import. |
| **Calls (Sessions)** | `CallSession` (`calls.py`) | **PARTIAL** | **Voice Platform** | The Voice Platform executes real carrier telephony (Exotel SIP), calculates pulse billing, and manages LiveKit audio channels. CRM records are updated via events. |
| **Call Events & Telemetry**| `call_events` (Voice API) | **NONE** | **Voice Platform** | CRM only stores high-level call sessions. Voice platform logs granular timing (`dial_to_ringing_ms`, `time_to_answer_ms`, `speed-to-lead`). |
| **Transcripts & Messages** | `ConversationMessage` | **FULL** | **Voice Platform** | The Voice Platform's streaming STT and LLM generate live turn-by-turn transcripts. Voice platform sends completed dialogue turns to the CRM for storage and display. |
| **Consent Tracking** | Arbitrary JSON in `custom_fields` | **WEAK** | **Voice Platform** | Voice platform has dedicated `consent_logs` table with IP, channel, and legal text proof required under Indian DPDP regulations. |
| **Do Not Call (DNC)** | **NONE** | **ABSENT** | **Voice Platform** | Voice platform has dedicated `dnc_numbers` table, pre-dial gate, and webhook checks (`addDncNumber`). CRM has no DNC entity. |
| **Site Visits / Appointments**| `Appointment` (`appointments.py`)| **FULL** | **CRM** | Builder sales teams coordinate calendars, reschedule visits, and assign agents in the CRM. The voice agent calls `book_site_visit`, which creates an appointment in the CRM. |
| **Callbacks** | `CallJob` (Immediate only) | **PARTIAL** | **Voice Platform** | Voice platform has Prompt 16 callback queue (`callbacks` table, 09:00–21:00 calling hours check, 2-hour retry on no-answer, BullMQ `callback:<id>`). CRM only has immediate outbound jobs. |
| **WhatsApp Messages** | `FollowUpMessage` | **FULL** | **Shared / Split** | CRM has rich template editing and Meta Graph API integration. Voice platform agent triggers post-call WhatsApp events with verified customer consent. |
| **Lead Profile & Score** | `CallOutcomeIntelligence` | **PARTIAL** | **Voice Platform** | Voice platform has deterministic scoring rules (HOT, WARM, COLD) and verified caller word evidence (Prompt 14). CRM stores unstructured summary text. |
| **Tenants / Organizations** | `Organization` (`company.py`) | **FULL** | **CRM** | CRM Super Admin portal manages builder onboarding, company branding, and calling hour policies. Voice platform maps `tenants.id` 1:1 to `organizations.id`. |
| **Users & Roles** | `User` & `AdminUser` | **FULL** | **CRM** | CRM manages portal authentication, PBKDF2 password hashing, and user roles. |
| **Dashboard UI** | `App.tsx` & `CompanyAdminApp.tsx`| **FULL** | **CRM** | The CRM's Tailwind/React interface is substantially more mature and tailored for real-estate operations than our minimal Vite dashboard. |

---

## 2. CRM Capabilities the Voice Platform Does Not Have and Could Use (R10.2)

1. **Company Super Admin Portal (`CompanyAdminApp.tsx`)**:
   - Master client onboarding (`MasterClientsPage.tsx`).
   - Rate plan setup and pricing sheets (`FinanceSetupPage.tsx`).
   - Automated monthly invoice generation (`BillingPage.tsx`).
   - Platform-wide audit logs (`AuditLogsPage.tsx`).
2. **Interactive Audio Waveform Player (`CallDetailDrawer.tsx`)**:
   - Canvas-rendered peak amplitude seeking (`src/utils/waveform.ts`).
   - Variable playback speed (`0.75x` to `2.0x`).
   - Synchronized bilingual Telugu transcript and English translation drawer.
3. **Training Room Configuration UI (`TrainingRoomPage.tsx`)**:
   - Allows builders to customize project FAQs, amenities, pricing, and system instructions without redeploying code.
4. **Knowledge Base Document Upload (`agent.py:110`)**:
   - Parses brochures (`.pdf`, `.docx`, `.txt`) and extracts project amenities for voice agent prompting.
5. **Interactive Live Call Simulator (`LiveCallSimulatorModal.tsx`)**:
   - Provides a playground for builders to test voice conversations, live acoustic timers, and lead scoring before going live.
6. **SheetJS Client-Side Excel/CSV Bulk Uploader (`LeadsPage.tsx`)**:
   - Instant parsing of thousands of rows of real-estate lead spreadsheets directly in the browser with column mapping.

---

## 3. Scale Targets & CRM Performance Evaluation (R10.3)

### 3.1 Scale Targets
The scale targets defined for the Telugu voice-agent real-estate platform are:
- **Tenants (Builders)**: 20 active builders in Andhra Pradesh and Telangana.
- **Total Leads**: 100,000 leads in aggregate across all tenants.
- **Concurrent Calls**: 20 concurrent active phone calls.
- **Dashboard Users**: 50 active portal users.
- **API Performance**: 95% of API list requests served under 300 ms.

> **Owner Confirmation Required**: Please confirm whether these targets reflect your 6-month commercial plan or if you anticipate higher peak lead volumes (e.g. major Meta ad campaign launches).

### 3.2 Evaluation of CRM Against Scale Targets
1. **Tenant Separation (Pass with Minor Fixes)**:
   - 20 tenants is easily handled by the shared-schema column-filter model (`organization_id`).
   - However, the cross-tenant IDOR bugs identified in `04-auth-tenancy.md` (e.g., `leads.py:105`, `appointments.py:135`) must be resolved to guarantee data safety.
2. **100,000 Leads (Requires PostgreSQL & Indexing)**:
   - Default SQLite database (`voice_crm.db`) will experience write contention and locking under high concurrent lead ingestion.
   - Migrating to **PostgreSQL** is mandatory for 100,000 leads.
   - Missing indexes on `leads(organization_id, status)` and `leads(organization_id, created_at)` will cause full table scans on `GET /api/v1/leads`.
3. **20 Concurrent Calls (Pass)**:
   - The queue worker (`call_queue_service.py`) respects `concurrency_limit` per tenant.
   - 20 concurrent calls requires 20 LiveKit room sessions and carrier SIP channels. The Voice Platform's Exotel SIP trunk and BullMQ worker handle this comfortably.
4. **50 Dashboard Users (Pass)**:
   - React SPA with stateless JWTs handles 50 concurrent dashboard users with negligible backend overhead.
   - Firestore real-time listeners scale natively to hundreds of concurrent observers.
5. **API List Requests Under 300 ms (Pass with Pagination & Indexes)**:
   - Standard queries using `limit` and `offset` (`leads.py:38`, `calls.py:53`) easily execute in 15–40 ms on PostgreSQL with appropriate indexes.
