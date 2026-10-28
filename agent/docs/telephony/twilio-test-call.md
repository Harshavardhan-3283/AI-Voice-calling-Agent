# Twilio Test Call Runbook (Twilio Media Streams Path)

Owner runbook for live inbound and outbound test calls to the owner's verified phone via Twilio Media Streams.
Production telephony for Indian customers remains an Indian carrier (Exotel); this path provides an immediate live testing platform and secondary provider.

Never print or paste secret values. Only the number in `DIAL_ALLOWLIST` may be called.

---

## 1. Twilio Account Prerequisites
1. **Free Trial Account**: Sign up at [twilio.com](https://www.twilio.com). No credit card required. Free trial accounts include 75 call minutes.
2. **Auto-Assigned Number**: Twilio assigns one trial phone number (e.g. US +1 number, `TWILIO_FROM_NUMBER`).
3. **Verified Caller IDs**: Trial accounts can call and receive calls **only** with verified phone numbers.
   - The sign-up phone number is verified automatically.
   - You can verify up to 5 numbers in the Twilio Console (**Phone Numbers -> Manage -> Verified Caller IDs**) via SMS verification.
   - `TWILIO_TEST_TO_NUMBER` must be one of these verified numbers.

## 2. Environment Variables (.env, names only)

| Variable | Description / Purpose |
|---|---|
| `TELEPHONY_PROVIDER` | Set to `twilio_stream` to make Twilio the active telephony provider |
| `TWILIO_ACCOUNT_SID` | Twilio Account SID (`AC...`) |
| `TWILIO_AUTH_TOKEN` | Twilio Auth Token (used for API Basic auth, webhook signatures and stream authentication) |
| `TWILIO_FROM_NUMBER` | Your assigned Twilio phone number in E.164 format (e.g. `+12055550100`) |
| `TWILIO_TEST_TO_NUMBER` | The owner's verified phone number in E.164 format (e.g. `+919876543210`) |
| `DIAL_ALLOWLIST` | Must contain **exactly one number**, identical to `TWILIO_TEST_TO_NUMBER` |
| `PUBLIC_API_URL` | Public HTTPS tunnel URL to the API service on port 3000 |
| `PUBLIC_STREAM_URL` | Public HTTPS/WSS tunnel URL to the stream server on port 8765 |

## 3. Start the Stack and Public Tunnels

Start all backend services:
```bash
scripts/run-local.sh            # Starts Postgres, Redis, runs migrations, seeds, API, worker, stream server
scripts/run-local.sh status     # Confirm all processes report UP
```

Open two public tunnels (one for API port 3000, one for Stream server port 8765), for example using cloudflared:
```bash
cloudflared tunnel --url http://localhost:3000     # Update PUBLIC_API_URL in .env with the https:// URL
cloudflared tunnel --url http://localhost:8765     # Update PUBLIC_STREAM_URL in .env with the https:// URL
```

## 4. Configure Inbound Voice Webhook in Twilio Console

For incoming calls to reach the agent:
1. Open the [Twilio Console](https://console.twilio.com).
2. Go to **Phone Numbers -> Manage -> Active numbers** and click your Twilio phone number.
3. Under **Voice Configuration**:
   - In **"A CALL COMES IN"**, select **Webhook**.
   - URL: `https://<PUBLIC_API_URL host>/webhooks/twilio/voice`
   - HTTP Method: `HTTP POST`
4. Click **Save Configuration**.

## 5. Live Readiness Gate

Run the automated readiness check before placing any call:
```bash
agent/.venv/bin/python scripts/live_readiness.py --provider twilio
```

Every item must report `PASS`:
- Required variables present
- Read-only Twilio login check (`GET Accounts/{Sid}.json` -> HTTP 200)
- `TWILIO_FROM_NUMBER` is among account's phone numbers
- `TWILIO_TEST_TO_NUMBER` is among verified caller IDs
- `DIAL_ALLOWLIST` contains exactly one number
- `TELEPHONY_PROVIDER` is `twilio_stream`
- `PUBLIC_STREAM_URL` answers `/healthz`
- `PUBLIC_API_URL` answers `/health`
- No provider credit block

No live call should be placed while any item fails.

## 6. Place the Live Outbound Test Call

Run the single test call command:
```bash
agent/.venv/bin/python scripts/twilio_test_call.py
```

- **Compliance gate policy**: The dialer compliance gate is bypassed **only for the calling window (09:00 - 21:00 IST)**, because this script calls exclusively the owner's allowlisted phone (`TWILIO_TEST_TO_NUMBER`). Allowlist and Do Not Call (DNC) checks are strictly enforced.

## 7. What You Will Hear on the Phone

1. Your phone (`TWILIO_TEST_TO_NUMBER`) will ring showing `TWILIO_FROM_NUMBER`.
2. When you answer:
   - **Trial Notice (UNVERIFIED)**: Twilio trial accounts play a short announcement ("You have a trial account...").
   - **Key Press (UNVERIFIED)**: Twilio may ask you to press any digit to connect the call. If prompted, press any key.
3. Once connected, Maya speaks the mandatory Telugu greeting:
   > "నమస్కారం! నేను ఆరుణ్య డెవలపర్స్ నుండి మాట్లాడుతున్న AI అసిస్టెంట్ మాయను. వెన్నెల హైట్స్ ప్రాజెక్ట్ గురించి తెలుసుకోవడానికి ఆసక్తి చూపినందుకు ధన్యవాదాలు. మీకు 2 BHK కావాలా లేక 3 BHK కావాలా?"
4. Converse naturally with Maya (e.g. ask about pricing, location, or schedule a site visit).
5. Interrupt Maya (barge-in): speaking will immediately halt Maya's speech via Twilio `clear` event.

## 8. What to Look for in the Logs

- **Agent Stream Logs (`agent/logs/stream.log`)**:
  - `WebSocket connection established (twilio)`
  - Frame delivery: 20 ms frames (160 mu-law bytes each)
  - Barge-in: `clear` message sent
  - Turn latency: `[Latency] call=... turn=N caller_end_to_first_agent_audio_ms=...`
- **API Logs (`api/logs/api.log`)**:
  - `twilio_dial_initiated` event recorded with call SID
  - Status callbacks received with valid signature (`ringing`, `in-progress`, `completed`)
  - Billed seconds extracted and call outcome recorded

## 9. Inbound Live Test

1. Dial `TWILIO_FROM_NUMBER` from your verified phone (`TWILIO_TEST_TO_NUMBER`).
   *(Note: Inbound calls to a trial number must originate from a verified caller ID.)*
2. Twilio invokes `POST /webhooks/twilio/voice`, which returns bidirectional `<Connect><Stream>` TwiML.
3. Maya answers with the inbound greeting and assists you.

## 10. How to Switch Back to Exotel

To switch the active provider back to Exotel without code changes:
1. In `.env`, change:
   ```env
   TELEPHONY_PROVIDER=exotel_stream
   ```
2. Restart the stack (`scripts/run-local.sh`).
   All Exotel settings and routes remain intact.
