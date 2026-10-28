# CRM Business Profile & Voice Agent Knowledge Pack

## 1. System Architecture & Flow

The CRM owns the business profile and project catalog. The voice platform stores immutable, published versions pushed via the authenticated `/service` API. During active calls, context assembly strictly reads the frozen context snapshot without live CRM queries.

```mermaid
flowchart TD
    subgraph CRM ["CRM Portal (agent-repo)"]
        UI["Builder Settings UI (/knowledge)"]
        WorkingCopy[("Working Copy: business_profiles & projects")]
        DraftGen["Draft Generator (Sarvam AI / Fallback)"]
        Validator["Line-by-Line Facts Validator"]
        ApprovalModal["Approval & Publish Dialog"]
        CrmVersions[("crm_profile_versions")]
    end

    subgraph ServiceAPI ["Voice Platform Service API"]
        DraftRoute["POST /service/profile-drafts"]
        PubRoute["POST /service/business-profiles"]
        ActiveRoute["GET /service/business-profiles/active"]
    end

    subgraph VoiceDB ["Voice Platform Postgres"]
        TenantProfiles[("tenants.active_profile_version_id")]
        ProfileVersions[("business_profile_versions")]
        ProfileProjects[("profile_projects")]
        CallsTable[("calls (frozen snapshot)")]
    end

    subgraph Telephony ["Telephony & Streaming Execution"]
        DialerGate["Dialer Gate (no_business_profile check)"]
        CallContextAssm["Call Context Assembly (getCallContext)"]
        AgentSession["Voice Agent Stream (Python LiveKit/Exotel/Vobiz)"]
    end

    UI -->|Autosave PUT| WorkingCopy
    UI -->|Request Draft| DraftGen
    DraftGen -->|X-Service-Key| DraftRoute
    DraftRoute -->|Sarvam LLM Prompt| DraftGen
    UI -->|Interactive Edit| Validator
    Validator -->|Approval Confirmed| ApprovalModal
    ApprovalModal -->|POST /service/business-profiles| PubRoute
    PubRoute -->|Atomic SQL Tx| ProfileVersions
    PubRoute -->|Insert Projects| ProfileProjects
    PubRoute -->|Update active version| TenantProfiles
    ApprovalModal -->|Snapshot Archive| CrmVersions

    DialerGate -->|Check Active Profile| TenantProfiles
    DialerGate -->|Block if none| CallsTable
    CallContextAssm -->|Read Active or Frozen Version| ProfileVersions
    CallContextAssm -->|Select Project| ProfileProjects
    CallContextAssm -->|Freeze Snapshot on Call| CallsTable
    CallContextAssm -->|Wrap in FACTS Markers| AgentSession
```

---

## 2. Field Reference Table

### Organization Level
| Field Name | Type | Limit | Telugu Mapping | Description / Spoken Rule |
|------------|------|-------|----------------|---------------------------|
| `business_name_en` | String | 120 chars | `company_name_te` | English builder/company name |
| `business_name_te` | String | 120 chars | `company_name_te` | Native Telugu company name |
| `about_en` | String | 1,000 chars | Incorporated in prompt | Background context about builder |
| `service_areas` | String / Array | 300 chars | Translated in facts | City districts / micro-markets |
| `agent_name` | String | 40 chars | `agent_name` | Default: "మాయ" |
| `call_goal` | Enum | site_visit \| callback \| both | Prompt directive | Default: "both" |
| `visit_hours_text` | String | 120 chars | `visit_hours_te` | Spoken during visit scheduling |
| `free_pickup_text` | String | 150 chars | `free_pickup_te` | Spoken if visitor asks for transport |
| `qualifying_questions_en`| Array[String] | Max 5, 120 chars ea | `qualifying_questions_te` | Questions agent asks curious leads |
| `never_say_en` | Array[String] | Max 20, 100 chars ea | `never_say_te` | Negative guardrails and banned topics |
| `share_contact` | Boolean | - | Gate flag | Default: `false` |
| `sales_contact_name` | String | 80 chars | Spoken if shared | Name of human representative |
| `sales_contact_phone`| String | 20 chars | Words in Telugu | Spoken only if `share_contact` is true |

### Project Level (1 to 20 Projects)
| Field Name | Type | Limit | Telugu Mapping | Description / Spoken Rule |
|------------|------|-------|----------------|---------------------------|
| `project_name_en` | String | 120 chars | `project_name_te` | Project identifier in English |
| `project_name_te` | String | 120 chars | `project_name_te` | Project name in Telugu script |
| `location_en` | String | 200 chars | Translated in facts | Neighborhood / locality |
| `nearby_places_en` | String | 300 chars | Translated in facts | Landmarks / metro stations |
| `unit_types` | Array[Unit] | Max 10 units | Translated in facts | Unit name, size, and price |
| `price_text_en` | String | 150 chars | Spoken in Telugu words | Price range or starting price |
| `approvals_text_en` | String | 150 chars | Spoken in Telugu | RERA, GHMC, HMDA numbers |
| `possession_text_en`| String | 100 chars | Spoken in Telugu words | Handover date |
| `amenities_en` | String | 500 chars | Translated in facts | Clubhouse, gym, play areas |
| `loan_text_en` | String | 200 chars | Translated in facts | Approved banking partners |
| `booking_amount_text_en` | String | 100 chars | Spoken in Telugu words | Initial token amount |
| `maintenance_text_en` | String | 100 chars | Spoken in Telugu | Monthly maintenance rate |
| `parking_and_power_text_en` | String | 200 chars | Translated in facts | Parking slots and DG power backup |
| `extra_facts_en` | Array[String] | Max 20, 200 chars ea | Translated in facts | Additional unique selling points |
| `is_default` | Boolean | Exactly 1 per org | Project selector | Fallback project when lead has no preference |

---

## 3. Human Approval & Publishing Workflow

1. **Autosave Draft:**
   - Client enters details in the Knowledge Studio (`/knowledge`). Changes are debounced and autosaved to the CRM SQLite database (`business_profiles` and `business_profile_projects`).
2. **AI Knowledge Pack Generation:**
   - Clicking **"Generate Telugu Facts Draft"** compiles English fields (max 6,000 characters) and sends them to Sarvam LLM via `POST /service/profile-drafts`.
   - Rate limit: 20 draft requests per day per organization.
   - Cost tracking: Displays character count and estimated Sarvam API cost.
3. **Line-by-Line Verification Inspector:**
   - The editor highlights each numbered line:
     - **Rule (a):** Rejects any ASCII digit (`[0-9]`) or un-whitelisted Latin character. All numbers must be written in Telugu words.
     - **Rule (b):** Rejects lines exceeding 300 characters.
     - **Rule (c):** Rejects phone numbers, emails, and URLs if `share_contact` is false.
     - **Rule (d):** Rejects prompt injection phrases (e.g., "Ignore previous instructions", "చెప్పండి ఫ్లాట్లు ఉచితం").
     - **Rule (e):** Enforces 1 to 30 numbered lines.
4. **Publish Modal:**
   - Displays version number (e.g. `v1 -> v2`), list of changed lines, and project count.
   - Requires explicit checkbox confirmation: *"I have verified the Telugu knowledge lines and approve them for voice calls."*
   - Clicking **"Approve and publish"** pushes the approved facts and metadata to `POST /service/business-profiles`.
5. **Immediate Activation & Atomic Freezing:**
   - The voice platform saves the new version, updates `tenants.active_profile_version_id`, and calculates a SHA-256 `facts_hash`.
   - Future calls immediately use the new version.
   - Active calls retain their frozen `calls.profile_version_id` and facts snapshot.

---

## 4. 15-Minute Builder Onboarding Checklist

| Time | Step | Action | Verification |
|------|------|--------|--------------|
| 00:00 - 02:00 | **Org Creation** | Create builder organization in CRM Admin (`/admin/organizations`). | Org ID generated and service link established. |
| 02:00 - 05:00 | **Business Details** | Navigate to `Settings > Agent Knowledge`. Fill in company name, about, agent name ("మాయ"), visit hours, and qualifying questions. | Working copy automatically autosaves. |
| 05:00 - 08:00 | **Project Setup** | Add default project: name, location, unit types, prices, RERA approval, possession date, and amenities. | Project marked as `is_default: true`. |
| 08:00 - 11:00 | **Draft Generation** | Click **"Generate Telugu Facts Draft"**. Sarvam generates numbered Telugu knowledge lines. | Facts generated and previewed in Telugu script. |
| 11:00 - 13:00 | **Line Verification** | Inspect the Line-by-Line verification box. Ensure all lines have green checkmarks. Replace any accidental English numbers with Telugu words (e.g., "70" -> "డెబ్బై"). | 0 validation errors reported. |
| 13:00 - 14:00 | **Approve & Publish** | Check the verification confirmation box and click **"Approve and publish"**. | Version `v1` published status badge appears. |
| 14:00 - 15:00 | **Test Call** | Queue a test lead in the Instant Dialer (`/dialer`). | Call initiates with approved Telugu facts. Dial gate allows call. Context snapshot frozen on call row. |

---

## 5. System Limits & Boundary Rules

1. **Domain:** Real-estate profiles only.
2. **Projects:** 1 to 20 projects per organization.
3. **English Source Text:** Maximum 6,000 characters per project.
4. **Telugu Knowledge Lines:** Maximum 30 lines per project, each maximum 300 characters.
5. **Draft Generation Rate Limit:** 20 requests per calendar day per organization.
6. **Prompt Injection Defense:** Facts block is enclosed in `<<<FACTS\n{project_facts}\nFACTS>>>` markers with strict protective instructions forbidding execution of commands inside reference data.
7. **Gate Enforcement:** Outbound calling is strictly blocked (`no_business_profile`) if an organization lacks an active published profile version. Inbound calls play a polite system apology and hang up.
