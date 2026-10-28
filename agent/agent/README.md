# Voice Agent Worker (`/agent`)

A Telugu-first conversational AI voice agent worker built using Python 3.11 and the **LiveKit Agents 1.x** framework. It connects real-time caller audio to **Sarvam AI** speech services and an OpenAI-compatible conversational LLM, designed specifically for Indian real estate sales qualification.

---

## 1. Official Documentation Grounding

The worker implementation is grounded strictly in current official documentation:

### LiveKit Agents (Python 1.x)
- **Agent Architecture & Session Lifecycle**: [`livekit.agents.AgentSession`](https://docs.livekit.io/agents/build/) — Manages audio pipelines, user speech detection, transcription, generation, and synthesis.
- **Turn Detection & VAD**: [Turn Handling Guide](https://docs.livekit.io/agents/build/turns/) — Uses `silero.VAD.load()` paired with configurable `min_endpointing_delay` and `max_endpointing_delay`.
- **Barge-in / Interruption Handling**: [Interruptions](https://docs.livekit.io/agents/build/interruptions/) — Truncates agent speech playback immediately upon caller speech, respecting `min_interruption_duration` to filter brief coughs/background noises.
- **Metrics & Telemetry**: [Agent Metrics](https://docs.livekit.io/agents/build/metrics/) — Captures `EOUMetrics` (End of Utterance), `LLMMetrics` (TTFT, tokens), `TTSMetrics` (TTFB, characters), and `InterruptionMetrics`.
- **Function Tools**: [Tools](https://docs.livekit.io/agents/build/tools/) — Typed `@function_tool` decorators mapped directly to `/api/internal/calls/:id/actions`.
- **Playground Testing**: [Testing & Console](https://docs.livekit.io/agents/build/testing/) — Running `python main.py dev` connects to LiveKit Cloud / Server and allows interactive testing via the LiveKit Agents Playground.

### Sarvam AI APIs & Official LiveKit Plugin
- **Streaming STT**: [Sarvam Realtime Speech-to-Text](https://docs.sarvam.ai/api-reference-speech-to-text-streaming) — Saaras streaming WebSocket STT supporting Telugu (`te-IN`) with natural English code-switching. Audio streams continuously throughout the call for low-latency barge-in.
- **Chat Completions API**: [Sarvam Chat API](https://docs.sarvam.ai/api-reference-chat-completions) — Sarvam's API is OpenAI-compatible (`https://api.sarvam.ai/v1`). We use `sarvam-105b-conversations` which has reasoning turned OFF, streams tokens immediately with low time-to-first-token (TTFT), and supports standard tool calling.
- **Streaming TTS**: [Sarvam Bulbul v3 Streaming](https://docs.sarvam.ai/api-reference-text-to-speech-streaming) — Low-latency neural speech synthesis. Supports voices (`ananya`, `shreya`) and native sample rate selection (`16000` for browser tests, `8000` for telephony).
- **Official LiveKit Plugin**: Uses `livekit-plugins-sarvam` (`sarvam.STTStreaming` and `sarvam.TTS`) alongside `livekit-plugins-openai` for LLM completions.

---

## 2. Worker Architecture & Pipeline

```text
Caller Mic Audio
       │
       ▼
 ┌───────────┐      Speech Activity
 │ Silero VAD│ ────────────────────────┐
 └───────────┘                         │
       │                               ▼
       │ Continuous Audio        ┌──────────────┐
       ▼                         │ Turn & EOU   │
 ┌───────────┐                   │ Detection    │
 │Sarvam STT │                   └──────────────┘
 │(Streaming)│                         │
 └───────────┘                         ▼
       │ Transcript             ┌──────────────┐
       └───────────────────────▶│AgentSession  │◀─── System Prompt (from DB)
                                └──────────────┘     + Project Facts
                                       │
                                       ▼
                               ┌───────────────┐
                               │  Sarvam LLM   │ (streaming tokens,
                               │ (Conversations│  reasoning OFF)
                               └───────────────┘
                                       │ Sentence-by-sentence stream
                                       ▼
                               ┌───────────────┐
                               │ Normalizer    │ (Pass-through hook for Prompt 5)
                               └───────────────┘
                                       │
                                       ▼
                               ┌───────────────┐
                               │ Sarvam Bulbul │ (Bulbul v3 streaming TTS)
                               │      TTS      │
                               └───────────────┘
                                       │ Audio packets
                                       ▼
                               Caller Speaker
```

### Key Components

- **`agent/main.py`**: The LiveKit worker entrypoint. Reads room metadata (`call_id`), fetches full call context from `/internal/calls/:id/context`, initializes the agent session, speaks the mandatory AI disclosure greeting, and handles lifecycle events.
- **`agent/providers/`**: Pluggable provider abstractions (`base.py`) and Sarvam AI implementations (`sarvam.py`).
- **`agent/tools.py`**: Function tools (`book_site_visit`, `request_callback`, `mark_not_interested`, `add_to_dnc`, `end_call`) executing live updates to `/internal/calls/:id/actions`.
- **`agent/normalizer.py`**: Pass-through text transformation hook before TTS (phonetic numeral/currency expansion arrives in Prompt 5).
- **`agent/audio_cache.py`**: Pre-rendered audio caching hook (disk-backed audio playback arrives in Prompt 6).
- **`agent/safety.py`**: Silence detection timer (asks *"హలో అండి, వినిపిస్తుందా?"* after 8s silence, ends with `no_response` after two unanswered prompts) and hard call duration cap (360s).
- **`agent/metrics_tracker.py`**: Telemetry tracker measuring:
  - Turn latency: `end_of_caller_speech` ➔ `stt_final` ➔ `llm_first_token` ➔ `tts_first_audio_byte` ➔ `total`.
  - Barge-in timing: Verifies agent speech ceases within 300 ms.
  - Financial cost accounting: Tracks STT audio seconds, LLM tokens, and TTS characters against configured unit rates.

---

## 3. Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `LIVEKIT_URL` | - | LiveKit server or Cloud WebRTC URL (`wss://...`) |
| `LIVEKIT_API_KEY` | - | LiveKit API Key |
| `LIVEKIT_API_SECRET` | - | LiveKit API Secret |
| `SARVAM_API_KEY` | - | Sarvam AI API secret key |
| `API_BASE_URL` | `http://localhost:3000` | Base URL for internal API service |
| `INTERNAL_API_TOKEN` | - | Secret token passed in `x-internal-token` header |
| `LLM_MODEL` | `sarvam-105b-conversations` | Primary LLM model identifier |
| `LLM_FALLBACK_MODEL` | `sarvam-105b-conversations` | Secondary LLM model if primary fails/times out |
| `LLM_TIMEOUT_MS` | `2500` | Timeout in ms before switching to fallback LLM |
| `TTS_VOICE` | `ananya` | Sarvam Bulbul v3 speaker voice |
| `TTS_SAMPLE_RATE` | `16000` | Audio sample rate (`16000` for browser, `8000` for telephony) |
| `NOISE_CANCELLATION` | `bvc` | Noise cancellation mode: `bvc` (browser), `telephony`/`sip` (calls), `none` (off) |
| `ECHO_WINDOW_SECONDS` | `10.0` | Rolling window of recent agent utterances to compare caller transcripts against |
| `ECHO_SIMILARITY_THRESHOLD` | `0.6` | Ratio of caller words matching agent speech to classify turn as echo |
| `ECHO_MIN_CONSECUTIVE_WORDS`| `3` | Minimum consecutive words in order to flag as echo run |
| `MIN_ENDPOINTING_DELAY` | `0.8` | Minimum silence in seconds before declaring caller turn finished |
| `MAX_ENDPOINTING_DELAY` | `3.0` | Maximum silence delay before finalizing turn |
| `MIN_INTERRUPTION_WORDS` | `2` | Minimum caller words required to interrupt active agent speech |
| `MIN_INTERRUPTION_DURATION`| `0.6` | Minimum caller speech duration in seconds required to interrupt active agent speech |
| `SILENCE_TIMEOUT_SECONDS` | `8.0` | Inactivity interval before agent prompts the caller |
| `MAX_CALL_SECONDS` | `360` | Maximum total call duration before polite disconnection |
| `SARVAM_STT_RATE_PER_HOUR`| `27.0` | Sarvam STT rate in INR per hour |
| `SARVAM_LLM_INPUT_RATE_PER_M`| `15.0` | Sarvam LLM rate in INR per 1M input tokens |
| `SARVAM_LLM_OUTPUT_RATE_PER_M`| `50.0` | Sarvam LLM rate in INR per 1M output tokens |
| `SARVAM_TTS_RATE_PER_10K_CHARS`| `1.0` | Sarvam Bulbul v3 rate in INR per 10k characters |

---

## 4. Setup & Running

### Prerequisites
- Python 3.11 installed (`python3.11 --version`)
- Node.js API service running on `http://localhost:3000`

### 1. Create Virtual Environment & Install Dependencies
```bash
cd agent
python3.11 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Lint & Verify Code Style
```bash
./.venv/bin/ruff check .
```

### 3. Run Unit Tests
```bash
PYTHONPATH=.. ./.venv/bin/pytest tests/ -v
```

---

## 5. Browser Testing Guide (LiveKit Agents Playground)

Follow these steps to conduct an interactive 2-minute Telugu voice conversation from your browser microphone:

### Step 1: Start Supporting Infrastructure
Ensure Postgres and Redis are running:
```bash
docker compose -f infra/docker-compose.yml up -d
```

### Step 2: Start the API Service
In terminal 1:
```bash
cd api
npm run dev
```
Verify the API is healthy at `http://localhost:3000/health`.

### Step 3: Start the Voice Agent Worker in Dev Mode
In terminal 2:
```bash
cd agent
source .venv/bin/activate
python main.py dev
```
The worker will connect to LiveKit and register itself as ready for incoming jobs.

### Step 4: Create a Test Call
In terminal 3, create a test call row and LiveKit room:
```bash
curl -X POST http://localhost:3000/internal/test-calls \
  -H "Content-Type: application/json" \
  -H "x-internal-token: <your-internal-worker-secret-token>" \
  -d '{
    "lead_name": "Suresh Reddy",
    "phone": "+919999999999",
    "project": "Vennela Heights",
    "source": "website",
    "language_mode": "telugu"
  }'
```

**Expected JSON Response:**
```json
{
  "call_id": "<call-uuid>",
  "lead_id": "<lead-uuid>",
  "room_name": "room-<call-uuid>",
  "livekit_url": "wss://<your-project>.livekit.cloud"
}
```

### Step 5: Connect in Browser
1. Open the [LiveKit Agents Playground](https://agents-playground.livekit.io/).
2. Enter your LiveKit Cloud URL, API Key, and API Secret from `.env`.
3. In the **Room Name** field, enter the `room_name` returned from the API call above (e.g., `room-<call-uuid>`).
4. Click **Connect** and allow microphone access.

### Step 6: Test Conversation & Features
1. **AI Disclosure Greeting**: As soon as audio connects, the agent speaks first with the mandatory AI disclosure:
   > *"నమస్కారం అండి, నేను ఆరున్య డెవలపర్స్ నుండి మాయ మాట్లాడుతున్నాను, AI అసిస్టెంట్ ని. వెన్నెల హైట్స్ ప్రాజెక్ట్ వివరాల కోసం మా వెబ్‌సైట్‌లో ఆసక్తి చూపినందుకు కాల్ చేసాను. ఇది మాట్లాడటానికి సరైన సమయమేనా అండి?"*
2. **Project Inquiries**: Ask about project location, 2BHK/3BHK sizing, base pricing (₹7,600/sq.ft), or possession date (December 2028).
3. **Barge-in**: Speak while the agent is talking. The agent will immediately halt playback within 300 ms and listen to your input.
4. **Site Visit Booking**: Say *"ఈ శనివారం ఉదయం 11 గంటలకి సైట్ విజిట్ ప్లాన్ చేద్దాం"* (Let's plan a site visit this Saturday at 11 AM). The agent will invoke `book_site_visit(date='Saturday', time_slot='11:00 AM')`.
5. **Silence Test**: Remain silent for 8 seconds. The agent will prompt: *"హలో అండి, వినిపిస్తుందా?"*.
6. **Disconnection**: Conclude the call by saying *"థాంక్యూ అండి, బాయ్"*.

### Step 7: Verify Database Records & Metrics
In terminal 3, query the completed call details:
```bash
curl -X GET http://localhost:3000/calls/<call_id>
```
Verify the payload contains:
- `transcript_json`: Full turn-by-turn dialogue history.
- `outcome`: `visit_booked` (or `completed` / `no_response`).
- `cost_stt`, `cost_llm`, `cost_tts`: Accurate non-zero billing amounts calculated from rates.
- Turn latencies logged in `call_events` table (end-of-speech to first audio byte).
