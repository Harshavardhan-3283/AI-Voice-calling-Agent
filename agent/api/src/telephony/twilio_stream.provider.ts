import { TelephonyProvider, StartOutboundCallParams, ProviderCallDetails } from "./provider.interface";
import { ProviderConfigError, ProviderCreditError, ProviderPermanentError, ProviderTimeoutError } from "./errors";
import { connectStreamTwiml, twilioStreamSecret, twilioStreamWssUrl } from "./twilioAuth";
import { config } from "../config";
import { query } from "../db/index";
import { isNumberDnc } from "../services/dncService";
import { last4 } from "../utils/phone";

/**
 * Twilio Media Streams provider (TELEPHONY_PROVIDER=twilio_stream). docs/telephony/twilio-stream.md.
 *
 *   POST https://api.twilio.com/2010-04-01/Accounts/{AccountSid}/Calls.json  (Basic: AccountSid:AuthToken)
 *   To = lead, From = TWILIO_FROM_NUMBER, Twiml = <Connect><Stream url="wss://<stream host>/twilio/stream">
 *   with <Parameter>s call_id, direction=outbound, from, to, secret; StatusCallback = PUBLIC_API_URL +
 *   /webhooks/twilio/status?call_id=<id> with events initiated, ringing, answered, completed.
 */
export const DEFAULT_TWILIO_API_TIMEOUT_MS = 10000;

const PERMANENT_ERRORS: Record<number, string> = {
  21219: "twilio_to_not_verified", // trial: 'To' number not verified
  21215: "twilio_geo_permission", // Voice geographic permissions block the destination
};
const CREDIT_ERRORS = new Set([20003, 20005]); // permission denied / account not active (suspended, balance 0)

export function readTwilioConfig(env: NodeJS.ProcessEnv = process.env) {
  return {
    accountSid: (env.TWILIO_ACCOUNT_SID || "").trim(),
    authToken: (env.TWILIO_AUTH_TOKEN || "").trim(),
    fromNumber: (env.TWILIO_FROM_NUMBER || "").replace(/[^\d+]/g, "").trim(),
    publicStreamUrl: (env.PUBLIC_STREAM_URL || "").trim(),
    publicApiUrl: (env.PUBLIC_API_URL || "").trim().replace(/\/+$/, ""),
    apiBase: (env.TWILIO_API_BASE_URL || "https://api.twilio.com").replace(/\/+$/, ""),
    timeoutMs: parseInt(env.TWILIO_API_TIMEOUT_MS || String(DEFAULT_TWILIO_API_TIMEOUT_MS), 10),
  };
}

export function missingTwilioConfig(env: NodeJS.ProcessEnv = process.env): string[] {
  const c = readTwilioConfig(env);
  const missing: string[] = [];
  if (!c.accountSid) missing.push("TWILIO_ACCOUNT_SID");
  if (!c.authToken) missing.push("TWILIO_AUTH_TOKEN");
  if (!c.fromNumber) missing.push("TWILIO_FROM_NUMBER");
  if (!c.publicStreamUrl) missing.push("PUBLIC_STREAM_URL");
  return missing;
}

export class TwilioStreamProvider implements TelephonyProvider {
  public readonly name = "twilio_stream";
  private cfg: ReturnType<typeof readTwilioConfig>;

  constructor(env: NodeJS.ProcessEnv = process.env) {
    const missing = missingTwilioConfig(env);
    if (missing.length > 0) {
      throw new ProviderConfigError(
        `TwilioStreamProvider cannot place calls: ${missing.join(", ")} not set. See docs/telephony/twilio-test-call.md.`
      );
    }
    this.cfg = readTwilioConfig(env);
  }

  private callsUrl(): string {
    return `${this.cfg.apiBase}/2010-04-01/Accounts/${encodeURIComponent(this.cfg.accountSid)}/Calls`;
  }

  private authHeader(): string {
    return `Basic ${Buffer.from(`${this.cfg.accountSid}:${this.cfg.authToken}`).toString("base64")}`;
  }

  /** Inline TwiML for an outbound call (exported for tests). */
  public outboundTwiml(callId: string, leadPhone: string): string {
    return connectStreamTwiml(twilioStreamWssUrl(this.cfg.publicStreamUrl), {
      call_id: callId,
      direction: "outbound",
      from: leadPhone,
      to: this.cfg.fromNumber,
      secret: twilioStreamSecret(this.cfg.authToken, callId, "outbound"),
    });
  }

  public async startOutboundCall(params: StartOutboundCallParams): Promise<{ providerCallId: string }> {
    const { callId, lead } = params;

    // Allowlist and DNC are also checked here (defence in depth; the dial gate checks them first).
    if (!config.isProduction && !config.dialAllowlist.includes(lead.phone_e164)) {
      throw new Error(`DEV_ALLOWLIST_BLOCKED: number ${last4(lead.phone_e164)} is not on DIAL_ALLOWLIST`);
    }
    if (await isNumberDnc(lead.tenant_id, lead.phone_e164)) {
      throw new Error(`DNC_BLOCKED: number ${last4(lead.phone_e164)} is on the Do Not Call list`);
    }

    const form = new URLSearchParams();
    form.append("To", lead.phone_e164);
    form.append("From", this.cfg.fromNumber);
    form.append("Twiml", this.outboundTwiml(callId, lead.phone_e164));
    if (this.cfg.publicApiUrl) {
      form.append("StatusCallback", `${this.cfg.publicApiUrl}/webhooks/twilio/status?call_id=${encodeURIComponent(callId)}`);
      form.append("StatusCallbackMethod", "POST");
      for (const ev of ["initiated", "ringing", "answered", "completed"]) form.append("StatusCallbackEvent", ev);
    } else {
      console.warn(`[TwilioStreamProvider] call=${callId} PUBLIC_API_URL not set; no StatusCallback sent`);
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.cfg.timeoutMs);
    let status: number;
    let body: any = {};
    try {
      const resp = await fetch(`${this.callsUrl()}.json`, {
        method: "POST",
        headers: { Authorization: this.authHeader(), "Content-Type": "application/x-www-form-urlencoded" },
        body: form.toString(),
        signal: controller.signal,
      });
      status = resp.status;
      const text = await resp.text();
      try {
        body = JSON.parse(text);
      } catch {
        body = {};
      }
    } catch (err: any) {
      if (err?.name === "AbortError" || controller.signal.aborted) {
        throw new ProviderTimeoutError(`Twilio Calls request timed out after ${this.cfg.timeoutMs} ms (call=${callId})`);
      }
      throw new Error(`Twilio Calls request failed (call=${callId}): ${err?.message || err}`);
    } finally {
      clearTimeout(timer);
    }

    if (status < 200 || status >= 300) {
      const code = Number(body?.code) || 0;
      if (PERMANENT_ERRORS[code]) {
        throw new ProviderPermanentError(`Twilio refused the call: error ${code} (call=${callId})`, PERMANENT_ERRORS[code]);
      }
      if (CREDIT_ERRORS.has(code) || status === 401) {
        throw new ProviderCreditError(`Twilio refused the request: error ${code || status} (call=${callId})`, status);
      }
      throw new Error(`Twilio Calls returned HTTP ${status}${code ? ` error ${code}` : ""} (call=${callId})`);
    }

    const sid = String(body?.sid || "");
    if (!sid) {
      throw new Error(`Twilio response had no call sid (call=${callId})`);
    }
    await query(`INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'twilio_dial_initiated', $2)`, [
      callId,
      JSON.stringify({
        provider: "twilio_stream",
        provider_call_id: sid,
        to_last4: last4(lead.phone_e164),
        from_last4: last4(this.cfg.fromNumber),
        status_callback: Boolean(this.cfg.publicApiUrl),
      }),
    ]);
    return { providerCallId: sid };
  }

  public async getCallDetails(providerCallId: string): Promise<ProviderCallDetails | null> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.cfg.timeoutMs);
    try {
      const resp = await fetch(`${this.callsUrl()}/${encodeURIComponent(providerCallId)}.json`, {
        headers: { Authorization: this.authHeader() },
        signal: controller.signal,
      });
      if (!resp.ok) return null;
      const body: any = await resp.json();
      if (!body?.status) return null;
      const dur = body.duration;
      return {
        status: String(body.status),
        durationSeconds: dur !== undefined && dur !== null && !isNaN(Number(dur)) ? Number(dur) : undefined,
      };
    } catch {
      return null;
    } finally {
      clearTimeout(timer);
    }
  }

  public async hangup(providerCallId: string): Promise<void> {
    try {
      const form = new URLSearchParams();
      form.append("Status", "completed");
      await fetch(`${this.callsUrl()}/${encodeURIComponent(providerCallId)}.json`, {
        method: "POST",
        headers: { Authorization: this.authHeader(), "Content-Type": "application/x-www-form-urlencoded" },
        body: form.toString(),
      });
    } catch (err: any) {
      console.warn(`[TwilioStreamProvider] hangup failed: ${err.message}`);
    }
  }
}
