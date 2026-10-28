# Vobiz Test Call Runbook (Vobiz bidirectional stream path)

Protocol facts and sources: [vobiz-stream.md](vobiz-stream.md). Variable values live in `.env` only; every
command below prints names, statuses and last-4 digits, never values.

## 1. Account

1. Sign up at https://console.vobiz.ai. The dashboard shows the **Auth ID** (`MA_...`) and **Auth Token**.
2. Complete KYC (console -> KYC; Aadhaar + PAN for individuals, PAN + GST for companies; about 2 minutes).
   Only India-registered businesses can rent Indian numbers and make IN-to-IN calls.
3. Buy or note your Vobiz India number. A new number needs about 2 minutes before it works as caller ID.
4. **Small credit (about Rs 25):** before calling, check the per-minute rate and the number's monthly fee in the
   console. The docs' pricing pages say Rs 0.65/min both ways + GST (not confirmed for your account). A 2-minute
   test then costs about Rs 1.5. `live_readiness.py` prints the available balance and fails below Rs 5.
5. Trial accounts are outbound-only: inbound calls (section 9) need a verified account and a non-trial number.

## 2. Environment variables (`.env`, names only)

`TELEPHONY_PROVIDER=vobiz_stream`, `VOBIZ_AUTH_ID`, `VOBIZ_AUTH_TOKEN`, `VOBIZ_FROM_NUMBER` (E.164),
`VOBIZ_TEST_TO_NUMBER` (your phone, E.164), `DIAL_ALLOWLIST` (exactly that one number), `PUBLIC_API_URL`,
`PUBLIC_STREAM_URL`, `SARVAM_API_KEY`. Optional: `VOBIZ_WEBHOOK_SECRET` (inbound, section 9),
`VOBIZ_REQUIRE_SIGNATURE=1` (reject unsigned callbacks), `VOBIZ_API_TIMEOUT_MS`.

## 3. Start the stack and both tunnels

The CRM frontend (Vite) also uses port 3000. Run the voice API on **3001**, point the stream server and the API
tunnel at 3001, and make sure nothing else answers on that port.

```
docker compose -f infra/docker-compose.yml up -d
npm --prefix api run migrate && npm --prefix api run seed:phone-numbers   # adds VOBIZ_FROM_NUMBER (inbound + outbound)

# terminal 1: API
cd api && PORT=3001 npm run dev
# terminal 2: stream server (port 8765)
API_BASE_URL=http://127.0.0.1:3001 agent/.venv/bin/python -m agent.exotel_stream --host 127.0.0.1 --port 8765
# terminals 3 and 4: tunnels
cloudflared tunnel --url http://localhost:3001   # https URL -> PUBLIC_API_URL
cloudflared tunnel --url http://localhost:8765   # https URL -> PUBLIC_STREAM_URL
```

After changing `PUBLIC_API_URL` / `PUBLIC_STREAM_URL`, restart the API and the stream server. Quick-tunnel URLs
change on every cloudflared restart.

Check both tunnels (9.10: a dead tunnel makes Vobiz drop the call with 7011 "Error Reaching Answer URL" or a
stream that never connects):
```
curl -s "$PUBLIC_STREAM_URL/healthz"   # {"status": "ok", "service": "exotel_stream", ...}
curl -s "$PUBLIC_API_URL/health"       # {"status": "ok", ...}
agent/.venv/bin/python scripts/live_readiness.py --provider vobiz
```
All items must be PASS. The calling-window line is INFO only.

## 4. Vobiz console (outbound needs nothing here)

Outbound calls carry their own `answer_url`, `ring_url` and `hangup_url` in the Make Call request. Nothing needs
setting up in the console for the outbound test.

## 5. Place the outbound test call

```
agent/.venv/bin/python scripts/vobiz_test_call.py
```
The script refuses unless `VOBIZ_TEST_TO_NUMBER` is the single number on `DIAL_ALLOWLIST` and
`TELEPHONY_PROVIDER=vobiz_stream`. It runs the normal dial gate with the clock set to 12:00 IST, so **only the
calling-window check is bypassed** (allowed because it calls only your own allowlisted phone). Allowlist, DNC,
attempt cap, concurrency and the credit block still apply. It prints the Vobiz call id, the status and next steps.
If you do not answer, the normal retry rule applies (a redial about 2 hours later, if the dialer worker runs and
the time is inside the window).

## 6. What you will hear

The phone rings from your Vobiz number. On answer, Maya greets you in Telugu. The first sentence says it is an AI
assistant (AI disclosure); with `RECORD_CALLS=true` the recording notice follows. Ask about flats and book a site
visit. Say goodbye; the agent ends the call (stream `stop`, then Vobiz hangs up).

## 7. What to look for in the logs

- API: `[Vobiz Webhook]` lines; `vobiz_dial_initiated`, `call_answered`, `stream_started`, `call_telephony_summary`
  events in `call_events`. `WARN rejected` = a webhook failed authentication (HTTP 403).
- Stream server (`agent/logs/worker.log`): `WebSocket connection established (vobiz)`, `Vobiz stream status
  StartStream`, per-turn `[Latency] ... caller_end_to_first_agent_audio_ms=`, and at the end `[Latency] ...
  median_ms= max_ms=`. `Mark timeout ... playback treated as finished` = a playedStream did not arrive (handled
  after 5 s). `stream secret missing or wrong. Closing 1008` = the stream token did not match.
- Vobiz console -> Voice -> Logs -> Calls: hangup cause per call. 8011 = invalid answer XML, 7011 = answer URL
  unreachable (tunnel), 2070 = media anchoring (both call legs must stay in India), 1010 = out of credits.

## 8. Authentication and the IP allowlist

Webhooks: a present `X-Vobiz-Signature-V3/V2` must match the auth token, and outbound URLs carry a per-call token
that is always checked. Streams: the per-call token in the stream URL / `extraHeaders`. Optional, not required:
restrict the stream server to Vobiz's WebSocket media fleet with
`EXOTEL_STREAM_ALLOWED_CIDRS=3.110.99.6/32,65.1.145.87/32,13.234.214.51/32,13.200.197.87/32,13.202.13.57/32,18.96.230.96/28,18.96.230.112/28,18.96.230.208/29,18.96.232.168/29`
and `EXOTEL_STREAM_TRUST_PROXY=1` behind a tunnel. The list can change (docs: concepts/ip-whitelisting).

## 9. Inbound test (verified account, non-trial number)

1. Generate a secret: `openssl rand -hex 24`, and put it in `.env` as `VOBIZ_WEBHOOK_SECRET`.
2. Console -> Applications -> create an application: **Answer URL**
   `<PUBLIC_API_URL>/webhooks/vobiz/answer?key=<secret>` (POST), **Hangup URL**
   `<PUBLIC_API_URL>/webhooks/vobiz/status?key=<secret>` (POST).
3. Attach `VOBIZ_FROM_NUMBER` to the application (number settings; easy to miss).
4. Call your Vobiz number from your phone. Inbound calls have no calling-hours or allowlist rule; an unknown "to"
   number gets a short apology and hang-up, a DNC caller or full capacity gets the Telugu apology.

## 10. Switch back to Twilio or Exotel

Set `TELEPHONY_PROVIDER=twilio_stream` (docs/telephony/twilio-test-call.md) or `exotel_stream` (docs/telephony/first-live-call.md),
restart the API. The stream server serves `/exotel/stream`, `/twilio/stream` and `/vobiz/stream` at the same time.
