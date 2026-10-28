# Public Lead Intake Security & Threat Model

This document specifies the threat model, regulatory guarantees, cryptographic architecture, and defense-in-depth protections for the public lead intake endpoint (`POST /api/v1/public/leads`) and outbound automated AI calling pipeline.

---

## 1. Threat Model

Any public internet endpoint that directly triggers outbound PSTN/telephony calls presents high financial and regulatory risks if left unguarded:

| Threat | Description | Impact | Mitigations |
|---|---|---|---|
| **Toll Fraud & Premium Number Exploitation** | Attackers submit international, satellite, or premium-rate numbers to generate fraudulent telecommunications revenue. | Extreme financial loss, account suspension. | Strict E.164 normalization for Indian mobile numbers (`^[6-9]\d{9}$`), barring international & premium prefixes. |
| **Harassment & Robocall Bombing** | Attackers submit target victim phone numbers repeatedly to harass individuals with unwanted voice calls. | Victim harassment, regulatory complaints, carrier number blocking. | 24-hour phone deduplication, 3 calls/hour cap per phone, DNC registry pre-check, honeypot trap. |
| **Denial-of-Wallet (DoW) & Credit Exhaustion** | Bots flood public forms with fake submissions to consume Sarvam AI TTS/STT, Gemini LLM, and telephony provider balances. | Financial depletion, legitimate customer inquiries dropped. | Multi-tier sliding window rate limiting (60/min key, 20/min IP), organization monthly budget & daily quota caps. |
| **Spam / Bot Form Submissions** | Automated web scrapers and spam bots submitting junk marketing payloads. | Polluted CRM database, wasted sales team time. | Invisible honeypot field (`hp`), immediate 202 discard with zero database persistence. |
| **Cross-Tenant Data Exposure** | Multi-tenant CRM leak where Builder A accesses or triggers calls using Builder B's API key, project knowledge pack, or leads. | Data breach, GDPR/DPDP violation, competitive compromise. | Strict cryptographic key-to-tenant binding, tenant-scoped database queries, zero cross-org appointment linking. |
| **Caller ID Spam Tagging** | Telephony carriers (Truecaller, Airtel, Jio) flagging outbound numbers as "Spam / Telemarketer". | Answer rates drop below 10%, call delivery failure. | TRAI 09:00–21:00 calling window enforcement, mandatory AI identity disclosure in greeting sentence 1, immediate DNC removal. |

---

## 2. Defense-in-Depth Architecture

```
                    Incoming HTTP Request
                              |
                              v
             +----------------------------------+
             | 1. API Key Hash & Scope Check    | ----> Invalid? 401 Unauthorized
             +----------------------------------+
                              |
                              v
             +----------------------------------+
             | 2. Key Type & Origin Validation  | ----> Secret key in browser OR bad origin? 403 Forbidden
             +----------------------------------+
                              |
                              v
             +----------------------------------+
             | 3. Sliding Window Rate Limiter   | ----> >20/min IP or >60/min key? 429 Too Many Requests
             +----------------------------------+
                              |
                              v
             +----------------------------------+
             | 4. Honeypot Field Inspection     | ----> hp field filled? 202 Accepted (Discarded, No DB write)
             +----------------------------------+
                              |
                              v
             +----------------------------------+
             | 5. Indian Phone Number Normalizer| ----> Non-Indian mobile? 422 Unprocessable Content
             +----------------------------------+
                              |
                              v
             +----------------------------------+
             | 6. Affirmative Consent Check     | ----> consent_given != True? 422 Unprocessable Content
             +----------------------------------+
                              |
                              v
             +----------------------------------+
             | 7. 24-Hour Lead Deduplication    | ----> Same phone in 24h? 202 Accepted (Update note, No second call)
             +----------------------------------+
                              |
                              v
             +----------------------------------+
             | 8. CRM Persistence & Audit Hash  | ----> Store Lead, Consent SHA-256, IP HMAC
             +----------------------------------+
                              |
                              v
             +----------------------------------+
             | 9. Outbound Dialing Gate         |
             |    - DIAL_ALLOWLIST (test mode)  | ----> Non-allowlisted / outside 09:00-21:00 / DNC?
             |    - Calling Window (09-21 IST)  |       Skip or Queue for Morning Window
             |    - Do Not Call (DNC) Registry  |
             +----------------------------------+
                              |
                              v
             +----------------------------------+
             | 10. Signed Outbox Event Delivery | ----> HMAC-SHA256 signature to /voice/events
             +----------------------------------+
```

---

## 3. Cryptographic API Key Security

### Storage & Verification
- **Prefix Isolation**: Keys use recognizable prefixes: `plk_pub_` (publishable) and `plk_live_` (secret).
- **HMAC-SHA256 Hashed Storage**: The raw API key is never persisted to database tables. The server stores only the HMAC-SHA256 hash using the master application secret:
  $$\text{KeyHash} = \text{HMAC-SHA256}(\text{SECRET\_KEY}, \text{RawKey})$$
- **Constant-Time Verification**: Incoming keys are hashed and matched against database records using `hmac.compare_digest` to defend against timing side-channel attacks.
- **Exposure Control**: Database rows store only `key_prefix` (e.g. `plk_pub_a8b9c0d1`). Raw keys are returned exactly **once** upon creation or rotation.
- **Maximum Active Keys**: Restricted to a maximum of 10 active keys per organization to eliminate orphaned key proliferation.

### 24-Hour Key Rotation Grace Period
When an API key is rotated:
1. A new key is generated and immediately active.
2. The previous key is marked with `expires_at = NOW() + 24 HOURS`.
3. The old key continues functioning for 24 hours, giving client operations teams time to update website deployment scripts without downtime.
4. After 24 hours, the old key expires automatically.

---

## 4. Proof of Consent Architecture (DPDP & TRAI Compliance)

India's **Digital Personal Data Protection Act (DPDP), 2023** and **TRAI Telecom Commercial Communications Customer Preference Regulations (TCCCPR)** require affirmative, demonstrable proof that a citizen consented to be contacted by an AI voice agent.

For every lead received through `/api/v1/public/leads`, the platform computes and stores:

1. **Consent Text**: The exact Telugu/English disclosure approved by the citizen:
   > *"నేను వెన్నెల హైట్స్ ప్రతినిధి నుండి వాయిస్ కాల్ ద్వారా వివరాలు పొందడానికి అంగీకరిస్తున్నాను. (I agree to receive a voice call regarding Vennela Heights)."*
2. **Cryptographic Proof Hash**:
   $$\text{ConsentHash} = \text{SHA-256}(\text{ConsentText})$$
   Stored on the lead row and returned in the HTTP response.
3. **Client IP HMAC Salt**:
   $$\text{IPHash} = \text{HMAC-SHA256}(\text{SECRET\_KEY}, \text{ClientIP})$$
   Ensures forensic traceability without storing raw PII IP addresses in compliance with privacy regulations.
4. **Client User Agent**: Browser metadata capturing device/OS context.
5. **UTC Timestamp**: ISO 8601 millisecond-precision timestamp frozen upon receipt.

---

## 5. Webhook Security & Idempotency

When call results return from the voice platform to the CRM:
- **Mutual HMAC Authentication**: Every webhook includes an `X-Voice-Signature` header calculated with HMAC-SHA256 over `${timestamp}.${body}`.
- **Replay Window**: Webhook requests older than 300 seconds (5 minutes) are rejected to eliminate replay attacks.
- **Event Idempotency**: Each event carries a unique `X-Voice-Event-Id`. The CRM stores events in `WebhookEvent`; duplicate IDs return `200 OK` without re-executing timeline updates or booking workflows.
- **Cross-Organization Shielding**: The webhook validates that `payload.crm_org_id` matches `lead.organization_id`. Any attempt to update a foreign lead returns HTTP 404.
