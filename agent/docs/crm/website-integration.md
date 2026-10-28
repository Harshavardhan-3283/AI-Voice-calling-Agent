# Website Lead Intake & AI Voice Integration Guide

This guide explains how builders and developers integrate website lead capture forms with the AI Voice Agent CRM platform.

---

## 1. Overview & Architecture

When a website visitor fills out an inquiry form on your real-estate landing page, the lead is securely ingested into the CRM with cryptographic proof of consent. If auto-calling is enabled, the AI Voice Agent automatically initiates a conversational outbound call (in natural Telugu) within approved calling hours.

```
+------------------+         POST /public/leads          +------------------+
|  Builder Website |  ---------------------------------> |   CRM Platform   |
| (HTML Form / JS) |  <--------------------------------- | (Consent, Audit) |
+------------------+        201 Created / 202 Queued     +--------+---------+
                                                                  |
                                                           Signed | POST
                                                          Outbox  | /service/leads
                                                                  v
+------------------+          POST /voice/events         +------------------+
|  CRM Timeline &  |  <--------------------------------- |  Voice Platform  |
|   Appointments   |       Signed Webhook (HMAC)         | (Telugu AI Call) |
+------------------+                                     +------------------+
```

---

## 2. API Keys: Publishable vs Secret Keys

| Key Type | Prefix | Intended Environment | Capabilities | Security Boundary |
|---|---|---|---|---|
| **Publishable Key** | `plk_pub_` | Browser JavaScript, HTML forms, mobile apps | Creates leads only (`leads:write`) | Restricted strictly to configured **Allowed Origins** |
| **Secret Key** | `plk_live_` | Backend servers, Webhooks, private CI/CD | Full CRM service APIs | **Forbidden in browser requests**; reject requests with `Origin` header |

> [!CAUTION]
> **Never embed secret keys (`plk_live_`) in public HTML or client-side JavaScript.** The API will immediately reject any request bearing a secret key that includes a browser `Origin` header (HTTP 403 Forbidden).

---

## 3. Embedding the Lead Form

### Option A: Embeddable Drop-in Script (< 3KB gzipped)

Add the embed script to your website footer or `<head>`. It automatically renders an accessible, high-converting lead form with Telugu consent confirmation:

```html
<div id="voice-lead-container"></div>

<script
  src="https://your-crm-domain.com/embed/lead-form.js"
  data-api-key="plk_pub_YOUR_PUBLISHABLE_KEY"
  data-api-url="https://your-crm-domain.com"
  data-lang="te"
  data-project="Vennela Heights"
  defer>
</script>
```

### Option B: Custom HTML Form

If you design your own custom form, submit an asynchronous POST request to `/api/v1/public/leads`:

```html
<form id="lead-form" method="POST" action="https://your-crm-domain.com/api/v1/public/leads">
  <!-- Invisible honeypot field (must remain empty for human visitors) -->
  <input type="text" name="hp" style="display:none !important;" tabindex="-1" autocomplete="off" />

  <div>
    <label for="name">పేరు (Name):</label>
    <input type="text" id="name" name="name" required placeholder="రమేష్ రెడ్డి" />
  </div>

  <div>
    <label for="phone">ఫోన్ నంబర్ (Phone):</label>
    <input type="tel" id="phone" name="phone" required placeholder="+91 98480 12345" />
  </div>

  <div>
    <label for="notes">ఆసక్తి (Requirement):</label>
    <input type="text" id="notes" name="notes" placeholder="3BHK East Facing" />
  </div>

  <div>
    <input type="checkbox" id="consent" name="consent_given" value="true" required checked />
    <label for="consent">
      నేను వెన్నెల హైట్స్ ప్రతినిధి నుండి వాయిస్ కాల్ ద్వారా వివరాలు పొందడానికి అంగీకరిస్తున్నాను.
      (I agree to receive a call regarding Vennela Heights).
    </label>
    <input type="hidden" name="consent_text" value="నేను వెన్నెల హైట్స్ ప్రతినిధి నుండి వాయిస్ కాల్ ద్వారా వివరాలు పొందడానికి అంగీకరిస్తున్నాను." />
  </div>

  <button type="submit">వివరాలు పంపండి (Submit)</button>
</form>

<script>
document.getElementById('lead-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const form = e.target;
  const payload = {
    name: form.name.value,
    phone: form.phone.value,
    notes: form.notes.value,
    consent_given: form.consent.checked,
    consent_text: form.consent_text.value,
    source_url: window.location.href,
    hp: form.hp.value
  };

  const response = await fetch('https://your-crm-domain.com/api/v1/public/leads', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Api-Key': 'plk_pub_YOUR_PUBLISHABLE_KEY'
    },
    body: JSON.stringify(payload)
  });

  const result = await response.json();
  if (response.ok) {
    alert('ధన్యవాదాలు! మా ప్రతినిధి త్వరలోనే మిమ్మల్ని సంప్రదిస్తారు.');
  } else {
    alert(result.detail || 'సమర్పణ విఫలమైంది. దయచేసి మళ్ళీ ప్రయత్నించండి.');
  }
});
</script>
```

---

## 4. Origin Allowlist Configuration

In your CRM Dashboard (**Settings > Website Integration & API Keys**):
- When generating or editing a publishable key, specify the allowed domains (e.g. `https://vennelaheights.com, https://preview.vennelaheights.com`).
- The API checks the incoming `Origin` HTTP header on every browser request.
- Requests from unauthorized origins return **HTTP 403 Forbidden**.
- If left empty (`*`), the key permits requests from all origins (recommended only during local staging/testing).

---

## 5. Consent & Regulatory Compliance (DPDP & TRAI)

India's Digital Personal Data Protection (DPDP) Act and TRAI calling standards require explicit, affirmative consent before automated telephonic outreach:
1. `consent_given`: Must be boolean `true`. Submissions with `false` or missing consent return **HTTP 422 Unprocessable Content**.
2. `consent_text`: The exact text presented to the user must be submitted.
3. **Cryptographic Proof Stored**:
   - SHA-256 hash of the consent text
   - HMAC-SHA256 salted hash of client IP address
   - User-Agent header string
   - ISO 8601 UTC timestamp
4. **Calling Hours Gate**: Outbound calls are automatically queued and dispatched strictly within the TRAI-compliant window: **09:00 to 21:00 IST**. Leads submitted outside this window are accepted, stored, and queued for the morning outreach window.

---

## 6. Deduplication & Idempotency

- **24-Hour Deduplication**: If the same phone number submits an inquiry to the same builder within 24 hours:
  - The inquiry notes are appended to the existing lead record.
  - The API returns **HTTP 202 Accepted** (`call.status = "deduplicated"`).
  - No redundant outbound call is triggered to prevent customer harassment.
- **Idempotency-Key Header**: Form submissions support `Idempotency-Key: <unique_client_uuid>`. Retrying with the same idempotency key returns the original lead response without reprocessing.

---

## 7. HTTP Response Codes

| Status Code | Description | Scenario |
|---|---|---|
| **201 Created** | Lead successfully ingested & call queued/dispatched | First-time lead submission |
| **202 Accepted** | Lead accepted but call skipped or deduplicated | Honeypot caught spam, or duplicate phone within 24h |
| **401 Unauthorized** | Missing or invalid API key | Bad `X-Api-Key` header |
| **403 Forbidden** | Origin mismatch or secret key in browser | Client submitted `plk_live_` with `Origin` header |
| **422 Unprocessable** | Invalid payload or missing consent | Non-Indian phone number or `consent_given: false` |
| **429 Too Many Requests** | Rate limit exceeded | Exceeded 20 req/min per IP or 60 req/min per key |

---

## 8. Webhook Events Back to CRM

Once an AI call concludes, the voice platform signs and delivers an outbox event to the CRM (`POST /api/v1/voice/events`):

```json
{
  "type": "call.completed",
  "payload": {
    "crm_lead_id": "lead_12345",
    "crm_org_id": "org_vennela",
    "voice_call_id": "call_abc987",
    "status": "COMPLETED",
    "outcome": "INTERESTED",
    "duration_seconds": 92,
    "summary": "Customer interested in 3BHK East Facing unit. Requested site visit.",
    "booking": {
      "datetime": "2026-10-26T11:00:00+05:30",
      "notes": "Site visit confirmed with sales coordinator"
    },
    "transcript": [
      { "speaker": "AI", "text": "నమస్కారం అండి, వెన్నెల హైట్స్ నుండి మాట్లాడుతున్నాను.", "timestamp": 0.0 },
      { "speaker": "LEAD", "text": "అవును, 3BHK ఫ్లాట్ వివరాలు కావాలి.", "timestamp": 4.5 }
    ]
  }
}
```

### Signature Verification
The webhook payload includes headers:
- `X-Voice-Event-Id`: Unique event UUID (enforcing database deduplication).
- `X-Voice-Timestamp`: UNIX epoch seconds.
- `X-Voice-Signature`: HMAC-SHA256 signature calculated over `${X-Voice-Timestamp}.${raw_body}` using `VOICE_WEBHOOK_SECRET`.

---

## 9. Troubleshooting Common Errors

### 1. `403 Forbidden: Secret keys must not be used in browser/origin requests`
- **Cause**: You pasted a `plk_live_` secret key into front-end HTML.
- **Fix**: In the CRM Settings, generate a **Publishable Key** (`plk_pub_`) and update your frontend tag.

### 2. `403 Forbidden: Origin https://mysite.com not allowed`
- **Cause**: The domain hosting the form does not match the key's allowed origins list.
- **Fix**: Go to **API Keys** in the CRM, edit the key, and add `https://mysite.com` to Allowed Domains.

### 3. `422 Unprocessable Content: consent_given must be true`
- **Cause**: The user unchecked the consent checkbox, or the form script omitted `consent_given: true`.
- **Fix**: Ensure the consent checkbox is required and sends boolean `true`.

### 4. `202 Accepted: Lead details updated. An inquiry was already received within the last 24 hours`
- **Cause**: You submitted test leads using the same mobile number within 24 hours.
- **Fix**: This is expected anti-spam deduplication. To test fresh calls, use a different phone number or wait 24 hours.

### 5. `429 Too Many Requests: Rate limit exceeded for IP`
- **Cause**: More than 20 submissions occurred within 60 seconds from the same IP address.
- **Fix**: Wait 60 seconds for the sliding window to reset. Ensure public forms are not bombarded with automated test scripts without rate delays.
