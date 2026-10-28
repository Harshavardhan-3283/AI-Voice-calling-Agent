# Exotel Technical Clarifications & Support Questions

The following questions have been identified during architecture and implementation of the Voicebot WebSocket streaming integration and require clarification from Exotel Support.

---

### Question 1: Audio Chunk Duration vs. Byte Length
* **Context**: The email from Exotel states:
  > *"Send audio in minimum chunk size of 3,200 bytes (100 ms)."*
* **Question**: In linear PCM 16-bit mono at 8 kHz, 1 second requires:
  $$\text{8000 samples/sec} \times 2\text{ bytes/sample} = 16,000\text{ bytes/sec}$$
  Therefore, 3,200 bytes equals mathematically **200 ms**, whereas 100 ms equals **1,600 bytes**.
  Does the Exotel Voicebot platform expect 3,200 bytes per chunk, or does it expect 100 ms (1,600 bytes) per chunk? What is the strict minimum and maximum buffer threshold before jitter/gaps occur?

---

### Question 2: WebSocket Authentication & Custom Headers
* **Context**: We use HTTP Basic Authentication over `wss://`.
* **Question**: What is the exact header format passed during the WebSocket upgrade handshake? Can the Voicebot applet include custom HTTP headers (e.g., `X-Exotel-Signature` or tenant-specific bearer tokens), or is it strictly limited to standard `Authorization: Basic <base64>`?

---

### Question 3: Applet Behavior on WebSocket Disconnection / Close Codes
* **Context**: When the agent WebSocket server closes the connection (e.g., normal completion code `1000`, client overload code `1013`, or policy rejection code `1008`).
* **Question**: How does the Voicebot applet route the call upon receiving each close code? Does it automatically proceed to the next applet connected to the "Success" branch or the "Failure" branch in the App Bazaar flow?

---

### Question 4: Mid-Call Reconnection & Stream Resilience
* **Context**: Network blips or proxy timeouts may drop the TCP connection mid-call.
* **Question**: If a WebSocket drops mid-call, does the Voicebot applet attempt to re-open the WebSocket with the same `StreamSid` / `CallSid`, or does it immediately terminate the call / route to the failure branch? If reconnection is attempted, what is the backoff policy and time window?

---

### Question 5: Wideband 16 kHz Audio Support
* **Context**: The developer documentation states `?sample-rate=8000|16000|24000` is accepted as a query parameter.
* **Question**: Does Exotel natively support 16 kHz wideband PCM over the Voicebot applet for PSTN/mobile calls (e.g. over AMR-WB / VoLTE), or does it perform internal resampling between 16 kHz and 8 kHz? Are there any bandwidth or latency penalties when using 16 kHz?

---

### Question 6: KYC Approval and Second ExoPhone Activation Timeline
* **Context**: The owner was notified that the Voicebot applet is enabled only after company KYC verification is complete.
* **Question**: What is the expected timeline for KYC review completion, and what steps are needed to verify the Voicebot applet on the assigned second ExoPhone?

---

### Question 7: Greeting Applet Requirement & Silence
* **Context**: In App Bazaar inbound call flows, a Greeting applet is typically placed before the Voicebot applet. However, any audio played by the Greeting applet precedes the voice agent's conversational AI disclosure and adds perceptual latency.
* **Question**: Is the Greeting applet required, and can it be silent?

---

### Question 8: Call Sid in the stream for connect-to-flow calls
* **Context**: Outbound streams are linked to our call row by matching `start.call_sid` to the `Call.Sid` returned by `POST /Calls/connect` (Url = flow). Neither page states that these are the same value.
* **Question**: For a call placed with the connect-to-flow API, is `start.call_sid` in the Voicebot stream always equal to the `Sid` in the API response? Does `CustomField` reach the Voicebot applet or a dynamic URL endpoint?

---

### Question 9: Low-credit error on Calls/connect
* **Context**: The error-code page lists HTTP 402 "Plan limit exceeded or insufficient balance" for all APIs; SMS uses 403/40001. We treat 402, and 403 with a balance message, as a credit error and pause dialing.
* **Question**: What exact HTTP status and RestException body does `POST /v1/Accounts/<sid>/Calls/connect` return when a pay-as-you-go account has insufficient credit?

---

### Question 10: Status callback events and encoding
* **Context**: We send `StatusCallbackContentType=application/json` and `StatusCallbackEvents[]=terminal`, `StatusCallbackEvents[]=answered` (form-encoded). The quickstart's Node example sends `StatusCallbackEvents: 'terminal,answered'`; the AgentStream connect page also lists `ringing`.
* **Question**: Which encoding of `StatusCallbackEvents` does Calls/connect accept, and does it send a `ringing` callback for connect-to-flow calls?

---

### Question 11: Written rate and billing pulse
* **Question**: Please confirm in writing the per-minute outbound rate and the billing pulse (60 s from answer) for our plan, and that recording has no extra charge.
