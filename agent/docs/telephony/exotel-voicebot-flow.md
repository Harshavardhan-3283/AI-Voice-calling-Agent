# Exotel Voicebot Applet Flow Setup

How to configure the Exotel App Bazaar flows for the Telugu real-estate voice agent (stream path).
Two flows are used: one for inbound calls to the ExoPhone and one that outbound API calls connect to.

Sources (opened 2026-10-19): developer.exotel.com/docs/agentstream/websocket-protocol,
docs.exotel.com/exotel-agentstream/voicebot-applet, developer.exotel.com/docs/voice-v1/api-reference/outgoing-call-to-flow,
developer.exotel.com/docs/voice-v1/api-reference/call-details ("Status Callback Webhook").
Note: the URLs `.../agentstream/stream-voicebot-applet` and `.../voice-v1/api-reference/status-callback` return 404 today.

---

## 1. Flows

```
Inbound:   caller dials ExoPhone ──► [Greeting (optional, shortest audio)] ──► [Voicebot] ──► [Hangup]
                                                                                  └─ on failure ─► [Connect to sales phone]
Outbound:  POST Calls/connect (From=lead, CallerId=ExoPhone, Url=<outbound flow>)
           lead answers ──► [Voicebot ?direction=outbound] ──► [Hangup]
```

The agent itself speaks the greeting with the AI disclosure in its first sentence; the Exotel Greeting
applet is not needed for that.

### Greeting applet (inbound, optional)
- Audio played by the Greeting applet plays **before** the agent's AI disclosure
  ("నేను ఆరుణ్య డెవలపర్స్ నుంచి మాయ, ఏఐ అసిస్టెంట్ని") and adds delay before the caller can talk to the agent.
- If App Bazaar requires it, use the shortest audio possible (a short silence clip, or under 1 second).
  Do not repeat the AI disclosure or a long welcome here.
- Open question to Exotel: "Is the Greeting applet required, and can it be silent?" (docs/telephony/exotel-questions.md, Q7).

---

## 2. Voicebot applet settings

| Setting | Inbound flow | Outbound flow |
|---|---|---|
| URL | `wss://<USER>:<PASS>@<public-host>/exotel/stream` | `wss://<USER>:<PASS>@<public-host>/exotel/stream?direction=outbound` |
| Auth | Basic: Exotel sends `Authorization: Basic base64(USER:PASS)` from the `user:pass@` part of the URL | same |
| Audio | 8 kHz default (no `sample-rate` parameter needed) | same |

- `<USER>`/`<PASS>` are `EXOTEL_STREAM_USERNAME`/`EXOTEL_STREAM_PASSWORD`: stream-only credentials, so the Exotel
  API key never appears in the applet URL. (Without them the server falls back to `EXOTEL_API_KEY`/`EXOTEL_API_TOKEN`
  and logs a warning.) Optional extra: `EXOTEL_STREAM_ALLOWED_CIDRS` with Exotel's IP ranges (ask hello@exotel.com).
- `<public-host>` is the tunnel or server host in `PUBLIC_STREAM_URL`. **If the tunnel URL changes, update the
  Voicebot applet URL in both flows** (scripts/live_readiness.py fails the public-URL item until it answers).
- Custom parameters: query parameters on the applet URL (max 3, total 256 characters) arrive in
  `start.custom_parameters`. The only one used is `direction=outbound` on the outbound flow. Do not put secrets there.

### How a stream is linked to a call (R6.3)
- **Outbound**: the dialer creates the `calls` row first, then calls the connect API with `CustomField=<call id>`.
  The response `Call.Sid` is stored as `calls.provider_call_id`. The stream's `start.call_sid` is matched to it
  (POST /internal/calls/stream-start). `direction=outbound` makes the server wait up to `EXOTEL_LINK_WAIT_SECONDS`
  for that link instead of treating the stream as inbound. Phone numbers are never used for linking.
  Status callbacks are matched by `CallSid`, or by `CustomField` (= call id) if the Sid is not stored yet.
- **Inbound**: `start.to` selects the tenant and agent from `phone_numbers`; unknown numbers hear a short apology.

---

## 3. Step-by-step (App Bazaar)

1. **Create the inbound flow** `Telugu-Voicebot-Inbound`: (optional Greeting) → Voicebot (inbound URL) → Hangup.
   On the Voicebot failure branch, add a Connect applet to the sales team's phone.
2. **Create the outbound flow** `Telugu-Voicebot-Outbound`: Voicebot (outbound URL with `?direction=outbound`) → Hangup.
   Note its app id; set `EXOTEL_FLOW_URL=http://my.exotel.com/<EXOTEL_ACCOUNT_SID>/exoml/start_voice/<app_id>`.
3. **Assign the inbound flow** to the ExoPhone (ExoPhones → number → flow). Seed the number:
   `npm --prefix api run seed:phone-numbers` (reads `EXOTEL_CALLER_ID` and `EXOTEL_INBOUND_NUMBERS`).
4. Run `agent/.venv/bin/python scripts/live_readiness.py` until every item passes.

---

## 4. Behaviour of the stream server

1. **Greeting**: chosen by direction and lead source; the AI disclosure is in the first sentence; not interruptible.
   Inbound template:
   ```text
   నమస్తే అండి, నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. మీరు {project_name} గురించి అడగడానికి కాల్ చేశారా అండి?
   ```
2. **Rejections** (short fixed apology, then close with 1000; outcome recorded by the API):
   unknown "to" number, DNC caller (`క్షమించండి, మీ నంబర్ మా కాల్ జాబితాలో లేదు. ధన్యవాదాలు.`), concurrency full.
   1013 is not used because the WebSocket errors page marks 1012-1013 as "Transient - retry".
3. **Audio sent to Exotel**: base64 raw PCM 16-bit 8 kHz mono, chunks of at least 3,200 bytes, at most 100,000
   bytes, always a multiple of 320 bytes (the last chunk of an utterance is padded with silence). A `mark` follows
   each utterance; Exotel echoes it when playback reaches it. Barge-in sends `clear`.
4. **Stop**: `stop.reason` `callended` → outcome `caller_hung_up`; `stopped` → `completed`. The call is finalized once.
