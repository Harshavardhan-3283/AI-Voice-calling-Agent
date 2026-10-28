# First Live Call Runbook (Exotel Voicebot stream path)

Owner runbook for the first real inbound and outbound test calls to the owner's own phone.
The SIP path (LiveKit SIP trunk, `api/src/telephony/exotel.provider.ts`, `docs/telephony/exotel-livekit-sip-setup.md`)
is **not used**; it stays selectable with `TELEPHONY_PROVIDER=exotel` but is not maintained.

Never print or paste secret values. Only the number in `DIAL_ALLOWLIST` may be called.

---

## 1. Account prerequisites (owner / Exotel)
1. KYC approved; Voicebot applet enabled on the account.
2. A non-sandbox ExoPhone for the inbound flow and as outbound caller ID.
3. Credit on the account (outbound calls stop at 0 credit; the dialer pauses with reason `provider_credit`).
4. Written per-minute rate and pulse; set `TELEPHONY_RATE_PER_MINUTE` and `TELEPHONY_BILLING_PULSE_SECONDS`.

## 2. Environment (.env, names only)
| Variable | Meaning |
|---|---|
| `TELEPHONY_PROVIDER` | `exotel_stream` |
| `EXOTEL_ACCOUNT_SID`, `EXOTEL_API_KEY`, `EXOTEL_API_TOKEN`, `EXOTEL_SUBDOMAIN` | Exotel API (`api.in.exotel.com` for Mumbai, `api.exotel.com` for Singapore) |
| `EXOTEL_CALLER_ID` | ExoPhone; seed value for `phone_numbers` |
| `EXOTEL_INBOUND_NUMBERS` | optional extra inbound ExoPhones (comma list) |
| `EXOTEL_FLOW_URL` | `http://my.exotel.com/<sid>/exoml/start_voice/<outbound app id>` |
| `PUBLIC_API_URL` | public https URL of the API (status callbacks go to `/webhooks/telephony/status`) |
| `PUBLIC_STREAM_URL` | public `wss://.../exotel/stream` URL of the stream server |
| `EXOTEL_STREAM_USERNAME`, `EXOTEL_STREAM_PASSWORD` | stream-only Basic-auth pair used in the Voicebot applet URL |
| `DIAL_ALLOWLIST` | exactly one number: the owner's phone |
| `EXOTEL_NO_START_TIMEOUT_SECONDS`, `EXOTEL_API_TIMEOUT_MS`, `EXOTEL_LINK_WAIT_SECONDS` | optional (90 s, 10000 ms, 5 s) |

## 3. Start the stack
```bash
scripts/run-local.sh            # Postgres, Redis, migrations, seeds (incl. phone_numbers), API, worker, stream server
scripts/run-local.sh status     # health lines
```
Tunnels (one for the API on 3000, one for the stream server on 8765), for example:
```bash
cloudflared tunnel --url http://localhost:3000     # -> PUBLIC_API_URL
cloudflared tunnel --url http://localhost:8765     # -> PUBLIC_STREAM_URL (wss://<host>/exotel/stream)
```
Whether Exotel accepts tunnel hostnames is not stated in the docs; a fixed domain avoids flow edits.

## 4. Configure the Exotel flows
Follow `docs/telephony/exotel-voicebot-flow.md`: inbound flow on the ExoPhone, outbound flow with `?direction=outbound`.
**When the tunnel URL changes, update the Voicebot applet URL in both flows and `PUBLIC_STREAM_URL`/`PUBLIC_API_URL`.**

## 5. Readiness gate
```bash
agent/.venv/bin/python scripts/live_readiness.py
```
Every item must print PASS (variables, read-only Exotel login, caller ID and flow URL, `phone_numbers`,
one-number allowlist, provider, tunnel `/healthz`, public API, no credit block, inside 09:00-21:00 IST).
No live call is placed while any item fails.

## 6. Test calls (at most 2 inbound + 2 outbound)
- **Inbound**: call the ExoPhone from the owner's phone. Watch `logs/stream.log` and `logs/api.log`.
  Expect: stream opened, inbound greeting with AI disclosure, replies, `calls` row `direction=inbound`, outcome set.
- **Outbound**: create one lead with the allowlisted number:
  ```bash
  curl -s -X POST http://localhost:3000/webhooks/leads -H "x-api-key: $API_KEY_FOR_WEBHOOKS" \
    -H 'Content-Type: application/json' \
    -d '{"name":"Owner Test","phone":"<allowlisted number>","project":"వెన్నెల హైట్స్","source":"website","consent_text":"owner test"}'
  ```
  Expect: `exotel_stream_dial_initiated`, status callbacks (`answered`, `terminal`), `stream_started`,
  outcome, `call_telephony_summary` with billed seconds and `cost_telephony`.

## 7. What to record
Stream opened (yes/no), greeting heard, transcript (`calls.transcript_json`), delay per turn (`[turn N]` lines in
`logs/stream.log`), final status, status-callback sequence (`call_events` of type `telephony_status_changed`),
billed seconds (`call_telephony_summary`).

## 8. Troubleshooting
| Symptom | Check |
|---|---|
| Worker exits at start | `EXOTEL_CALLER_ID` / `EXOTEL_FLOW_URL` missing (logged by name) |
| `failed` with `provider_credit` | top up, then `scripts/live_readiness.py --clear-credit-block` |
| Call row stays `unknown` | API request timed out; settled by the next callback or after `EXOTEL_NO_START_TIMEOUT_SECONDS` |
| `failed` with `no_start_no_callback` | no stream and no callback: check flow URL, tunnel, `PUBLIC_API_URL` |
| `answered_no_stream` | Exotel completed the call but the stream never started: Voicebot URL/auth in the outbound flow |
| Inbound caller hears "ఈ నంబర్ ప్రస్తుతం సేవలో లేదు" | the ExoPhone is not in `phone_numbers` (run the seed) |
