# Voice Worker

This folder contains the Python voice runtime for the Telugu-first real-estate calling platform.

## Current call paths

The primary phone path is the custom Vobiz bidirectional WebSocket stream. It uses LiveKit Agents session components with custom audio input/output; it does not require a LiveKit room for Vobiz calls. A separate LiveKit room/SIP entrypoint remains available for browser and SIP scenarios.

```text
Vobiz PSTN
  <-> WSS /vobiz/stream (call_stream/server.py)
  <-> CallStreamSession + 8 kHz audio I/O
  -> Sarvam streaming STT (saaras:v4)
  -> TeluguVoiceAgent: project context, conversation state, tools, Sarvam LLM
  -> response grounding + speech normalization
  -> Cartesia streaming TTS (sonic-3.6 by default)
  -> Vobiz playAudio / clearAudio
```

The answer/status/transfer callbacks and outbound Vobiz calls are handled by the TypeScript service in `../api/`. The worker session and call flow are in `call_stream/session.py`, `call_stream/audio_io.py`, `call_stream/protocols.py`, and `main.py`.

## Provider configuration

- **Phone-session STT:** `CallStreamSession` constructs `SarvamSTTProvider` directly. `STT_PROVIDER` in `agent/.env.example` is informational and does not switch the phone-session STT provider.
- **STT model:** `saaras:v4` is the default; `STT_ENGINE=realtime` selects the retained Saaras v3 realtime path. The phone path uses 8 kHz audio. Language follows the call/Training Room configuration unless `STT_LANGUAGE` overrides it; automatic detection is opt-in.
- **LLM:** Sarvam OpenAI-compatible chat completions; default model is `sarvam-105b-conversations`. `SARVAM_LLM_BASE_URL`, `LLM_MODEL`, `LLM_TIMEOUT_MS`, `LLM_MAX_COMPLETION_TOKENS`, and optional `LLM_FALLBACK_MODEL` configure it.
- **Default TTS:** Cartesia. `CARTESIA_MODEL` controls the Cartesia model and defaults to `sonic-3.6`; `CARTESIA_VOICE*`, `CARTESIA_LANGUAGE`, `CARTESIA_SPEED`, and `CARTESIA_PRONUNCIATION_DICT_ID` control its voice and speech settings.
- **Optional Sarvam TTS:** Set `TTS_PROVIDER=sarvam` to use Bulbul. `TTS_MODEL`, `TTS_VOICE`, `TTS_PACE`, and Sarvam TTS options apply to this path; `TTS_MODEL` does not select Cartesia's model.
- Provider credentials are read from environment variables. Use the matching `agent/.env.example` for variable names; never put real values in source control.

## Conversation behavior

`main.py` builds the system prompt from the call's project-scoped context. `training_spec.py` and `training_grounding.py` carry structured project facts and validate generated claims. `language_controller.py` keeps the configured primary language, Telugu-English code-switching, and explicit language-change requests separate. `speech_normalizer.py` and `normalizer.py` normalize amounts, numbers, dates, times, and selected terms before synthesis. `tools.py` implements booking, callback, transfer, DNC, not-interested, and call-ending actions.

The LiveKit room/SIP entrypoint is also in `main.py`; it is a secondary runtime path and should not be confused with the Vobiz WebSocket phone path.

## Local setup

From the repository root, the documented all-services launcher is:

```bash
docker compose -f agent/infra/docker-compose.yml up -d
agent/scripts/start-all.sh --daemon
```

On Windows, `agent/scripts/start-all.ps1 -WithTunnels` starts local services and development tunnels. Vobiz needs reachable HTTPS callback URLs and a WSS stream URL. Tunnels are for development, not a production deployment.

To run the API and worker separately, follow `agent/README.md`. To run the stream server directly from this folder after configuring the environment and Python dependencies:

```bash
python -m call_stream
```

## Checks

The repository instructions in `AGENTS.md` list the current test commands. Common checks are:

```bash
# from agent/agent
.venv/bin/pytest -q -W error::RuntimeWarning
.venv/bin/ruff check .

# from agent/api
npx vitest run
npx tsc --noEmit
```

The API tests require the isolated voice test database and local Redis described in `agent/infra/docker-compose.yml`. A passing unit suite does not verify live carrier or provider audio quality.
