import crypto from "crypto";

/**
 * Per-call Twilio stream secret: HMAC-SHA256(auth token, "twilio-stream|<direction>|<key>"), base64url, 32 chars.
 * key = our call id (outbound) or the Twilio CallSid (inbound). Sent as a <Parameter> in the TwiML and
 * recomputed by the stream server from the start message. Must match agent/exotel_stream/protocols.py.
 */
export function twilioStreamSecret(authToken: string, key: string, direction: "outbound" | "inbound"): string {
  return crypto
    .createHmac("sha256", authToken)
    .update(`twilio-stream|${direction}|${key}`, "utf8")
    .digest("base64url")
    .slice(0, 32);
}

/**
 * X-Twilio-Signature (docs/telephony/twilio-stream.md section 5): HMAC-SHA1 over the full request URL followed by the
 * POST parameters sorted by name (name + value, no delimiters), Base64-encoded, auth token as key.
 */
export function computeTwilioSignature(authToken: string, url: string, params: Record<string, unknown>): string {
  const data =
    url +
    Object.keys(params || {})
      .sort()
      .map((k) => {
        const v = params[k];
        return Array.isArray(v) ? v.map((x) => k + String(x)).join("") : k + (v === undefined || v === null ? "" : String(v));
      })
      .join("");
  return crypto.createHmac("sha1", authToken).update(data, "utf8").digest("base64");
}

export function isValidTwilioSignature(
  authToken: string,
  signature: string | undefined,
  url: string,
  params: Record<string, unknown>
): boolean {
  if (!authToken || !signature) return false;
  const expected = Buffer.from(computeTwilioSignature(authToken, url, params));
  const given = Buffer.from(signature);
  return expected.length === given.length && crypto.timingSafeEqual(expected, given);
}

/** https://host[:port]/path -> wss://host[:port]/twilio/stream (Twilio supports wss only; ws for local dev). */
export function twilioStreamWssUrl(publicStreamUrl: string): string {
  const u = new URL(publicStreamUrl);
  const proto = u.protocol === "http:" || u.protocol === "ws:" ? "ws" : "wss";
  return `${proto}://${u.host}/twilio/stream`;
}

export function xmlAttr(value: string): string {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/'/g, "&apos;");
}

/** <Response><Connect><Stream url=...> with <Parameter>s (bidirectional Media Stream). */
export function connectStreamTwiml(streamUrl: string, params: Record<string, string>): string {
  const p = Object.entries(params)
    .map(([name, value]) => `<Parameter name="${xmlAttr(name)}" value="${xmlAttr(value)}"/>`)
    .join("");
  return `<?xml version="1.0" encoding="UTF-8"?><Response><Connect><Stream url="${xmlAttr(streamUrl)}">${p}</Stream></Connect></Response>`;
}
