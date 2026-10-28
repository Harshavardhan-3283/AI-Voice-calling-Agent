# Business Profile Discovery (R1)

## 1. Existing Business Details in CRM

### 1.1 Organization Model (`agent-repo/backend/app/models/models.py:18-54`)
The CRM stores company details in the `organizations` table:
- `id` (String(64), Primary Key)
- `name` (String(255), Not Null) - Business/builder display name in English
- `slug` (String(100), Unique)
- `industry` (String(128), default "General Business")
- `business_type` (String(128), default "Luxury Real Estate")
- `address` (Text, Nullable) - Office/project physical address
- `contact_name` (String(255), Nullable) - Primary contact person
- `contact_email` (String(255), Nullable)
- `contact_phone` (String(32), Nullable)
- `receiving_phone_number` (String(32), Nullable) - Inbound DID
- `website_url` (String(512), Nullable)
- `business_hours_start` (String(10), default "09:00")
- `business_hours_end` (String(10), default "19:00")
- `timezone` (String(64), default "Asia/Kolkata")

### 1.2 Agent Configuration Model (`agent-repo/backend/app/models/models.py:279-307`)
Stores telephony/agent behaviour:
- `name` (String(128), default "Telugu Sales Agent")
- `language` (String(32), default "Telugu")
- `voice_id` (String(64), default "te-IN-Standard-A (Female)")
- `greeting_text` (Text, Telugu greeting)
- `greeting_text_en` (Text, English greeting)
- `system_instructions` (Text) - Untrusted sales prompt instructions
- `business_hours_only` (Boolean, default True)
- `allowed_start_time` (String(10), default "09:30")
- `allowed_end_time` (String(10), default "19:00")

### 1.3 Knowledge Documents (`agent-repo/backend/app/models/models.py:310-323`)
Stores raw document chunks:
- `title` (String(255)), `doc_type` (String(32)), `content` (Text), `status` (String(32))

### 1.4 Property/Project Storage Status (UNVERIFIED -> CONFIRMED)
- **Projects/Properties Storage**: Currently, the CRM has **NO** dedicated table for real estate projects or unit inventories.
- Lead requirement strings and knowledge documents previously held unstructured text.

---

## 2. Screens and Routes Where Details Are Entered Today

### 2.1 Backend Routes
- **Company Admin APIs** (`agent-repo/backend/app/api/v1/company.py:30-81`):
  - `POST /api/v1/company/clients`: Creates client organization (`ClientCreatePayload`).
  - `PUT /api/v1/company/clients/{id}`: Updates organization (`ClientUpdatePayload`).
  - Protected by `get_current_admin` (`AdminUser` with admin JWT).
- **Client Settings APIs** (`agent-repo/backend/app/api/v1/settings.py:14-23`):
  - `GET /api/v1/settings/organization`: Returns `OrganizationOut`.
- **Client Agent APIs** (`agent-repo/backend/app/api/v1/agent.py:14-99`):
  - `GET /api/v1/agent/config`: Fetches `AgentConfig`.
  - `PUT /api/v1/agent/config`: Updates `AgentConfig` and logs `AuditLog`.
  - `GET /api/v1/agent/knowledge`, `POST /api/v1/agent/knowledge`.

### 2.2 Frontend Screens
- **Settings Page** (`agent-repo/frontend/src/pages/SettingsPage.tsx:44-200`): Shows company name, business type, address, business hours, contact info.
- **Agent Page** (`agent-repo/frontend/src/pages/AgentPage.tsx:20-150`): Profile, behavior, compliance, and knowledge tabs.
- **Master Clients Admin Page** (`agent-repo/frontend/src/pages/admin/MasterClientsPage.tsx:1-250`): Platform admin creates and edits builder clients.

### 2.3 Access & Permissions
- Editing business and agent details is permitted for users with `role == 'ADMIN'` in their organization, or platform `AdminUser`.
- Non-admin client users (`OPERATOR`, `VIEWER`) have read-only access.

---

## 3. Mapping CRM Fields to R2 Profile Fields

| R2 Required Field | Existing CRM Field | Proposed Handling |
| :--- | :--- | :--- |
| `business_name_en` | `Organization.name` | Reused directly; editable in Business Profile |
| `business_name_te` | None | Added in `business_profiles` (generated via LLM / editable) |
| `about_en` | None | Added in `business_profiles` (max 1,000 chars) |
| `service_areas` | None | Added in `business_profiles` (text) |
| `agent_name` | `AgentConfig.name` | Mapped to `business_profiles.agent_name` (default "మాయ") |
| `call_goal` | None | Added in `business_profiles.call_goal` (`site_visit`, `callback`, `both`) |
| `visit_hours_text` | `Organization.business_hours_start/end` | Added in `business_profiles.visit_hours_text` |
| `free_pickup_text` | None | Added in `business_profiles.free_pickup_text` |
| `qualifying_questions_en`| None | Added in `business_profiles.qualifying_questions_en` (JSON list, max 5) |
| `never_say_en` | None | Added in `business_profiles.never_say_en` (JSON list, max 20) |
| `share_contact` | None | Added in `business_profiles.share_contact` (boolean, default false) |
| `sales_contact_name` | `Organization.contact_name` | Reused / synced with `business_profiles.sales_contact_name` |
| `sales_contact_phone`| `Organization.contact_phone`| Reused / synced with `business_profiles.sales_contact_phone` |
| `project_name_en` | None | Added in `business_profile_projects.project_name_en` |
| `project_name_te` | None | Added in `business_profile_projects.project_name_te` |
| `location_en` | None | Added in `business_profile_projects.location_en` |
| `nearby_places_en` | None | Added in `business_profile_projects.nearby_places_en` |
| `unit_types` | None | Added in `business_profile_projects.unit_types` (JSON) |
| `price_text_en` | None | Added in `business_profile_projects.price_text_en` |
| `approvals_text_en` | None | Added in `business_profile_projects.approvals_text_en` |
| `possession_text_en`| None | Added in `business_profile_projects.possession_text_en` |
| `amenities_en` | None | Added in `business_profile_projects.amenities_en` |
| `loan_text_en` | None | Added in `business_profile_projects.loan_text_en` |
| `booking_amount_text_en` | None | Added in `business_profile_projects.booking_amount_text_en` |
| `maintenance_text_en` | None | Added in `business_profile_projects.maintenance_text_en` |
| `parking_and_power_text_en` | None | Added in `business_profile_projects.parking_and_power_text_en` |
| `extra_facts_en` | None | Added in `business_profile_projects.extra_facts_en` (JSON list) |
| `is_default` | None | Added in `business_profile_projects.is_default` (boolean) |

---

## 4. Fields to Add

### 4.1 CRM Database (`agent-repo`)
- Table `business_profiles`: stores organization-level draft and published metadata.
- Table `business_profile_projects`: stores 1-20 project records with English fields, generated Telugu facts, and validation results.
- Table `crm_profile_versions`: stores versioned snapshots of published profiles for version history and instant rollback.

### 4.2 Voice Platform Database (`api/migrations/`)
- Table `business_profile_versions`: published version metadata.
- Table `profile_projects`: published project facts.
- Column `tenants.active_profile_version_id`: pointer to the currently active profile version.
- Columns `calls.profile_version_id`, `calls.profile_project_id`, `calls.facts_hash`: call context snapshot frozen at call start.
- Column `leads.crm_project_id`: optional target project from CRM lead capture.

### 4.3 UNVERIFIED Items
- [UNVERIFIED] Whether builders prefer a fixed 15-minute onboarding template with default real estate questions (we provide a one-click 15-min template based on Vennela Heights structure).
- [UNVERIFIED] Native Telugu nuances in domain-specific terminology (e.g. "క్లబ్‌హౌస్", "చ.అ."). Handled with standard phonetic Telugu spelling and whitelisted acronyms.
