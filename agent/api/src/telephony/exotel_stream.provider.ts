import { TelephonyProvider, StartOutboundCallParams, ProviderCallDetails } from "./provider.interface";
import { ProviderConfigError, ProviderCreditError, ProviderTimeoutError } from "./errors";
import { config } from "../config";
import { query } from "../db/index";
import { isNumberDnc } from "../services/dncService";
import { getOutboundCallerId } from "../services/phoneNumberService";
import { last4 } from "../utils/phone";

/**
 * Exotel Stream Telephony Provider (Voicebot applet, outbound).
 *
 * Uses the documented "Outgoing call to a call flow" API
 * (https://developer.exotel.com/docs/voice-v1/api-reference/outgoing-call-to-flow):
 *   POST https://<subdomain>/v1/Accounts/<sid>/Calls/connect(.json)
 *   From     = customer number (called first)
 *   CallerId = ExoPhone (from phone_numbers, outbound_enabled, lead's tenant)
 *   Url      = flow URL http://my.exotel.com/<sid>/exoml/start_voice/<app_id> (EXOTEL_FLOW_URL)
 *   CustomField = our call id (max 128 chars; returned in the status callback)
 * The ".json" suffix selects a JSON response; the default response is XML, which is also parsed.
 *
 * Linking (R6.3): the stream's start event carries call_sid, which is the Call Sid returned
 * by this request (stored as calls.provider_call_id). Status callbacks carry CallSid and CustomField.
 */
export const DEFAULT_EXOTEL_API_TIMEOUT_MS = 10000;

const CREDIT_MESSAGE_PATTERN = /(balance|credit|recharge|insufficient|payment|fund)/i;

export function readExotelStreamConfig(env: NodeJS.ProcessEnv = process.env) {
  return {
    callerIdSeed: (env.EXOTEL_CALLER_ID || "").trim(),
    flowUrl: (env.EXOTEL_FLOW_URL || "").trim(),
    apiKey: env.EXOTEL_API_KEY || "",
    apiToken: env.EXOTEL_API_TOKEN || "",
    accountSid: env.EXOTEL_ACCOUNT_SID || "",
    subdomain: env.EXOTEL_SUBDOMAIN || config.exotelSubdomain,
    publicApiUrl: (env.PUBLIC_API_URL || "").trim().replace(/\/+$/, ""),
    webhookSecret: env.TELEPHONY_WEBHOOK_SECRET || config.telephonyWebhookSecret,
    timeoutMs: parseInt(env.EXOTEL_API_TIMEOUT_MS || String(DEFAULT_EXOTEL_API_TIMEOUT_MS), 10),
  };
}

/**
 * Returns the names of missing variables that prevent outbound calls (empty when ready).
 */
export function missingExotelStreamConfig(env: NodeJS.ProcessEnv = process.env): string[] {
  const cfg = readExotelStreamConfig(env);
  const missing: string[] = [];
  if (!cfg.callerIdSeed) missing.push("EXOTEL_CALLER_ID");
  if (!cfg.flowUrl) missing.push("EXOTEL_FLOW_URL");
  if (!cfg.apiKey) missing.push("EXOTEL_API_KEY");
  if (!cfg.apiToken) missing.push("EXOTEL_API_TOKEN");
  if (!cfg.accountSid) missing.push("EXOTEL_ACCOUNT_SID");
  return missing;
}

/**
 * Extracts the Call Sid from a JSON or XML connect response.
 */
export function parseCallSid(bodyText: string): string | null {
  try {
    const json = JSON.parse(bodyText);
    const sid = json?.Call?.Sid || json?.call?.sid || json?.Sid;
    if (sid) return String(sid);
  } catch {
    // not JSON; fall through to XML
  }
  const match = bodyText.match(/<Sid>\s*([^<\s]+)\s*<\/Sid>/i);
  return match ? match[1] : null;
}

export class ExotelStreamProvider implements TelephonyProvider {
  public readonly name = "exotel_stream";

  private baseUrl: string;
  private cfg: ReturnType<typeof readExotelStreamConfig>;

  constructor(customBaseUrl?: string, env: NodeJS.ProcessEnv = process.env) {
    const missing = missingExotelStreamConfig(env);
    if (missing.length > 0) {
      throw new ProviderConfigError(
        `ExotelStreamProvider cannot place outbound calls: ${missing.join(", ")} not set. ` +
          "Set them in .env (see docs/telephony/first-live-call.md). Inbound calls are not affected."
      );
    }
    this.cfg = readExotelStreamConfig(env);
    this.baseUrl =
      customBaseUrl ||
      env.EXOTEL_REST_API_BASE_URL ||
      `https://${this.cfg.subdomain}/v1/Accounts/${this.cfg.accountSid}`;
  }

  private authHeader(): string {
    return `Basic ${Buffer.from(`${this.cfg.apiKey}:${this.cfg.apiToken}`).toString("base64")}`;
  }

  private statusCallbackUrl(): string | null {
    if (!this.cfg.publicApiUrl) return null;
    const secret = encodeURIComponent(this.cfg.webhookSecret);
    return `${this.cfg.publicApiUrl}/webhooks/telephony/status?secret=${secret}`;
  }

  private async hasRecordingConsent(leadId: string): Promise<boolean> {
    try {
      const res = await query<{ id: string }>(
        `SELECT id FROM consent_logs WHERE lead_id = $1 LIMIT 1`,
        [leadId]
      );
      return res.rows.length > 0;
    } catch {
      return false;
    }
  }

  public async startOutboundCall(params: StartOutboundCallParams): Promise<{ providerCallId: string }> {
    const { callId, lead } = params;

    // 1. Safety: dev allowlist (also enforced by the dial gate)
    if (!config.isProduction && !config.dialAllowlist.includes(lead.phone_e164)) {
      throw new Error(
        `DEV_ALLOWLIST_BLOCKED: number ${last4(lead.phone_e164)} is not on DIAL_ALLOWLIST in ${config.nodeEnv}.`
      );
    }

    // 2. DNC re-check at dial time
    if (await isNumberDnc(lead.tenant_id, lead.phone_e164)) {
      throw new Error(`DNC_BLOCKED: number ${last4(lead.phone_e164)} is on the Do Not Call list.`);
    }

    // 3. Caller ID from phone_numbers (EXOTEL_CALLER_ID is only the seed value)
    const callerId = await getOutboundCallerId(lead.tenant_id);
    if (!callerId) {
      throw new ProviderConfigError(
        "CALLER_ID_NOT_CONFIGURED: no outbound_enabled number in phone_numbers for this tenant. " +
          "Run `npm run seed:phone-numbers` after setting EXOTEL_CALLER_ID."
      );
    }

    const recordingConsent = await this.hasRecordingConsent(lead.id);

    const form = new URLSearchParams();
    form.append("From", lead.phone_e164);
    form.append("CallerId", callerId);
    form.append("Url", this.cfg.flowUrl);
    form.append("CallType", "trans");
    form.append("CustomField", callId);
    if (recordingConsent) {
      form.append("Record", "true");
    }
    const callbackUrl = this.statusCallbackUrl();
    if (callbackUrl) {
      form.append("StatusCallback", callbackUrl);
      form.append("StatusCallbackContentType", "application/json");
      form.append("StatusCallbackEvents[]", "terminal");
      form.append("StatusCallbackEvents[]", "answered");
    } else {
      console.warn(`[ExotelStreamProvider] call=${callId} PUBLIC_API_URL not set; no StatusCallback sent`);
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.cfg.timeoutMs);
    let status: number;
    let bodyText: string;
    try {
      const resp = await fetch(`${this.baseUrl}/Calls/connect.json`, {
        method: "POST",
        headers: {
          Authorization: this.authHeader(),
          "Content-Type": "application/x-www-form-urlencoded",
        },
        body: form.toString(),
        signal: controller.signal,
      });
      status = resp.status;
      bodyText = await resp.text();
    } catch (err: any) {
      if (err?.name === "AbortError" || controller.signal.aborted) {
        throw new ProviderTimeoutError(
          `Exotel connect request timed out after ${this.cfg.timeoutMs} ms (call=${callId})`
        );
      }
      throw new Error(`Exotel connect request failed (call=${callId}): ${err?.message || err}`);
    } finally {
      clearTimeout(timer);
    }

    if (status === 402 || (status === 403 && CREDIT_MESSAGE_PATTERN.test(bodyText))) {
      throw new ProviderCreditError(
        `Exotel rejected the call for credit/payment (HTTP ${status}, call=${callId})`,
        status
      );
    }
    if (status < 200 || status >= 300) {
      // Body may echo numbers; log only the status code.
      throw new Error(`Exotel connect returned HTTP ${status} (call=${callId})`);
    }

    const providerCallId = parseCallSid(bodyText);
    if (!providerCallId) {
      throw new Error(`Exotel connect response had no Call Sid (call=${callId})`);
    }

    await query(
      `INSERT INTO call_events (call_id, type, payload_json)
       VALUES ($1, 'exotel_stream_dial_initiated', $2)`,
      [
        callId,
        JSON.stringify({
          provider: "exotel_stream",
          to_last4: last4(lead.phone_e164),
          caller_id_last4: last4(callerId),
          provider_call_id: providerCallId,
          recording_enabled: recordingConsent,
          status_callback: Boolean(callbackUrl),
        }),
      ]
    );

    return { providerCallId };
  }

  public async getCallDetails(providerCallId: string): Promise<ProviderCallDetails | null> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.cfg.timeoutMs);
    try {
      const resp = await fetch(`${this.baseUrl}/Calls/${encodeURIComponent(providerCallId)}.json?details=true`, {
        method: "GET",
        headers: { Authorization: this.authHeader() },
        signal: controller.signal,
      });
      if (!resp.ok) return null;
      const json: any = await resp.json();
      const call = json?.Call || json;
      if (!call?.Status) return null;
      const dur = call?.Details?.ConversationDuration ?? call?.Duration;
      return {
        status: String(call.Status),
        durationSeconds: dur !== undefined && !isNaN(Number(dur)) ? Number(dur) : undefined,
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
      await fetch(`${this.baseUrl}/Calls/${encodeURIComponent(providerCallId)}.json`, {
        method: "POST",
        headers: {
          Authorization: this.authHeader(),
          "Content-Type": "application/x-www-form-urlencoded",
        },
        body: form.toString(),
      });
    } catch (err: any) {
      console.warn(`[ExotelStreamProvider] hangup failed for ${providerCallId}: ${err.message}`);
    }
  }
}
