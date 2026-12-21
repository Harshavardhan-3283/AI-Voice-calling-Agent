# 🎙️ Agent Voice AI CRM Portal
### Enterprise SaaS Platform for Telugu AI Voice Calling Agent & Conversation Intelligence

A modern, high-performance SaaS CRM operations portal designed specifically to monitor, analyze, and optimize **Autonomous AI Voice Agents** calling leads in **Telugu (`te-IN`)**, qualifying requirements, answering questions from knowledge bases, scheduling appointments, and executing seamless warm transfers to human specialists.

---

## 🚀 Key Highlights & Philosophy

> **"Your AI is doing the calling. This dashboard shows exactly what it is doing."**

Unlike traditional sales pipeline CRMs, this portal is purpose-built as an **AI Operations & Telemetry Intelligence Platform**:
* **Autonomous AI Caller First**: Primary handling is always the AI Agent; human involvement is cleanly tracked as escalations/transfers.
* **Unified Single-Call Multi-Segment Architecture**: When an AI transfers a call to a human operator, it remains **one single `call_session` record** with contiguous `conversation_segments` (`AI` → `TRANSFER` → `HUMAN`).
* **Lead Calling Attempts Model**: Leads have multiple independent call sessions (`Attempt #1 No Answer` → `Attempt #2 Busy` → `Attempt #3 AI Conversation` → `Appointment Booked`), preserving accurate conversion analytics.
* **Accurate Appointment Journey Attribution**:
  * 🤖 `AI Booked`
  * 🔄 `AI Conversation → Human → Appointment`
  * 👤 `Human Follow-up → Appointment`
* **Interactive Live Call Simulator (`● LIVE`)**: Test real-time Telugu dialogue streaming, live acoustic timers (`Call Duration`, `AI Time`, `Customer Time`), visible actor transitions (`🤖 AI` → `🔄 TRANSFERRING` → `👤 HUMAN`), and immediate WebSocket dashboard telemetry updates.
* **Professional Audio Engine**: Interactive canvas waveform seeking, playback rate multiplier (`0.75x` to `2.0x`), volume control, secure authenticated signed recording URLs, and real-time Telugu transcript synchronization.

---

## 🏛️ System Architecture

```
                                  AI VOICE CRM PORTAL
                                           │
                    ┌──────────────────────┼──────────────────────┐
                    │                      │                      │
                  LEADS                  CALLS               APPOINTMENTS
                    │                      │                      │
                    │                ┌─────┴─────┐                │
                    │                │           │                │
                    │               AI         HUMAN              │
                    │                │           ↑                │
                    │                └──TRANSFER─┘                │
                    │                      │                      │
                    └──────────── CONVERSATION SEGMENTS ──────────┘
                                           │
                                 AUDIO + TRANSCRIPT
                                           │
                                  AI INTELLIGENCE
                                (Intent, Budget, Quality)
                                           │
                                ┌──────────┴──────────┐
                                │                     │
                             ANALYTICS             OUTCOMES
                                                      │
                                           Appointment / Callback /
                                           Qualified / Not Interested
```

---

## 📊 Core Dashboard Metrics

| Category | Primary Metric | Purpose & Definition |
|---|---|---|
| **Calls** | **1,842 Total Calls** | Total outbound calls initiated by AI Voice caller |
| | **1,800 Answered** | Calls connected to a lead |
| | **42 Failed / Unanswered** | Telephony timeouts or busy signals |
| **AI Performance** | **1,426 AI Completed** | Calls 100% resolved autonomously without human intervention |
| | **186 AI → Human Transfers** | Warm transfers initiated with full conversational context |
| | **77.4% AI Resolution Rate** | AI Completed / Total Connected AI-participated calls |
| | **4m 32s Avg Call Duration** | Average conversation length |
| **Conversation** | **8,025 Total Minutes** | Total voice engagement time |
| | **4,821m AI Speaking (60.1%)** | Active AI speaking telemetry |
| | **3,204m Customer (39.9%)** | Active customer listening & responses |
| **Outcomes** | **248 Appointments Booked** | Product demos & site visits confirmed |
| | **412 Qualified Leads** | High & medium intent prospects identified |

---

## 🛠️ Tech Stack

* **Backend**: Python 3.14+, **FastAPI**, **SQLAlchemy ORM** (PostgreSQL for local and production CRM deployments; SQLite only when explicitly selected for isolated tests), **Pydantic v2**, **WebSockets**, **Asyncio**
* **Frontend**: **React 18/19**, **TypeScript**, **Vite**, **Tailwind CSS**, **Lucide Icons**, **Recharts**
* **Design Aesthetic**: Minimal, dark/light enterprise monochrome (Linear / Vercel / Stripe design language)

---

## ⚡ Quickstart Guide

### 1. Run the Backend API & WebSocket Server
```bash
cd backend
# Install dependencies
pip install -r requirements.txt

# Run server (starts on http://localhost:8000)
python run.py
```
* Interactive Swagger API Docs: `http://localhost:8000/docs`
* Health Check: `http://localhost:8000/health`
* Live WebSocket Telemetry: `ws://localhost:8000/ws/live-calls`

### 2. Run the Frontend Dashboard
```bash
cd frontend
# Install dependencies
npm install

# Run Vite dev server (starts on http://localhost:3000)
npm run dev
```

---

## 📡 REST API Reference

* `GET /api/v1/analytics/overview`: Dashboard KPI metrics
* `GET /api/v1/analytics/ai-performance`: Deep-dive AI resolution trends, funnel & transfer reasons
* `GET /api/v1/calls`: List call sessions with filters (`🤖 AI Completed`, `🔄 AI → Human`, etc.)
* `GET /api/v1/calls/{id}`: Detailed call session with segments, transcripts, and intelligence
* `GET /api/v1/calls/{id}/recording`: Authenticated temporary signed audio playback URL
* `GET /api/v1/calls/{id}/transcript`: Spoken Telugu messages with timestamps and English translations
* `POST /api/v1/calls/{id}/transfer`: Programmatic human transfer trigger
* `GET /api/v1/leads`: Lead directory with call attempt counts & appointment indicators
* `GET /api/v1/leads/{id}/timeline`: Chronological journey timeline across all attempts
* `GET /api/v1/appointments`: Appointments with journey attribution (`AI_BOOKED`, `AI_TRANSFERRED_HUMAN`, `HUMAN_FOLLOWUP`)
* `GET /api/v1/agent/config`: Telugu Sales Agent prompts, greetings, allowed hours & rules
* `GET /api/v1/agent/knowledge`: RAG Knowledge Base documents & FAQs
* `WS /ws/live-calls`: Real-time bi-directional telemetry stream & simulator

---

## 📝 License
Proprietary & Confidential - Built for Agent.
