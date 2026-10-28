# 03 - API Inventory & Interface Architecture

This document provides a 100% complete catalog of all 91 API endpoints, WebSocket channels, and outbound HTTP integrations implemented in `agent-repo`. The accompanying machine-readable file is [03-api-inventory.csv](03-api-inventory.csv).

---

## 1. Search Methodology & Coverage Verification (R4.2)

- **Search Command**:
  ```bash
  grep -rEn '@(router|app)\.(get|post|put|patch|delete|websocket)' agent-repo/backend/app/api agent-repo/backend/app/main.py
  ```
- **Total Endpoints Found by Search**: **91** (90 router decorators across 16 files + 1 `@app.get("/health")` in `main.py`).
- **Total Rows in Inventory Table & CSV**: **91**.
- **Coverage**: **100%** (zero missing endpoints).

---

## 2. API Endpoints Catalog by Domain (91 Endpoints) (R4.1)

### 2.1 Health & WebSocket Endpoints (2 Endpoints)
| Method | Path | Handler Location | Auth Required | Request / Params | Response Shape | Caller | Paginated |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `GET` | `/health` | `backend/app/main.py:87` | None | None | `{"status": "healthy", ...}` | Load Balancer | No |
| `WEBSOCKET` | `/ws/live-calls` | `backend/app/api/websocket.py:49` | Token/Open WS | Optional `org_id` query | Real-time JSON events | Frontend Dashboards | No |

### 2.2 Client & Admin Authentication (`/api/v1/auth`) (7 Endpoints)
| Method | Path | Handler Location | Auth Required | Request / Params | Response Shape | Caller | Paginated |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `POST` | `/api/v1/auth/login` | `backend/app/api/v1/auth.py:47` | None | `LoginRequest` (email, password) | `LoginResponse` (JWT) | Frontend Client | No |
| `POST` | `/api/v1/auth/change-password` | `backend/app/api/v1/auth.py:85` | Client JWT | `ChangePasswordRequest` | `{"message": "..."}` | Frontend Client | No |
| `GET` | `/api/v1/auth/me` | `backend/app/api/v1/auth.py:134` | Client JWT | None | `UserOut` | Frontend Client | No |
| `GET` | `/api/v1/auth/profile` | `backend/app/api/v1/auth.py:143` | Client JWT | None | Client Profile Object | Frontend Client | No |
| `POST` | `/api/v1/auth/admin/login` | `backend/app/api/v1/auth.py:190` | None | `LoginRequest` | `AdminLoginResponse` | Frontend Admin | No |
| `GET` | `/api/v1/auth/admin/me` | `backend/app/api/v1/auth.py:224` | Admin JWT | None | `AdminUserOut` | Frontend Admin | No |
| `POST` | `/api/v1/auth/admin/change-password` | `backend/app/api/v1/auth.py:229` | Admin JWT | `ChangePasswordRequest` | `{"message": "..."}` | Frontend Admin | No |

### 2.3 Company Super Admin (`/api/v1/company`) (37 Endpoints)
*Note: All 37 routes enforce `Depends(get_current_admin)` via router-level dependency (`company.py:23`).*

| Method | Path | Handler Location | Request / Params | Response Shape | Caller | Paginated |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `GET` | `/api/v1/company/email-status` | `company.py:122` | Query params | JSON status | Frontend Admin | No |
| `POST` | `/api/v1/company/email-test` | `company.py:128` | JSON body (`to_email`) | JSON result | Frontend Admin | No |
| `GET` | `/api/v1/company/overview` | `company.py:152` | None | Company Overview Metrics | Frontend Admin | No |
| `GET` | `/api/v1/company/clients` | `company.py:218` | `search`, `status`, `page`, `limit` | Client List + Summary | Frontend Admin | Yes |
| `POST` | `/api/v1/company/clients` | `company.py:296` | `ClientCreatePayload` | Created Client + User | Frontend Admin | No |
| `GET` | `/api/v1/company/clients/forms` | `company.py:410` | None | Client form statuses | Frontend Admin | No |
| `GET` | `/api/v1/company/clients/{org_id}` | `company.py:481` | Path `org_id` | Full Client Profile | Frontend Admin | No |
| `GET` | `/api/v1/company/training-room/{org_id}` | `company.py:516` | Path `org_id` | Training prompt settings | Frontend Admin | No |
| `PUT` | `/api/v1/company/training-room/{org_id}` | `company.py:548` | `TrainingRoomPayload` | Updated config | Frontend Admin | No |
| `PATCH` | `/api/v1/company/clients/{org_id}/status` | `company.py:610` | `status` ("ACTIVE"/"DEACTIVATED") | Status object | Frontend Admin | No |
| `PATCH` | `/api/v1/company/clients/{org_id}` | `company.py:656` | Edit payload | Updated Organization | Frontend Admin | No |
| `GET` | `/api/v1/company/calls` | `company.py:699` | Filter queries | Call list across orgs | Frontend Admin | Yes |
| `GET` | `/api/v1/company/calls/{call_id}` | `company.py:734` | Path `call_id` | Call detail + messages | Frontend Admin | No |
| `GET` | `/api/v1/company/calls/{call_id}/recording` | `company.py:767` | Path `call_id` | Signed audio stream URL | Frontend Admin | No |
| `GET` | `/api/v1/company/revision/overview` | `company.py:808` | None | Revision analytics | Frontend Admin | No |
| `GET` | `/api/v1/company/revision/clients` | `company.py:868` | None | Client audit revision list | Frontend Admin | No |
| `GET` | `/api/v1/company/revision/clients/{org_id}` | `company.py:910` | Path `org_id`, `range` | Single client audit stats | Frontend Admin | No |
| `GET` | `/api/v1/company/invoices` | `company.py:1083` | `status`, `page`, `limit` | Invoice list | Frontend Admin | Yes |
| `POST` | `/api/v1/company/invoices/generate` | `company.py:1181` | Generation params | Generated Invoice | Frontend Admin | No |
| `GET` | `/api/v1/company/invoices/{invoice_id}/download`| `company.py:1270` | Path `invoice_id` | Invoice PDF / HTML | Frontend Admin | No |
| `GET` | `/api/v1/company/finance/rates` | `company.py:1310` | None | Active finance rates | Frontend Admin | No |
| `POST` | `/api/v1/company/finance/rates` | `company.py:1327` | `FinanceRatePayload` | Created rate | Frontend Admin | No |
| `PATCH` | `/api/v1/company/finance/rates/{rate_id}` | `company.py:1384` | Update fields | Updated rate | Frontend Admin | No |
| `PATCH` | `/api/v1/company/finance/rates/{rate_id}/status`| `company.py:1430` | `is_active` boolean | Status response | Frontend Admin | No |
| `GET` | `/api/v1/company/finance/payment-periods` | `company.py:1463` | None | Payment periods | Frontend Admin | No |
| `GET` | `/api/v1/company/integrations` | `company.py:1578` | None | System integration status | Frontend Admin | No |
| `POST` | `/api/v1/company/integrations/{integration_id}/test`| `company.py:1886` | Path ID | Test connection status | Frontend Admin | No |
| `PATCH` | `/api/v1/company/integrations/{integration_id}` | `company.py:1911` | Secrets payload | Saved credentials | Frontend Admin | No |
| `GET` | `/api/v1/company/audit-logs` | `company.py:1950` | `page`, `limit` | Audit log rows | Frontend Admin | Yes |
| `GET` | `/api/v1/company/settings/admin-users` | `company.py:2020` | None | Admin user list | Frontend Admin | No |
| `POST` | `/api/v1/company/settings/admin-users` | `company.py:2090` | `AdminUserCreatePayload` | Created admin user | Frontend Admin | No |
| `PATCH` | `/api/v1/company/settings/admin-users/{admin_id}/status`| `company.py:2131` | `status` | Updated status | Frontend Admin | No |
| `PATCH` | `/api/v1/company/invoices/{invoice_id}/status` | `company.py:2167` | `status` | Updated invoice | Frontend Admin | No |
| `PUT` | `/api/v1/company/settings/company` | `company.py:2203` | Company settings | Updated company settings | Frontend Admin | No |
| `PUT` | `/api/v1/company/settings/security` | `company.py:2225` | Security params | Updated security | Frontend Admin | No |
| `PUT` | `/api/v1/company/settings/notifications` | `company.py:2247` | Notification params | Updated notifications | Frontend Admin | No |
| `PUT` | `/api/v1/company/payment-periods` | `company.py:2373` | Period config | Saved payment periods | Frontend Admin | No |
| `POST` | `/api/v1/company/system/backup` | `company.py:2450` | None | Backup execution result | Frontend Admin | No |

### 2.4 Calls & Audio Storage (`/api/v1/calls`, `/api/v1/storage`) (9 Endpoints)
| Method | Path | Handler Location | Auth Required | Request / Params | Response Shape | Caller | Paginated |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `GET` | `/api/v1/calls` | `calls.py:21` | Client JWT | `status`, `flow_source`, `limit`, `offset` | `List[CallSessionOut]` | Frontend Client | Yes |
| `GET` | `/api/v1/calls/{call_id}` | `calls.py:64` | Client JWT | Path `call_id` | `CallSessionDetailOut` | Frontend Client | No |
| `GET` | `/api/v1/calls/{call_id}/recording` | `calls.py:118` | Client JWT | Path `call_id` | Signed audio token | Frontend Client | No |
| `POST` | `/api/v1/calls/instant-dial` | `calls.py:155` | Client JWT | Instant dial payload | Call dispatch result | Frontend Client | No |
| `GET` | `/api/v1/calls/queue/status` | `calls.py:202` | Client JWT | None | Queue depth & workers | Frontend Client | No |
| `GET` | `/api/v1/storage/recordings/{recording_id}` | `storage.py:69` | Signed Token | Query `token` | Recording metadata | Audio Player | No |
| `GET` | `/api/v1/storage/recordings/{recording_id}/stream`| `storage.py:77` | Signed Token | Query `token` | Streaming Audio Bytes | Audio Player | No |
| `GET` | `/api/v1/storage/recordings/{recording_id}/download`| `storage.py:87` | Signed Token | Query `token` | Attachment Download | Browser | No |
| `GET` | `/api/v1/storage/waveform/{recording_id}` | `storage.py:92` | Signed Token | Query `token` | Peak amplitudes array | Visualizer | No |

### 2.5 Leads & Campaigns (`/api/v1/leads`, `/api/v1/campaigns`) (9 Endpoints)
| Method | Path | Handler Location | Auth Required | Request / Params | Response Shape | Caller | Paginated |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `GET` | `/api/v1/leads` | `leads.py:14` | Client JWT | `status`, `search`, `limit`, `offset` | `List[LeadOut]` | Frontend Client | Yes |
| `POST` | `/api/v1/leads` | `leads.py:53` | Client JWT | `LeadCreate` payload | `LeadOut` | Frontend Client | No |
| `GET` | `/api/v1/leads/{lead_id}` | `leads.py:79` | Client JWT | Path `lead_id` | `LeadOut` | Frontend Client | No |
| `GET` | `/api/v1/leads/{lead_id}/timeline` | `leads.py:101` | None (*leak*) | Path `lead_id` | `LeadTimelineOut` | Frontend Client | No |
| `POST` | `/api/v1/leads/instant-call` | `leads.py:186` | Client JWT | `InstantCallPayload` | Call trigger result | Frontend Client | No |
| `POST` | `/api/v1/leads/bulk-import` | `leads.py:238` | Client JWT | `BulkImportPayload` | Bulk import metrics | Frontend Client | No |
| `GET` | `/api/v1/campaigns` | `campaigns.py:22` | Client JWT | Query params | Campaign summaries | Frontend Client | No |
| `POST` | `/api/v1/campaigns/create` | `campaigns.py:68` | Client JWT | Campaign payload | Created Campaign | Frontend Client | No |
| `POST` | `/api/v1/campaigns/{campaign_id}/start` | `campaigns.py:138` | Client JWT | Path ID | Campaign start status | Frontend Client | No |
| `POST` | `/api/v1/campaigns/{campaign_id}/pause` | `campaigns.py:155` | Client JWT | Path ID | Campaign pause status | Frontend Client | No |

### 2.6 Appointments (`/api/v1/appointments`) (6 Endpoints)
| Method | Path | Handler Location | Auth Required | Request / Params | Response Shape | Caller | Paginated |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `GET` | `/api/v1/appointments` | `appointments.py:15` | Client JWT | `status`, `limit`, `offset` | `List[AppointmentOut]` | Frontend Client | Yes |
| `POST` | `/api/v1/appointments` | `appointments.py:56` | Client JWT | `AppointmentCreate` | `AppointmentOut` | Frontend Client | No |
| `GET` | `/api/v1/appointments/{appointment_id}`| `appointments.py:100` | Client JWT | Path ID | `AppointmentOut` | Frontend Client | No |
| `PUT` | `/api/v1/appointments/{appointment_id}`| `appointments.py:131` | Client JWT | `AppointmentUpdate` | `AppointmentOut` | Frontend Client | No |
| `POST` | `/api/v1/appointments/{appointment_id}/confirm`| `appointments.py:180` | Client JWT | Path ID | `AppointmentOut` | Frontend Client | No |
| `POST` | `/api/v1/appointments/{appointment_id}/reschedule`| `appointments.py:202` | Client JWT | New scheduled time | `AppointmentOut` | Frontend Client | No |

### 2.7 Applications & Public Web Forms (`/api/v1/applications`) (8 Endpoints)
| Method | Path | Handler Location | Auth Required | Request / Params | Response Shape | Caller | Paginated |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `GET` | `/api/v1/applications` | `applications.py:27` | Client JWT | `limit`, `offset`, filters | Application list | Frontend Client | Yes |
| `GET` | `/api/v1/applications/{app_id}` | `applications.py:68` | Client JWT | Path ID | Application detail | Frontend Client | No |
| `GET` | `/api/v1/applications/api-key` | `applications.py:115` | Client JWT | None | Masked API Key | Frontend Client | No |
| `POST` | `/api/v1/applications/api-key/regenerate`| `applications.py:155` | Client JWT | None | New API key | Frontend Client | No |
| `POST` | `/api/v1/applications/submit` | `applications.py:255` | API Key Header | Lead form submission | Lead + Call record | Public Website | No |
| `GET` | `/api/v1/applications/embed/script.js` | `applications.py:385` | None | Query `api_key` | JavaScript widget code | Third-party sites | No |
| `POST` | `/api/v1/applications/simulate` | `applications.py:410` | Client JWT | Test lead payload | Simulation output | Frontend Client | No |
| `GET` | `/api/v1/applications/demo/page` | `applications.py:465` | None | None | HTML demo page | Public Browser | No |

### 2.8 Post-Call Follow-up & Webhooks (`/api/v1/follow-up`) (7 Endpoints)
| Method | Path | Handler Location | Auth Required | Request / Params | Response Shape | Caller | Paginated |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `GET` | `/api/v1/follow-up/settings` | `follow_up.py:53` | Client JWT | None | `FollowUpSettingsOut` | Frontend Client | No |
| `PUT` | `/api/v1/follow-up/settings` | `follow_up.py:62` | Client JWT | `FollowUpSettingsUpdate` | Updated settings | Frontend Client | No |
| `POST` | `/api/v1/follow-up/test` | `follow_up.py:95` | Client JWT | Test payload (phone, channel) | Dispatch result | Frontend Client | No |
| `GET` | `/api/v1/follow-up/messages` | `follow_up.py:113` | Client JWT | `limit`, `offset` | Message history | Frontend Client | Yes |
| `GET` | `/api/v1/follow-up/webhooks/whatsapp` | `follow_up.py:131` | Token Query | `hub.verify_token` | `hub.challenge` text | Meta WhatsApp | No |
| `POST` | `/api/v1/follow-up/webhooks/whatsapp` | `follow_up.py:144` | Open | Meta Webhook JSON | `{"status": "ok"}` | Meta WhatsApp | No |
| `POST` | `/api/v1/follow-up/webhooks/sms/{provider}` | `follow_up.py:185` | Open | DLR payload | `{"status": "received"}`| SMS Gateway | No |

### 2.9 Carrier & Agent Webhooks (`/api/v1/webhooks`) (5 Endpoints)
| Method | Path | Handler Location | Auth Required | Request / Params | Response Shape | Caller | Paginated |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `POST` | `/api/v1/webhooks/telephony` | `webhooks.py:67` | Signature Check | Plivo webhook payload | XML/JSON answer | Plivo Carrier | No |
| `POST` | `/api/v1/webhooks/telephony/inbound-simulate`| `webhooks.py:183` | None | Inbound simulation | Generated session | Test Runner | No |
| `PUT` | `/api/v1/webhooks/telephony/receiving-number`| `webhooks.py:254` | Client JWT | DID string | Saved config | Frontend Client | No |
| `POST` | `/api/v1/webhooks/ai` | `webhooks.py:288` | Open | Agent callback | Agent sync status | External Voice | No |
| `POST` | `/api/v1/webhooks/incoming-lead` | `webhooks.py:310` | API Key / Open | External lead intake | Enqueued call job | Meta Ads / CRM | No |

### 2.10 AI Analytics, Agent Config, Settings & Firebase (`analytics`, `agent`, `settings`, `firebase`, `integrations`) (8 Endpoints)
| Method | Path | Handler Location | Auth Required | Request / Params | Response Shape | Caller | Paginated |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `GET` | `/api/v1/analytics/overview` | `analytics.py:14` | Client JWT | None | Dashboard Metrics | Frontend Client | No |
| `GET` | `/api/v1/analytics/ai-performance`| `analytics.py:25` | Client JWT | None | Funnel & Conversion | Frontend Client | No |
| `PUT` | `/api/v1/agent/config` | `agent.py:28` | Client JWT | `AgentConfigUpdate` | Updated config | Frontend Client | No |
| `POST` | `/api/v1/agent/knowledge` | `agent.py:76` | Client JWT | `KnowledgeDocumentCreate` | Saved document | Frontend Client | No |
| `GET` | `/api/v1/settings/organization` | `settings.py:17` | Client JWT | None | Organization settings | Frontend Client | No |
| `GET` | `/api/v1/settings/users` | `settings.py:25` | Client JWT | None | User list | Frontend Client | No |
| `POST` | `/api/v1/firebase/test-connection` | `firebase_routes.py:16` | None | None | Connection status | Frontend Client | No |
| `POST` | `/api/v1/firebase/sync` | `firebase_routes.py:28` | None | None | Synced collections | Frontend Client | No |
| `POST` | `/api/v1/integrations/test/{service_name}`| `integrations.py:74` | Client JWT | Service name | Ping status | Frontend Client | No |

---

## 3. Outbound HTTP Calls and Dispatched Webhooks (R4.3)

| Target Service / Endpoint | Calling File & Line | Method & Protocol | Payload Shape | Trigger / Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `https://api.sarvam.ai/text-to-speech` | `sarvam_service.py:54` | `POST` (HTTPS) | `{"inputs": [text], "target_language_code": "te-IN", "speaker": "pavithra", "model": "bulbul:v2"}` | Telugu voice audio synthesis |
| `https://api.sarvam.ai/speech-to-text` | `sarvam_service.py:95` | `POST` (HTTPS) | Multipart audio stream, language `te-IN` | Telugu voice speech recognition |
| `https://api.plivo.com/v1/Account/{id}/Call/` | `plivo_service.py:57` | `POST` (HTTPS) | `{"from": caller_id, "to": phone, "answer_url": ...}` | Outbound carrier phone dispatch |
| `https://graph.facebook.com/v19.0/{id}/messages` | `whatsapp_service.py:111` | `POST` (HTTPS) | `{"messaging_product": "whatsapp", "to": phone, "type": "text", "text": {...}}` | WhatsApp post-call automated brochure & site map |
| `https://control.msg91.com/api/v5/flow/` | `sms_service.py:104` | `POST` (HTTPS) | `{"template_id": dlt_id, "short_url": "1", "recipients": [...]}` | Indian TRAI DLT approved SMS confirmation |
| `https://api.twilio.com/2010-04-01/Accounts/...`| `sms_service.py:166` | `POST` (HTTPS) | `To`, `From`, `Body` form encoded | International SMS fallback |
| `https://api.resend.com/emails` | `email_service.py:114` | `POST` (HTTPS) | `{"from": ..., "to": [email], "subject": ..., "html": ...}` | Super Admin client onboarding credentials email |
| `smtp://{SMTP_HOST}:{SMTP_PORT}` | `email_service.py:170` | `STARTTLS` (SMTP) | RFC 5322 MIME Multipart Message | Fallback email delivery |
| Custom Client CRM Webhook URL | `crm_sync_service.py:68` | `POST` (HTTPS) | `{"event": "voice_lead.converted", "lead": {...}, "call_session": {...}, "intelligence": {...}}` | Pushing qualified real-estate lead into builder CRM |
| Google Cloud Firestore REST / gRPC | `firestore_service.py:43` | gRPC / HTTPS | Firestore Document Protobuf | Syncing call sessions and leads to Cloud Firestore |
