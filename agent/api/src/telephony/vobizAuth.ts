import crypto from "crypto";

/** Escapes a value for an XML attribute (Vobiz answer XML). */
export function xmlAttr(value: string): string {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/'/g, "&apos;");
}

/**
 * Vobiz webhook and stream authentication (docs/telephony/vobiz-stream.md section 6).
 *
 * - Per-call token: hex HMAC-SHA256(auth token, "vobiz-stream|<direction>|<key>"), 32 chars.
 *   key = our call id (outbound) or the Vobiz CallUUID (inbound). Hex only, because the <Stream>
 *   extraHeaders attribute allows [A-Za-z0-9]. Must match agent/call_stream/protocols.py.
 * - X-Vobiz-Signature-V3 / -V2: base64 HMAC-SHA256(auth token, baseURL + "." + nonce) / (baseURL + nonce),
 *   baseURL = the callback URL without its query string. The signature covers no body field.
 */
export function vobizStreamToken(authToken: string, key: string, direction: "outbound" | "inbound"): string {
  return crypto.createHmac("sha256", authToken).update(`vobiz-stream|${direction}|${key}`, "utf8").digest("hex").slice(0, 32);
}

export function safeEqual(a: string, b: string): boolean {
  const x = Buffer.from(a || "");
  const y = Buffer.from(b || "");
  return x.length > 0 && x.length === y.length && crypto.timingSafeEqual(x, y);
}

export function isValidVobizToken(authToken: string, key: string, direction: string, provided: string): boolean {
  if (!authToken || !key || !provided || (direction !== "outbound" && direction !== "inbound")) return false;
  return safeEqual(provided, vobizStreamToken(authToken, key, direction));
}

export function vobizBaseUrl(url: string): string {
  const u = new URL(url);
  return `${u.protocol}//${u.host}${u.pathname}`;
}

/** null when no V2/V3 signature header is present, else true when a present signature matches. */
export function checkVobizSignature(
  url: string,
  headers: Record<string, string | string[] | undefined>,
  authToken: string
): boolean | null {
  const h = (name: string): string => {
    const v = headers[name.toLowerCase()];
    return Array.isArray(v) ? v[0] || "" : v || "";
  };
  const base = vobizBaseUrl(url);
  let present = false;
  for (const [name, sep] of [
    ["X-Vobiz-Signature-V3", "."],
    ["X-Vobiz-Signature-V2", ""],
  ] as const) {
    const sig = h(name);
    if (!sig) continue;
    present = true;
    const nonce = h(`${name}-Nonce`);
    if (!authToken || !nonce) continue;
    const expected = crypto.createHmac("sha256", authToken).update(`${base}${sep}${nonce}`, "utf8").digest("base64");
    if (safeEqual(sig, expected)) return true;
  }
  return present ? false : null;
}

/** Signature nonces seen in the last 5 minutes: a replayed signed request is ignored, not processed. */
export class NonceCache {
  private seen = new Map<string, number>();
  constructor(private readonly ttlMs = 5 * 60 * 1000) {}

  seenBefore(nonce: string): boolean {
    if (!nonce) return false;
    const now = Date.now();
    for (const [k, exp] of this.seen) if (exp < now) this.seen.delete(k);
    if (this.seen.has(nonce)) return true;
    this.seen.set(nonce, now + this.ttlMs);
    return false;
  }
}

export const compactUuid = (id: string): string => id.replace(/-/g, "").toLowerCase();
export const digitsOnly = (phone: string): string => (phone || "").replace(/\D/g, "");

/** https://host[:port]/... -> wss://host[:port]/vobiz/stream (ws for local http, tests only). */
export function vobizStreamWssUrl(publicStreamUrl: string): string {
  const u = new URL(publicStreamUrl);
  const proto = u.protocol === "http:" || u.protocol === "ws:" ? "ws" : "wss";
  return `${proto}://${u.host}/vobiz/stream`;
}

export function vobizStreamStatusUrl(publicStreamUrl: string): string {
  const u = new URL(publicStreamUrl);
  const proto = u.protocol === "ws:" ? "http:" : u.protocol === "wss:" ? "https:" : u.protocol;
  return `${proto}//${u.host}/vobiz/stream-status`;
}

export interface VobizStreamParams {
  direction: "outbound" | "inbound";
  /** outbound: our call id (token key). inbound: omitted (the key is Vobiz's CallUUID). */
  callId?: string;
  token: string;
  from: string;
  to: string;
}

/**
 * <Response><Stream bidirectional keepCallAlive contentType="audio/x-mulaw;rate=8000" statusCallbackUrl
 * extraHeaders>wss://.../vobiz/stream?...</Stream></Response>. The per-call parameters travel in both the
 * stream URL query and extraHeaders (alphanumeric values only); the stream server accepts either.
 */
export function vobizStreamXml(publicStreamUrl: string, p: VobizStreamParams): string {
  const fields: Record<string, string> = { dir: p.direction, token: p.token, from: digitsOnly(p.from), to: digitsOnly(p.to) };
  if (p.callId) fields.callid = compactUuid(p.callId);
  const entries = Object.entries(fields).filter(([, v]) => v);
  const qs = new URLSearchParams(entries).toString();
  const extra = entries.map(([k, v]) => `${k}=${v}`).join(",");
  const statusQs = new URLSearchParams(entries.filter(([k]) => k === "dir" || k === "token" || k === "callid")).toString();
  const wsUrl = `${vobizStreamWssUrl(publicStreamUrl)}?${qs}`;
  const statusUrl = `${vobizStreamStatusUrl(publicStreamUrl)}?${statusQs}`;
  return (
    `<?xml version="1.0" encoding="UTF-8"?><Response>` +
    `<Stream bidirectional="true" keepCallAlive="true" contentType="audio/x-mulaw;rate=8000" ` +
    `statusCallbackUrl="${xmlAttr(statusUrl)}" statusCallbackMethod="POST" extraHeaders="${xmlAttr(extra)}">` +
    `${xmlAttr(wsUrl)}</Stream></Response>`
  );
}

/** Fixed short message and hang-up (unknown "to" number, missing configuration). */
export function vobizHangupXml(message?: string): string {
  const speak = message ? `<Speak language="en-US">${xmlAttr(message)}</Speak>` : "";
  return `<?xml version="1.0" encoding="UTF-8"?><Response>${speak}<Hangup/></Response>`;
}

/** VobizXML <Dial> transfer response connecting caller to a human destination number. */
export function vobizTransferXml(options: {
  targetNumber: string;
  callerId?: string | null;
  speakText?: string | null;
  actionUrl?: string | null;
}): string {
  const speak = options.speakText ? `<Speak language="en-US">${xmlAttr(options.speakText)}</Speak>` : "";
  const callerAttr = options.callerId ? ` callerId="${xmlAttr(options.callerId)}"` : "";
  const actionAttr = options.actionUrl ? ` action="${xmlAttr(options.actionUrl)}" method="POST"` : "";
  return (
    `<?xml version="1.0" encoding="UTF-8"?><Response>` +
    `${speak}<Dial${callerAttr}${actionAttr}><Number>${xmlAttr(options.targetNumber)}</Number></Dial></Response>`
  );
}
