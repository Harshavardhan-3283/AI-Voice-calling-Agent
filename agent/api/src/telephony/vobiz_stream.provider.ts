import { TelephonyProvider, StartOutboundCallParams, ProviderCallDetails, TransferCallParams, TransferCallResult } from "./provider.interface";
import { ProviderConfigError, ProviderCreditError, ProviderPermanentError, ProviderTimeoutError } from "./errors";
import { vobizStreamToken } from "./vobizAuth";
import { config } from "../config";
import { query } from "../db/index";
import { isNumberDnc } from "../services/dncService";
import { last4 } from "../utils/phone";

/**
 * Vobiz provider (TELEPHONY_PROVIDER=vobiz_stream). docs/telephony/vobiz-stream.md.
 *
 *   POST {VOBIZ_API_BASE_URL}/api/v1/Account/{auth_id}/Call/   headers X-Auth-ID, X-Auth-Token, JSON body
 *   from = VOBIZ_FROM_NUMBER, to = lead, answer_url = PUBLIC_API_URL/webhooks/vobiz/answer?call_id&token,
 *   ring_url and hangup_url = PUBLIC_API_URL/webhooks/vobiz/status?call_id&token. Response: request_uuid
 *   (= CallUUID). The answer webhook returns the bidirectional <Stream> XML.
 */
export const DEFAULT_VOBIZ_API_TIMEOUT_MS = 10000;
export const VOBIZ_TIME_LIMIT_SECONDS = 1800; // carrier-side cap; the agent's own limits end calls earlier

// 401 bad credentials, 402 insufficient balance, 403 account inactive / suspended (docs: Errors, Make Call)
const CREDIT_HTTP_STATUSES = new Set([401, 402, 403]);
const NOT_PERMITTED_PATTERN = /barred|not permitted|geo ?permission/i;

export function readVobizConfig(env: NodeJS.ProcessEnv = process.env) {
  return {
    authId: (env.VOBIZ_AUTH_ID || "").trim(),
    authToken: (env.VOBIZ_AUTH_TOKEN || "").trim(),
    fromNumber: (env.VOBIZ_FROM_NUMBER || "").replace(/[^\d+]/g, "").trim(),
    publicStreamUrl: (env.PUBLIC_STREAM_URL || "").trim(),
    publicApiUrl: (env.PUBLIC_API_URL || "").trim().replace(/\/+$/, ""),
    apiBase: (env.VOBIZ_API_BASE_URL || "https://api.vobiz.ai").replace(/\/+$/, ""),
    timeoutMs: parseInt(env.VOBIZ_API_TIMEOUT_MS || String(DEFAULT_VOBIZ_API_TIMEOUT_MS), 10),
  };
}

export function missingVobizConfig(env: NodeJS.ProcessEnv = process.env): string[] {
  const c = readVobizConfig(env);
  const missing: string[] = [];
  if (!c.authId) missing.push("VOBIZ_AUTH_ID");
  if (!c.authToken) missing.push("VOBIZ_AUTH_TOKEN");
  if (!c.fromNumber) missing.push("VOBIZ_FROM_NUMBER");
  if (!c.publicApiUrl) missing.push("PUBLIC_API_URL");
  if (!c.publicStreamUrl) missing.push("PUBLIC_STREAM_URL");
  return missing;
}

/** Error text of a Vobiz error body: {"error": {"code", "message"}} or {"error": "..."}; never logged in full. */
function errorText(body: any): string {
  const e = body?.error;
  if (typeof e === "string") return e;
  return [e?.code, e?.message, body?.message].filter(Boolean).join(" ");
}

export class VobizStreamProvider implements TelephonyProvider {
  public readonly name = "vobiz_stream";
  private cfg: ReturnType<typeof readVobizConfig>;

  constructor(env: NodeJS.ProcessEnv = process.env) {
    const missing = missingVobizConfig(env);
    if (missing.length > 0) {
      throw new ProviderConfigError(
        `VobizStreamProvider cannot place calls: ${missing.join(", ")} not set. See docs/telephony/vobiz-test-call.md.`
      );
    }
    this.cfg = readVobizConfig(env);
  }

  private callUrl(callUuid?: string): string {
    const base = `${this.cfg.apiBase}/api/v1/Account/${encodeURIComponent(this.cfg.authId)}/Call/`;
    return callUuid ? `${base}${encodeURIComponent(callUuid)}/` : base;
  }

  private headers(json = false): Record<string, string> {
    const h: Record<string, string> = { "X-Auth-ID": this.cfg.authId, "X-Auth-Token": this.cfg.authToken };
    if (json) h["Content-Type"] = "application/json";
    return h;
  }

  /** Webhook URL with the call id and the per-call token (exported for tests). */
  public webhookUrl(
    pathname: "answer" | "status" | "transfer" | "transfer-status",
    callId: string,
    extra?: Record<string, string>
  ): string {
    const token = vobizStreamToken(this.cfg.authToken, callId, "outbound");
    const qs = new URLSearchParams({ call_id: callId, token, ...(extra || {}) }).toString();
    return `${this.cfg.publicApiUrl}/webhooks/vobiz/${pathname}?${qs}`;
  }

  private async request(url: string, init: RequestInit): Promise<{ status: number; body: any }> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.cfg.timeoutMs);
    try {
      const resp = await fetch(url, { ...init, signal: controller.signal });
      const text = await resp.text();
      let body: any = {};
      try {
        body = text ? JSON.parse(text) : {};
      } catch {
        body = {};
      }
      return { status: resp.status, body };
    } finally {
      clearTimeout(timer);
    }
  }

  public async startOutboundCall(params: StartOutboundCallParams): Promise<{ providerCallId: string }> {
    const { callId, lead } = params;
    const fromNumber = params.fromNumber?.trim() || this.cfg.fromNumber;

    // Allowlist and DNC are also checked here (defence in depth; the dial gate checks them first).
    if (!config.isProduction && !config.dialAllowlist.includes(lead.phone_e164)) {
      throw new Error(`DEV_ALLOWLIST_BLOCKED: number ${last4(lead.phone_e164)} is not on DIAL_ALLOWLIST`);
    }
    if (await isNumberDnc(lead.tenant_id, lead.phone_e164)) {
      throw new Error(`DNC_BLOCKED: number ${last4(lead.phone_e164)} is on the Do Not Call list`);
    }

    const statusUrl = this.webhookUrl("status", callId);
    const payload: Record<string, any> = {
      from: fromNumber,
      to: lead.phone_e164,
      answer_url: this.webhookUrl("answer", callId),
      answer_method: "POST",
      ring_url: statusUrl,
      ring_method: "POST",
      hangup_url: statusUrl,
      hangup_method: "POST",
      time_limit: VOBIZ_TIME_LIMIT_SECONDS,
    };
    if (process.env.VOBIZ_HANGUP_ON_RING_SECONDS) {
      const s = parseInt(process.env.VOBIZ_HANGUP_ON_RING_SECONDS, 10);
      if (s > 0) payload.hangup_on_ring = s;
    }

    let status: number;
    let body: any;
    try {
      ({ status, body } = await this.request(this.callUrl(), {
        method: "POST",
        headers: this.headers(true),
        body: JSON.stringify(payload),
      }));
    } catch (err: any) {
      if (err?.name === "AbortError") {
        throw new ProviderTimeoutError(`Vobiz Make Call request timed out after ${this.cfg.timeoutMs} ms (call=${callId})`);
      }
      throw new Error(`Vobiz Make Call request failed (call=${callId}): ${err?.message || err}`);
    }

    if (status < 200 || status >= 300) {
      const text = errorText(body);
      if (CREDIT_HTTP_STATUSES.has(status)) {
        throw new ProviderCreditError(`Vobiz refused the request: HTTP ${status} (call=${callId})`, status);
      }
      if (NOT_PERMITTED_PATTERN.test(text)) {
        throw new ProviderPermanentError(
          `Vobiz refused the destination: HTTP ${status} (call=${callId})`,
          "vobiz_destination_not_permitted"
        );
      }
      throw new Error(`Vobiz Make Call returned HTTP ${status}${text ? `: ${text}` : ""} (call=${callId})`);
    }

    const uuid = String(body?.request_uuid || body?.call_uuid || "");
    if (!uuid) {
      throw new Error(`Vobiz response had no request_uuid (call=${callId})`);
    }
    await query(`INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'vobiz_dial_initiated', $2)`, [
      callId,
      JSON.stringify({
        provider: "vobiz_stream",
        provider_call_id: uuid,
        to_last4: last4(lead.phone_e164),
        from_last4: last4(fromNumber),
      }),
    ]);
    return { providerCallId: uuid };
  }

  /**
   * Read-only call state for the reconciler. Live calls: GET .../Call/{uuid}/?status=live -> call_status.
   * Ended calls: GET .../Call/{uuid}/ returns the call record (answer_time, call_duration, hangup_cause_code).
   */
  public async getCallDetails(providerCallId: string): Promise<ProviderCallDetails | null> {
    try {
      const live = await this.request(`${this.callUrl(providerCallId)}?status=live`, { headers: this.headers() });
      if (live.status === 200 && live.body?.call_status) {
        return { status: String(live.body.call_status) };
      }
      const rec = await this.request(this.callUrl(providerCallId), { headers: this.headers() });
      if (rec.status !== 200 || !rec.body?.call_uuid) return null;
      const dur = Number(rec.body.call_duration);
      if (rec.body.answer_time) {
        return { status: "completed", durationSeconds: isNaN(dur) ? undefined : dur };
      }
      return { status: vobizUnansweredStatus(Number(rec.body.hangup_cause_code) || 0) };
    } catch {
      return null;
    }
  }

  /**
   * Live call transfer via Vobiz Call Management API:
   *   POST .../Account/{authId}/Call/{providerCallId}/ { url: .../webhooks/vobiz/transfer?..., method: "POST" }
   */
  public async transferCall(params: TransferCallParams): Promise<TransferCallResult> {
    const target = (params.targetNumber || "").trim();
    if (!/^\+[1-9]\d{6,14}$/.test(target)) {
      return { ok: false, reason: "invalid_destination" };
    }
    if (!params.providerCallId) {
      return { ok: false, reason: "missing_provider_call_id" };
    }
    const callerId = (params.callerId || this.cfg.fromNumber || "").trim();
    const extra: Record<string, string> = { to: target };
    if (callerId) extra.caller_id = callerId;
    const transferUrl = this.webhookUrl("transfer", params.callId, extra);

    let status: number;
    let body: any;
    try {
      ({ status, body } = await this.request(this.callUrl(params.providerCallId), {
        method: "POST",
        headers: this.headers(true),
        body: JSON.stringify({ url: transferUrl, method: "POST" }),
      }));
    } catch (err: any) {
      if (err?.name === "AbortError") {
        return { ok: false, reason: "carrier_timeout" };
      }
      return { ok: false, reason: err?.message || "carrier_request_failed" };
    }

    if (status < 200 || status >= 300) {
      const text = errorText(body);
      console.warn(`[VobizStreamProvider] transfer rejected HTTP ${status} for call=${params.callId}`);
      return { ok: false, reason: text ? `http_${status}:${text}` : `http_${status}` };
    }
    return { ok: true };
  }

  /** DELETE .../Call/{uuid}/ (204). Used after the agent ended a call; an already ended call is fine. */
  public async hangup(providerCallId: string): Promise<void> {
    try {
      await this.request(this.callUrl(providerCallId), { method: "DELETE", headers: this.headers() });
    } catch (err: any) {
      console.warn(`[VobizStreamProvider] hangup failed: ${err?.name || "error"}`);
    }
  }
}

/** Hangup cause code of an unanswered call -> internal terminal status (docs: Hangup Causes). */
export function vobizUnansweredStatus(code: number): string {
  if (code === 3010 || code === 3100) return "busy";
  if (code === 3000 || code === 6010) return "no-answer";
  return "failed";
}
