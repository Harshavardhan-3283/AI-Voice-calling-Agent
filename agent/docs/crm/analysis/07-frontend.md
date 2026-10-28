# 07 - Frontend Architecture, Design System & Screen Overlap

This document analyzes the frontend applications in `agent-repo/frontend`, evaluates internationalization and accessibility, and maps screen overlap against the voice platform dashboard.

---

## 1. Technical Architecture & Libraries (R8)

| Concern | Implementation in Code | File Evidence | Notes |
| :--- | :--- | :--- | :--- |
| **Framework** | React 19.2.8 | `package.json:17-18` | Function components with hooks (`useState`, `useEffect`, `useCallback`) |
| **Language** | TypeScript ~6.0.2 | `package.json:32` | Strict mode enabled (`tsconfig.app.json:6`) |
| **Bundler & Server** | Vite 8.3.0 | `package.json:33`, `vite.config.ts:1-30` | Dual portal routing via port 3000 (Client) and 3001 (Admin) |
| **Routing** | Custom Hash / State Navigation | `src/App.tsx:25-60`, `src/CompanyAdminApp.tsx:20-55` | **No React Router**. Navigation is managed by `window.location.hash` and `localStorage.getItem('client_current_page')` |
| **State Management** | React Local State + Context | `src/services/authContext.ts:1-85`, `src/services/clientContext.ts:1-60` | No Redux, Zustand, or TanStack Query. State is fetched inside `useEffect` |
| **Realtime Sync** | Firebase Firestore Web SDK | `package.json:15`, `src/services/firebase.ts:1-80` | Real-time `onSnapshot` listeners on `call_sessions` and `leads` |
| **WebSocket Client** | Native Browser WebSocket | `src/services/websocket.ts:1-75` | Reconnecting WebSocket to `/ws/live-calls` |
| **Data Visualization** | Recharts 3.10.1 | `package.json:19`, `src/pages/AIAnalyticsPage.tsx:1-40` | Area, bar, and pie charts |
| **Icons** | Lucide React 1.48.0 | `package.json:16` | Modern SVG iconography |

---

## 2. Screen & Page Catalog (R8)

### 2.1 Client CRM Portal (`src/App.tsx`)
| Page / Screen | Hash Route | Purpose | Key Components | Backend API Calls |
| :--- | :--- | :--- | :--- | :--- |
| **Login** | `/login` | User authentication | `LoginPage.tsx` | `POST /api/v1/auth/login` |
| **Dashboard** | `#dashboard` | Real-time metrics overview | `DashboardPage.tsx`, `MetricsCard` | `GET /api/v1/analytics/overview`, `GET /api/v1/calls` |
| **Calls** | `#calls` | Multi-tab call session history | `CallsPage.tsx`, `CallDetailDrawer` | `GET /api/v1/calls`, `GET /api/v1/calls/{id}` |
| **Leads** | `#leads` | Lead management & CSV import | `LeadsPage.tsx`, `LeadDrawer` | `GET /api/v1/leads`, `POST /api/v1/leads/bulk-import` |
| **Appointments** | `#appointments` | Site visit and meeting schedule | `AppointmentsPage.tsx` | `GET /api/v1/appointments`, `PATCH /appointments/{id}` |
| **Applications** | `#applications` | Web form submission pipeline | `ApplicationsPage.tsx` | `GET /api/v1/applications` |
| **Live Simulator**| Modal Overlay | Interactive live call test | `LiveCallSimulatorModal.tsx` | `POST /api/v1/leads/instant-call`, WS `/ws/live-calls` |
| **Direct Dialer** | `#direct-call` | Manual phone dialer pad | `DirectCallPage.tsx` | `POST /api/v1/calls/instant-dial` |
| **Instant Dialer**| `#dialer` | Single-click lead call launcher | `InstantDialerPage.tsx` | `POST /api/v1/leads/instant-call` |
| **AI Analytics** | `#analytics` | Conversion funnel & charts | `AIAnalyticsPage.tsx` | `GET /api/v1/analytics/ai-performance` |
| **Forms** | `#forms` | Lead capture widget snippet | `FormsPage.tsx` | `GET /api/v1/applications/api-key` |
| **Agent Config** | `#agent` | Voice speaker & prompt setup | `AgentPage.tsx` | `GET /api/v1/agent/config`, `PUT /api/v1/agent/config` |
| **Settings** | `#settings` | Organization profile & team | `SettingsPage.tsx` | `GET /api/v1/settings/organization`, `GET /settings/users` |
| **API Keys** | `#api-key` | Integration keys | `ApiKeyPage.tsx` | `GET /api/v1/applications/api-key` |

### 2.2 Company Super Admin Portal (`src/CompanyAdminApp.tsx`)
| Screen | Hash Route | Purpose | Key Components | Backend API Calls |
| :--- | :--- | :--- | :--- | :--- |
| **Admin Login** | `/admin/login` | Super admin login | `AdminLoginPage.tsx` | `POST /api/v1/auth/admin/login` |
| **Admin Overview**| `#overview` | Multi-client platform metrics | `AdminDashboardOverviewPage.tsx` | `GET /api/v1/company/overview` |
| **Master Clients**| `#clients` | Onboard and manage builders | `MasterClientsPage.tsx` | `GET /company/clients`, `POST /company/clients` |
| **Training Room** | `#training` | Prompt instructions per client | `TrainingRoomPage.tsx` | `GET/PUT /company/training-room/{id}` |
| **Finance Rates** | `#rates` | Calling pricing plans | `FinanceSetupPage.tsx` | `GET/POST /company/finance/rates` |
| **Billing** | `#billing` | Invoicing and ledger | `BillingPage.tsx` | `GET /company/invoices`, `POST /invoices/generate` |
| **Audit Logs** | `#audit` | Compliance activity log | `AuditLogsPage.tsx` | `GET /api/v1/company/audit-logs` |
| **Integrations** | `#integrations` | Plivo, Sarvam, LiveKit keys | `IntegrationsPage.tsx` | `GET /company/integrations`, `PATCH /integrations/{id}` |

---

## 3. Design System, Internationalization & Accessibility (R8)

### 3.1 Design System & Visual Palette
- Built with Tailwind CSS using a slate dark-theme layout (`#0b0f17`, `#111827`, `#1f2937`) with Emerald (`#10b981`) and Indigo (`#6366f1`) accents (`tailwind.config.js:1-25`).
- Custom audio waveform visualization: renders interactive canvas bar graphs (`src/utils/waveform.ts:1-55`) with playback rate selection (`0.75x`, `1.0x`, `1.25x`, `1.5x`, `2.0x`).

### 3.2 Internationalization (Telugu Language Support)
- **Framework**: **ABSENT.** No i18n framework (such as `react-i18next`) is installed.
- **UI Strings**: 99% of UI labels, buttons, headers, error messages, and table columns are in **English only**.
- **Telugu Content**: Restricted to sample speech transcripts displayed in `CallDetailDrawer.tsx:120-150`, prompt templates in `MasterCreationsPage.tsx`, and dialect badges.
- **Deficit**: A native Telugu sales agent or builder operations manager cannot use the portal in Telugu.

### 3.3 Accessibility (a11y)
- **Semantic HTML**: Moderate. Uses semantic `<header>`, `<nav>`, `<aside>`, but tab switchers and drawers rely heavily on generic `<div>` elements with `onClick` handlers.
- **ARIA & Keyboard Navigation**: **WEAK.** Custom modal dialogs (`LiveCallSimulatorModal.tsx`) and drawers (`CallDetailDrawer.tsx`) lack `role="dialog"`, `aria-modal="true"`, focus trapping, and `Escape` key listeners.
- **Contrast**: Good for text on dark backgrounds (slate-100 on slate-900), but small badge labels (10px) in muted grey fail WCAG AAA standards.

---

## 4. Screen Overlap with Voice Platform Dashboard (R8)

| Voice Platform Planned Page | CRM Equivalent Screen | Completeness | Recommended Source of Truth & Approach |
| :--- | :--- | :---: | :--- |
| **Overview Dashboard** | `DashboardPage.tsx` | **FULL** | **Adopt CRM UI**: The CRM's overview page features richer real-estate metrics, live call counters, and audio playback than our minimal Vite dashboard. |
| **Leads** | `LeadsPage.tsx` | **FULL** | **Adopt CRM UI**: Features SheetJS Excel bulk import, chronological lead timeline drawers, and filtering. |
| **Calls** | `CallsPage.tsx` | **FULL** | **Adopt CRM UI**: Includes search, duration tracking, outcome chips, and direct audio seeking. |
| **Call Detail / Drawer** | `CallDetailDrawer.tsx` | **FULL** | **Adopt CRM UI**: Superior audio waveform player, synced Telugu transcripts, English translations, and intelligence summaries. |
| **DNC (Do Not Call)** | **NONE** | **ABSENT** | **Keep Voice Platform API**: CRM has zero DNC tables or DNC screens. Voice platform must maintain DNC management. |
| **Callbacks** | **NONE** (Only immediate instant calls) | **ABSENT** | **Keep Voice Platform API**: Voice platform has Prompt 16 callback queue (`GET /callbacks`, BullMQ 2h retry). CRM has no callback scheduler screen. |
| **Company Super Admin** | `CompanyAdminApp.tsx` (Port 3001) | **FULL** | **Adopt CRM UI**: Complete SaaS tenant onboarding, prompt training room, billing, and invoice generation already built. |
