# Vobiz bidirectional stream - Protocol Reference (as used by this project)

Pages opened on 2026-10-24 (all `https://www.vobiz.ai/docs/<page>.md`, HTTP 200): llms.txt (index), introduction,
xml/stream, xml/stream/initiate, xml/stream/stream-events, xml/stream/play-audio, xml/stream/checkpoint-event,
xml/stream/clear-audio, xml/stream/audio-formats, concepts/streaming-websockets, concepts/sip-vs-websockets,
integrations/websockets, audio-streams, audio-streams/start-audio-stream, audio-streams/stop-audio-stream,
call/make-call, call/overview, call/call-object, call/hangup-call, call/transfer-call, call/retrieve-live-call (in
llms-full.txt), concepts/callbacks, concepts/callback-configurations, concepts/validating-callbacks,
concepts/hangup-causes, concepts/ip-whitelisting, guides/plivo-to-vobiz/webhooks-and-signatures,
guides/plivo-to-vobiz/gotchas, compare/twilio/webhooks, compare/plivo/webhooks, applications,
applications/create-application, applications/application-object, applications/attach-number, xml/request,
xml/request/call-status, xml/hangup, xml/speak, xml/overview/how-it-works, account, account/account-object,
account/balance, account/retrieve-account, account-phone-number, account-phone-number/list-account-phone-numbers,
account-phone-number/account-phone-number-object, buy-a-phone-number, api-reference/authentication, errors,
rate-limits, cdr, faq/trial-inbound, faq/from-number-not-owned, faq/domestic-calling-india,
compliance/india/kyc, compliance/india/calling-regulations; plus llms-full.txt (whole site, searched),
https://docs.sarvam.ai/api/integration/build-voice-agent-with-vobiz.md and
https://github.com/vobiz-ai/Vobiz-Python-Voice-API-Example (server.py, agent.py, make_call.py).
Not found (404): call/hangup, account/get-account, account-phone-number/list-numbers (other pages cover them).
Facts not stated on an opened page are marked **UNVERIFIED**.

## 1. WebSocket messages from Vobiz

| Event | Fields (type) | Read by our code |
|---|---|---|
| `start` | `sequenceNumber` (int, 0), `event`, `start.callId` (string, = CallUUID), `start.streamId` (string), `start.accountId` (string, numeric id), `start.tracks` (array, `["inbound"]` when bidirectional), `start.mediaFormat.encoding` (`audio/x-l16` or `audio/x-mulaw`), `start.mediaFormat.sampleRate` (int: 8000/16000 for L16, 8000 for mu-law), `extra_headers` (string, JSON; docs example `"{}"`) | `start.callId`, `start.streamId`, `start.accountId`, `start.mediaFormat.*`, `extra_headers`. Fallback: top-level `callId` / `streamId` (official Python example reads them there) |
| `media` | `sequenceNumber` (int, monotonic), `streamId`, `event`, `media.track` (`inbound`), `media.timestamp` (string, ms, Vobiz clock), `media.chunk` (int), `media.payload` (base64 raw audio in `start.mediaFormat`), `extra_headers` | `media.payload` |
| `playedStream` | `event`, `name` (the checkpoint name). No `streamId` | `name` |
| `clearedAudio` | `sequenceNumber`, `event`, `streamId` | `event` only (logged) |

- **There is no inbound `stop` event.** When the call ends, the WebSocket closes. The close is the end-of-stream
  signal (xml/stream/stream-events, initiate, integrations/websockets).
- ~50 `media` frames per second (20 ms each).
- `playedStream` is conditional. It is not sent when playback was interrupted (clearAudio, barge-in, hang-up).
  The docs say to always pair a checkpoint with a timeout.
- Populated `extra_headers` format: the docs show only `"{}"`. That `extraHeaders="k=v,k2=v2"` arrives as a JSON
  object string is **UNVERIFIED**. The parser accepts a JSON string, an object, or `k=v,...`, and the same values
  are also put in the stream URL query.

## 2. WebSocket messages to Vobiz (bidirectional streams only)

| Event | Fields |
|---|---|
| `playAudio` | `event`, `streamId`, `media.contentType` (`audio/x-l16` or `audio/x-mulaw`), `media.sampleRate` (8000, 16000, 24000 for L16; 8000 for mu-law), `media.payload` (base64 raw mono audio, no file header) |
| `checkpoint` | `event`, `streamId`, `name` (string; unique per utterance recommended) |
| `clearAudio` | `event`, `streamId` |
| `stop` | `event`, `streamId`. Stops the stream immediately; with no XML after `<Stream>` Vobiz hangs up (HangupCauseCode 4010, HangupSource Vobiz) |

- Chunking: "approximately 20-60 ms ... a recommendation, not a protocol requirement". 20 ms = 160 bytes mu-law/8000
  (320 bytes L16/8000). We send 60 ms mu-law chunks (`STREAM_CHUNK_MS`, 20-60), paced at real time with a
  600 ms lead (`STREAM_SEND_LEAD_MS`); a pause or barge-in sends `clearAudio`, so the lead never delays stopping.
- After `clearAudio` every pending checkpoint is voided. The docs recommend waiting for `clearedAudio` before new
  playback. We do not wait: the next utterance starts with fresh audio after the agent's own turn handling.
- Format choice: mu-law 8 kHz both ways (`contentType="audio/x-mulaw;rate=8000"`, `playAudio` mu-law/8000).
  L16 byte order is not stated on the Vobiz pages (the Sarvam guide says little-endian), so mu-law avoids the issue.
  If a stream ever reports L16/8000, it is read as little-endian (**UNVERIFIED**). Other formats are dropped with one WARN.

## 3. `<Stream>` XML element

Text content = the WebSocket URL (`wss://`; `ws://` for local testing only). Attributes:

| Attribute | Values / default | Used |
|---|---|---|
| `bidirectional` | boolean; true enables `playAudio` | `true` |
| `audioTrack` | `inbound` (default), `outbound`, `both`; not `outbound`/`both` with bidirectional | omitted (inbound) |
| `streamTimeout` | int seconds, default 86400 | omitted |
| `statusCallbackUrl` | URL notified of stream events | `PUBLIC_STREAM_URL/vobiz/stream-status?dir&token[&callid]` |
| `statusCallbackMethod` | `GET`/`POST`, default POST | `POST` |
| `contentType` | `audio/x-l16;rate=8000` (default), `audio/x-l16;rate=16000`, `audio/x-mulaw;rate=8000` (inbound format only) | `audio/x-mulaw;rate=8000` |
| `extraHeaders` | `k=v,k2=v2`, max 512 bytes, characters [A-Za-z0-9] | `dir, token, from, to[, callid]` (digits/hex only) |
| `maxRetries` | 0 (default) to 10 reconnects; each retry gets a new `streamId`, same `callId` | omitted (0: a drop is terminal) |
| `keepCallAlive` | boolean; stream runs exclusively, later XML runs after it disconnects; needs bidirectional | `true` |

Answer XML rules (xml/request, xml troubleshooting): `application/xml` or `text/xml`, max 100 KB, answer within
about 1-2 s (applications page: 10 s). A bare `&` inside an attribute breaks the XML (call drops, CDR code 8011),
so every URL is XML-escaped (`&amp;`).

## 4. Stream status callbacks (HTTP, to `statusCallbackUrl`)

Form-encoded. Common fields: `CallUUID`, `StreamID`, `Event`, `From`, `To`, `Timestamp`, `Error` (empty when
healthy), `ParentAuthID`, `status_callback_url`, `status_callback_method`. `Name` is present on PlayedStream only,
`ServiceURL` on StartStream only.
Events: `StartStream`, `PlayedStream` (checkpoint reached; the same as the WebSocket `playedStream`),
`ClearedAudio`, `DegradedStream` (Error "connection degraded"), `DroppedStream`, `StopStream` (only when our
server sent the stop). Handled by the stream server at `POST /vobiz/stream-status`: PlayedStream marks playback
finished for the session (the WebSocket `playedStream` does the same; whichever arrives first wins).
Degraded/Dropped are logged at WARN; the others are logged at INFO.

## 5. Call API (`https://api.vobiz.ai/api/v1`, headers `X-Auth-ID`, `X-Auth-Token`)

| Operation | Request | Response |
|---|---|---|
| Make call | `POST /Account/{auth_id}/Call/` JSON: `from` (owned number, E.164), `to`, `answer_url`, `answer_method`; optional `ring_url`, `ring_method`, `hangup_url`, `hangup_method`, `fallback_url`, `fallback_method`, `caller_name`, `send_digits`, `send_on_preanswer`, `time_limit` (default 14400 s), `hangup_on_ring`, `machine_detection*` | 200 `{api_id, message: "Call fired", request_uuid}`. `request_uuid` = `call_uuid` = CallUUID. 200 means queued, not answered |
| Hang up | `DELETE /Account/{auth_id}/Call/{call_uuid}/` | 204 |
| Live call | `GET /Account/{auth_id}/Call/{call_uuid}/?status=live` | `{call_status, call_uuid, direction, from, to, ...}`; 404 when not live |
| Call record | `GET /Account/{auth_id}/Call/{call_uuid}/` | Call object: `answer_time`, `call_duration`, `bill_duration`, `hangup_cause_code`, `hangup_cause_name`, `hangup_source`, ... (that this exact path returns it is stated only in a warning on retrieve-live-call: **partly verified**) |
| Login check | `GET /auth/me` | account object |
| Balance | `GET /Account/{auth_id}/balance/{currency}` | `available_balance`, `balance`, `reserved_funds`, ... |
| Numbers | `GET /Account/{auth_id}/numbers?page&per_page&search=%2B91...` | `{items: [{e164, voice_enabled, ...}], page, per_page, total}` |

Errors: JSON `{status: "error", error: {code, message, details}}` (or `{api_id, error: "..."}` for 429).
401 bad credentials or lowercase path, 402 insufficient balance, 403 account inactive, 404 wrong auth_id/path,
429 CPS/concurrency or error budget, 400 bad fields or "From number not owned by account" (new numbers take about
2 minutes to register). Our mapping: 401/402/403 -> `provider_credit` (dialer paused); an error text with
"barred" / "not permitted" / "geo permission" -> permanent failure (**UNVERIFIED** wording: the docs list no such
API error, barred destinations are documented as hang-up causes); anything else -> plain failure (normal retry rules).
Timeout -> `unknown`, reconciled from the next callback (callbacks carry our `call_id` in the URL).

Fields we send: `from, to, answer_url, answer_method, ring_url, ring_method, hangup_url, hangup_method,
hangup_on_ring (45), time_limit (1800)`. The `+` in `from`/`to`: examples show both `14155551234` and
`+919876543210`; we send E.164 with `+` (**UNVERIFIED** which form Vobiz prefers).

## 6. Callbacks to answer_url / ring_url / hangup_url and their authentication

Form-encoded (`application/x-www-form-urlencoded`), POST by default. Must answer within 3 s with HTTP 200; failed
callbacks are retried up to 3 times, so handlers are idempotent.

| Callback | Fields |
|---|---|
| ring_url | `From, To, RequestUUID, ALegRequestUUID, CallUUID, Direction, Event=Ring, CallStatus=ringing, SessionStart, STIRAttestation` |
| answer_url | `From, To, CallerName, RequestUUID, ALegRequestUUID, CallUUID, Direction, ALegUUID, Event=StartApp, STIRVerification, CallStatus=in-progress, SessionStart, STIRAttestation` (inbound: `Direction=inbound`, `CallStatus=ringing`) |
| hangup_url | `From, To, RequestUUID, ALegRequestUUID, CallUUID, Direction, ALegUUID, Event=Hangup, stir_verification, CallStatus, StartTime, AnswerTime, SessionStart, EndTime, STIRAttestation`; xml/request adds `HangupCause`, `Duration`, `BillDuration`; the trunk Hangup event adds `HangupCauseCode`, `HangupCauseName`, `HangupSource` (that the XML-call hangup_url carries `HangupCauseCode` is **UNVERIFIED**; without it the code maps from `CallStatus` and `HangupCause`) |

`CallStatus` values: `ringing`, `in-progress`, `completed`, `busy`, `failed`, `timeout`, `no-answer`, `cancel`.
Mapping: ringing -> ringing, in-progress -> answered, completed -> completed (or busy/no-answer when there is no
`AnswerTime` and `HangupCause` is USER_BUSY/NO_ANSWER/ORIGINATOR_CANCEL/CALL_REJECTED), busy -> busy,
no-answer/timeout/cancel -> no-answer, failed -> failed.
Hang-up cause codes used: 1010 (out of credits) -> `provider_credit`; 2030/2040/2050 (country/number/prefix barred)
-> permanent failure `vobiz_destination_not_permitted`, lead blocked, no retry; 2070 (media anchoring) -> ERROR log;
4010 (end of XML, our stop); 3000/6010 no answer; 3010/3100 busy.

**Signatures** (concepts/validating-callbacks): `X-Vobiz-Signature-V3` = base64 HMAC-SHA256(auth token,
baseURL + "." + nonce), `X-Vobiz-Signature-V2` = the same over baseURL + nonce, with `-Nonce` headers (20 digits).
`X-Vobiz-Signature` (V1, SHA1) is legacy. MA variants for sub-accounts. baseURL = the callback URL without its query.
The signature covers no body field. "Signature headers are emitted only when the callback URL has auth credentials
configured on it ... fail closed if a signature you expect is absent". How to configure those credentials is not
described (**UNVERIFIED**). Whether the WebSocket handshake is signed is not documented (**UNVERIFIED**: treated as
unsigned).

Our authentication (constant-time comparisons everywhere):
- Answer/status webhooks and the stream status route: a present V3/V2 signature must match (else 403);
  `VOBIZ_REQUIRE_SIGNATURE=1` also rejects unsigned requests; a replayed nonce (5 min) is acknowledged and ignored.
- Outbound: the URL always carries `call_id` + a per-call token (hex HMAC-SHA256 of the call id with the auth token),
  required on every request even when signed. The signature does not cover the query or the body.
- Inbound (URLs set in the Vobiz application): a valid signature, or `?key=VOBIZ_WEBHOOK_SECRET`.
- Stream (`/vobiz/stream`): the per-call token from the URL query or `extra_headers` (keyed on our call id outbound,
  the CallUUID inbound). Failure closes with 1008 before any call is set up.
- Optional source-IP allowlist: `STREAM_ALLOWED_CIDRS` with the WebSocket media fleet (section 7).

## 7. Numbers, KYC, network, rates, trial

- Caller ID must be a number owned by the account (newly bought: wait about 2 minutes). For IN-to-IN calls use a
  Vobiz India number; "only businesses registered in India" can rent Indian numbers and make domestic calls.
  KYC: individuals Aadhaar + PAN, companies PAN + GST, automated, about 2 minutes (console -> KYC).
- Number series: 91 (mobile, personal/business), 140 (promotional only), landline (service/transactional), 160 (BFSI).
- Media anchoring: both legs must stay in India. Cause 2070 "For India calls, your server must be in India". Whether
  this applies to the WebSocket media path (our tunnel and laptop) is **UNVERIFIED**.
- Consent: cold calling is prohibited; calls without consent count as UCC (TRAI).
- Trial accounts: outbound only. Trial numbers cannot receive inbound calls (faq/trial-inbound). Trial credit amount
  and trial outbound limits are not published (**UNVERIFIED**).
- Rates: the blog/marketing pages state a flat Rs 0.65 per minute inbound and outbound (+ GST). The docs' API pages
  show only example number fees (setup_fee 100, monthly_fee 300 INR in a sample). Check the real rate and number
  price in the console before calling (**UNVERIFIED** for this account).
- IP allowlist (concepts/ip-whitelisting): WebSocket streaming connects from the media fleet, inbound TCP 443:
  3.110.99.6, 65.1.145.87, 13.234.214.51, 13.200.197.87, 13.202.13.57, 18.96.230.96/28, 18.96.230.112/28,
  18.96.230.208/29, 18.96.232.168/29. Callbacks come from 15.206.6.156, 35.154.59.246, 15.207.8.226.
  The docs say "IP addresses are subject to change".
- Rate limits: Make Call has an error budget (too many 4xx/5xx briefly blocks it): do not retry 4xx in a loop.
