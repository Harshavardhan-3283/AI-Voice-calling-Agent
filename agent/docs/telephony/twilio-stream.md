# Twilio Media Streams - Protocol Reference (as used by this project)

Pages opened on 2026-10-22: voice/media-streams, voice/media-streams/websocket-messages, voice/twiml/stream,
voice/api/call-resource, usage/webhooks/webhooks-security, usage/security, usage/trials, usage/trials/try-out-voice,
usage/tutorials/how-to-use-your-free-trial-account, voice/api/outgoing-caller-ids,
phone-numbers/api/incomingphonenumber-resource, api/errors/21219, 21215, 20003, 20005.
Facts not stated on an opened page are marked **UNVERIFIED**.

## 1. WebSocket messages from Twilio

| Event | Fields (type) | Read by our code |
|---|---|---|
| `connected` | `event`, `protocol` (string), `version` (string) | `event` only |
| `start` | `event`, `sequenceNumber` (string, "1" first), `streamSid`, `start.streamSid`, `start.accountSid`, `start.callSid`, `start.tracks` (array: inbound/outbound), `start.customParameters` (object), `start.mediaFormat.encoding` (always `audio/x-mulaw`), `start.mediaFormat.sampleRate` (always 8000), `start.mediaFormat.channels` (always 1) | `streamSid`/`start.streamSid`, `start.callSid`, `start.accountSid`, `start.customParameters`, `start.mediaFormat.*` |
| `media` | `event`, `sequenceNumber`, `streamSid`, `media.track` (inbound/outbound), `media.chunk` (string, from "1"), `media.timestamp` (ms from stream start), `media.payload` (base64 mu-law) | `media.payload` |
| `stop` | `event`, `sequenceNumber`, `streamSid`, `stop.accountSid`, `stop.callSid` | `event` (no reason field: treated as caller hang-up) |
| `dtmf` | `event`, `streamSid`, `sequenceNumber`, `dtmf.track` (always inbound), `dtmf.digit` | `dtmf.digit` |
| `mark` | `event`, `streamSid`, `sequenceNumber`, `mark.name` | `mark.name` |

The start message has **no from/to fields**. Our TwiML passes them as `<Parameter>`s (see 3).

## 2. WebSocket messages to Twilio (bidirectional streams only)

| Event | Fields |
|---|---|
| `media` | `event`, `streamSid`, `media.payload` (base64 `audio/x-mulaw`, 8000 Hz, no file header bytes) |
| `mark` | `event`, `streamSid`, `mark.name` |
| `clear` | `event`, `streamSid` |

- "The audio can be of any size." Media is buffered and played in order. We send 20 ms frames
  (160 mu-law bytes) paced at real time with `EXOTEL_SEND_LEAD_MS` lead (project choice, not a Twilio rule).
- A mark is echoed "when the audio ends (or if there is no audio buffered)".
- `clear` "empties all buffered audio and causes any mark messages to be sent back".

## 3. TwiML `<Connect><Stream>`

- `<Connect><Stream url="wss://...">` = bidirectional; receives the inbound track only; following TwiML runs
  only after our server closes the WebSocket. `<Start><Stream>` is one-way (not used).
- `<Stream>` attributes: `url` (wss only - "the only supported protocol"), `name`, `track` (one-way only),
  `statusCallback`, `statusCallbackMethod` (GET/POST, default POST).
- The `url` "does not support query string parameters"; use `<Parameter name= value=>`. Each parameter's
  name+value must be under 500 characters. They arrive in the start message (`start.customParameters`).
- One bidirectional stream per call. Port: UNVERIFIED (the security page says allow TCP 443).

Parameters we send: `call_id` (outbound), `direction` (`outbound`|`inbound`), `from`, `to`, `secret`.

## 4. Calls API (create, fetch)

- `POST https://api.twilio.com/2010-04-01/Accounts/{AccountSid}/Calls.json`, form-encoded, HTTP Basic auth.
  (The page's examples use an API key/secret; account SID + auth token as Basic auth is UNVERIFIED on the opened pages.)
- Parameters used: `To`, `From` (Twilio number or verified caller ID), `Twiml` (inline, max 4000 characters;
  ignored if `Url` is set), `StatusCallback`, `StatusCallbackMethod` (POST), `StatusCallbackEvent`
  (`initiated`, `ringing`, `answered`, `completed`; only `completed` if omitted), `Timeout` (default 60, max 600).
- Response: `sid` (CA...), `status`. Fetch: `GET .../Calls/{Sid}.json` (eventually consistent).
- Call statuses: `queued`, `ringing`, `in-progress`, `completed`, `busy`, `failed`, `no-answer`, `canceled`;
  callbacks may also send `initiated`.
- Status callback parameters: always `CallSid`, `AccountSid`, `From`, `To`, `CallStatus`, `Direction`,
  `ApiVersion`, `ParentCallSid`; event callbacks add `Timestamp` (RFC 2822), `CallbackSource`
  (`call-progress-events`), `SequenceNumber` (from 0; "no guarantee they will arrive in the same order"),
  `CallDuration` (seconds; terminal events only), `Duration` (minutes, billed per minute; `completed` only),
  `SipResponseCode`. `ErrorCode` in callbacks is UNVERIFIED (not on the page).
- Billed seconds: we use `CallDuration` (seconds) with `TELEPHONY_BILLING_PULSE_SECONDS`/`TELEPHONY_RATE_PER_MINUTE`.

| Our status | Twilio CallStatus |
|---|---|
| ignored (logged) | `queued`, `initiated` |
| ringing | `ringing` |
| answered | `in-progress` |
| completed | `completed` |
| busy / no-answer | `busy` / `no-answer` |
| failed | `failed`, `canceled` |

## 5. Request signatures (X-Twilio-Signature)

1. Full URL Twilio requested (scheme through query string). For HTTPS voice callbacks Twilio drops the port.
2. For POST: sort parameters alphabetically (case-sensitive), append name+value with no delimiters.
3. HMAC-SHA1 with the auth token as key; Base64-encode; compare with `X-Twilio-Signature`.
4. JSON bodies use a `bodySHA256` query parameter (not used: Twilio voice webhooks are form-encoded).
5. Do not decode/re-encode the URL. Twilio signs "all HTTP requests to your app".

We build the URL from `PUBLIC_API_URL` + path (+ query) so a tunnel's local Host header does not matter.

**WebSocket handshake.** The Media Streams page says to validate `X-Twilio-Signature`; the security page says
"try appending a trailing `/`" for handshake requests. Which URL form (wss/https) is signed is **UNVERIFIED**.
We therefore authenticate streams with a per-call secret (see docs/telephony/twilio-test-call.md, Section C of the
Prompt 24 report) and only log the handshake signature check (enforced with `TWILIO_VALIDATE_HANDSHAKE=1`).

## 6. Errors used

| Code | Meaning (opened page) | Our handling |
|---|---|---|
| 21219 | "'To' phone number not verified" (trial) | failed, reason `twilio_to_not_verified`, no retry |
| 21215 | "Geo Permission configuration is not permitting call" | failed, reason `twilio_geo_permission`, no retry |
| 20003 | "Permission Denied" (bad/expired credentials) | `provider_credit`: dialer paused, ERROR once per 30 min |
| 20005 | "Account not active" (suspended, balance 0, trial not activated) | `provider_credit` |
HTTP status codes for these errors are not stated on the pages (UNVERIFIED); we read `code` from the JSON body.

## 7. Trial limits

- No credit card needed; Voice includes 75 call minutes; calls only to/from **verified** numbers
  (sign-up number verified automatically; up to 5; verification by SMS); calls only within the sign-up country.
- Inbound calls to a trial number must come from a verified number (try-out-voice page).
- **UNVERIFIED** (search result only, page not opened): a trial message plays before the TwiML on calls to and
  from a trial number, and a key press is required to continue; without it the call never reaches our code.
- Concurrency limits on trial: not stated.

## 8. Number checks (read-only, live_readiness.py)

- `GET .../Accounts/{Sid}.json` (login check), `GET .../IncomingPhoneNumbers.json?PhoneNumber=` (`incoming_phone_numbers`),
  `GET .../OutgoingCallerIds.json?PhoneNumber=` (`outgoing_caller_ids`, exact match).
