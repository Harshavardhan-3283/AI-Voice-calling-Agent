# Exotel Voicebot Stream - Local Run Guide

Commands to run and test the Exotel stream path locally. Variable names only; values stay in `.env`.
The process environment wins over `.env` (the stream server loads `.env` with `override=False`).

---

## 1. Whole stack
```bash
scripts/run-local.sh            # Docker (Postgres 5434, Redis), migrations, seed, phone_numbers seed,
                                # API :3000, dialer worker, stream server :8765 (real Sarvam providers)
scripts/run-local.sh --fake     # same, stream server with fake STT/LLM/TTS (no Sarvam cost)
scripts/run-local.sh status     # one health line per service
scripts/run-local.sh stop
```
Logs: `logs/api.log`, `logs/worker.log`, `logs/stream.log`, `logs/migrate.log`.
The worker refuses to start with `TELEPHONY_PROVIDER=exotel_stream` when `EXOTEL_CALLER_ID` or `EXOTEL_FLOW_URL` is missing.

## 2. Stream server alone
```bash
agent/.venv/bin/python -m agent.exotel_stream --port 8765                   # real providers, needs the API
agent/.venv/bin/python -m agent.exotel_stream --fake-providers --port 8765  # fake providers, no database
EXOTEL_STREAM_FAKE_DB=1 agent/.venv/bin/python -m agent.exotel_stream --fake-providers   # fake providers + real API
curl -s localhost:8765/healthz
```
TTS cache (real providers, `EXOTEL_TTS_CACHE=1` default): at start the server warms the 8 kHz
acknowledgement clips in the background (`agent/cache/audio/<voice>_pace<p>_8000hz/`; first start renders
36 short clips with Sarvam once, later starts read them from disk). Greetings that do not contain the lead's
name (inbound, callback) are rendered once per text/voice into `agent/cache/audio/greetings/` and then played
from disk. Cached audio is only used on a call whose voice and pace match. `agent/cache/` is git-ignored.

Fake mode only: `POST /_fake/stt-script {"transcripts": ["..."]}` sets what the fake STT "hears" next.
The fake LLM books a site visit for "శనివారం", requests a callback for "కాల్ చేయండి", gives a long answer for "ధర".

## 3. Fake Exotel (`agent/scripts/fake_exotel.py`)
Imitates the connect-to-flow API (Basic auth), JSON status callbacks, Call Details, `Calls.json`, and the
Voicebot stream (doc-shaped `connected`/`start`/`media`/`mark`/`stop`, mark echo at playback time).
```bash
# One inbound stream (prints a JSON result: greeting bytes, marks, clears, turnaround, chunk errors)
agent/.venv/bin/python agent/scripts/fake_exotel.py inbound --stream-url ws://127.0.0.1:8765/exotel/stream \
  --auth-from-env --from-phone +919000000001 --to-phone <ExoPhone in phone_numbers> \
  --wav agent/tests/fixtures/q1_price.wav --out agent/sim_output/q1.wav

# Long-running fake for outbound (point the provider at it with EXOTEL_REST_API_BASE_URL)
agent/.venv/bin/python agent/scripts/fake_exotel.py serve --port 9090 \
  --outbound-stream-url 'ws://<key>:<token>@127.0.0.1:8765/exotel/stream?direction=outbound'
curl -s -XPOST localhost:9090/_control/scenario -H 'Content-Type: application/json' -d '{"mode":"busy"}'
curl -s localhost:9090/_control/state
```
Scenarios: `answer | no-answer | busy | failed | credit | timeout`, plus `duplicate_callback`, `late_callback`,
`early_callback`, `suppress_callbacks`, and stream options `hangup` (`after_replies | during_greeting |
during_agent_speech`), `barge_in`, `expect_replies`, `wav`, `out_wav`.

## 4. Tests
```bash
cd agent && .venv/bin/pytest -q                       # unit + protocol tests (warnings about un-awaited coroutines fail)
cd api && npx vitest run                              # includes src/__tests__/e2e_exotel.test.ts
cd api && npx vitest run src/__tests__/e2e_exotel.test.ts   # end-to-end only (spawns stream server + fake Exotel)
```
The end-to-end suite needs Docker (Postgres + Redis) and `agent/.venv`.

## 5. Latency with real providers (paid)
```bash
scripts/run-local.sh   # API + phone_numbers seed are needed
agent/.venv/bin/python agent/scripts/measure_stream_latency.py --runs 3 --tts-budget 10
```
Uses the committed fixtures `agent/tests/fixtures/q1_price.wav`, `q2_directions.wav`, `q3_visit_time.wav`;
writes agent audio to `agent/sim_output/r9_*_agent.wav` (git-ignored); caps Sarvam TTS requests.

## 6. Older simulator
`agent/scripts/exotel_sim.py` still works against the stream server for quick checks; prefer `fake_exotel.py`.

## 7. Converting recordings to 8 kHz mono WAV
```bash
ffmpeg -i input.mp3 -ar 8000 -ac 1 -c:a pcm_s16le output_8k.wav
```

## 8. Tunnels
Exotel needs public URLs: one for the API (`PUBLIC_API_URL`, status callbacks) and one for the stream server
(`PUBLIC_STREAM_URL`). Whether Exotel accepts tunnel hostnames is not stated in its docs.
```bash
cloudflared tunnel --url http://localhost:3000
cloudflared tunnel --url http://localhost:8765
```
When a tunnel URL changes, update the Voicebot applet URLs in the Exotel flows; `scripts/live_readiness.py`
fails the public-URL item until the new URL answers `/healthz`.
