import { query } from "../db/index";
import { TelephonyProvider } from "../telephony/provider.interface";
import { getTelephonyProvider } from "../telephony/index";
import {
  ProviderConfigError,
  ProviderCreditError,
  ProviderPermanentError,
  ProviderTimeoutError,
} from "../telephony/errors";
import {
  CREDIT_BLOCK_RECHECK_MS,
  isProviderCreditBlocked,
  logCreditErrorRateLimited,
  markProviderCreditBlocked,
} from "./providerHealth";
import { last4 } from "../utils/phone";

export type DispatchResult = "placed" | "unknown" | "credit" | "failed";

export interface DispatchLead {
  id: string;
  name: string;
  phone_e164: string;
  tenant_id: string;
}

export interface DispatchAgent {
  id: string;
  name: string;
  voice: string;
  system_prompt: string;
  project_name: string;
  company_name: string;
}

/** Returns the primary (oldest) voice agent configured for a tenant, or null. */
export async function findPrimaryAgent(tenantId: string): Promise<DispatchAgent | null> {
  const res = await query<DispatchAgent>(
    "SELECT id, name, voice, system_prompt, project_name, company_name FROM agents WHERE tenant_id = $1 ORDER BY created_at ASC LIMIT 1",
    [tenantId]
  );
  return res.rows[0] || null;
}

/**
 * Returns a reason string when the dialer must not start a new call right now
 * (provider credit block or provider misconfiguration), else null.
 */
export async function getDialBlockReason(): Promise<"provider_credit" | null> {
  if (await isProviderCreditBlocked()) {
    await logCreditErrorRateLimited(
      "[Dialer] ERROR provider_credit: the provider rejected a call for credit/payment. " +
        "Dialing is paused. Top up the account, then clear the block " +
        "(POST /internal/telephony/credit-block/clear)."
    );
    return "provider_credit";
  }
  return null;
}

/**
 * Resolves the configured provider. A ProviderConfigError (e.g. VOBIZ_FROM_NUMBER or
 * VOBIZ_AUTH_ID missing) is logged with its clear message and returned as null.
 */
export function resolveProviderOrNull(): TelephonyProvider | null {
  try {
    return getTelephonyProvider();
  } catch (err: any) {
    if (err instanceof ProviderConfigError) {
      console.error(`[Dialer] ERROR ${err.message}`);
      return null;
    }
    throw err;
  }
}

/**
 * Places the call through the provider. The call row must already exist (created before the
 * API request so a fast start event or callback always finds it).
 */
export async function dispatchOutboundCall(params: {
  provider: TelephonyProvider;
  callId: string;
  lead: DispatchLead;
  agent: DispatchAgent;
  callbackId?: string;
  fromNumber?: string | null;
}): Promise<DispatchResult> {
  const { provider, callId, lead, agent, callbackId, fromNumber } = params;
  try {
    const { providerCallId } = await provider.startOutboundCall({
      callId,
      lead: {
        id: lead.id,
        name: lead.name,
        phone_e164: lead.phone_e164,
        tenant_id: lead.tenant_id,
      },
      fromNumber,
      agentConfig: {
        id: agent.id,
        name: agent.name,
        voice: agent.voice,
        systemPrompt: agent.system_prompt,
        projectName: agent.project_name,
        companyName: agent.company_name,
      },
    });

    // Only move queued -> ringing: a callback or start event may already have advanced the row.
    await query(
      `UPDATE calls
       SET provider_call_id = COALESCE(provider_call_id, $1),
           status = CASE WHEN status IN ('queued', 'unknown') THEN 'ringing' ELSE status END
       WHERE id = $2`,
      [providerCallId, callId]
    );
    console.log(
      `[Dialer Worker] call=${callId} initiated via ${provider.name} (provider ID: ${providerCallId}) to ${last4(lead.phone_e164)}`
    );
    return "placed";
  } catch (err: any) {
    if (err instanceof ProviderTimeoutError) {
      // The call may have been placed: keep it active as 'unknown' and reconcile it from the
      // next status callback (matched by CustomField = call id) or the reconciler.
      await query("UPDATE calls SET status = 'unknown' WHERE id = $1 AND status = 'queued'", [callId]);
      await query(
        `INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'provider_request_timeout', $2)`,
        [callId, JSON.stringify({ provider: provider.name, message: err.message })]
      );
      console.warn(`[Dialer Worker] call=${callId} provider request timed out; status 'unknown' until reconciled`);
      return "unknown";
    }

    if (err instanceof ProviderPermanentError) {
      await recordPermanentFailure({ callId, leadId: lead.id, provider: provider.name, reason: err.reason, callbackId });
      return "failed";
    }

    if (err instanceof ProviderCreditError) {
      await recordCreditFailure({ callId, leadId: lead.id, provider: provider.name, httpStatus: err.httpStatus, callbackId });
      return "credit";
    }

    console.error(`[Dialer Worker] Telephony dispatch failed for call=${callId}: ${err?.message || err}`);
    await query("UPDATE calls SET status = 'failed', outcome = 'telephony_dispatch_error' WHERE id = $1", [callId]);
    if (callbackId) {
      await query("UPDATE callbacks SET status = 'scheduled', reason = 'telephony_dispatch_error' WHERE id = $1", [
        callbackId,
      ]);
    }
    await query("UPDATE leads SET status = 'pending' WHERE id = $1", [lead.id]);
    return "failed";
  }
}

/**
 * A retry cannot fix this (e.g. Vobiz: destination barred): the call is
 * failed with the reason as outcome, the lead is blocked, no retry. Used by dispatch and status webhooks.
 */
export async function recordPermanentFailure(p: {
  callId: string;
  leadId: string;
  provider: string;
  reason: string;
  callbackId?: string;
}): Promise<void> {
  await query("UPDATE calls SET status = 'failed', outcome = $1, ended_at = COALESCE(ended_at, NOW()) WHERE id = $2", [
    p.reason,
    p.callId,
  ]);
  await query(`INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'provider_permanent_error', $2)`, [
    p.callId,
    JSON.stringify({ provider: p.provider, reason: p.reason }),
  ]);
  await query("UPDATE leads SET status = 'blocked' WHERE id = $1", [p.leadId]);
  if (p.callbackId) {
    await query("UPDATE callbacks SET status = 'failed', reason = $1 WHERE id = $2", [p.reason, p.callbackId]);
  }
  console.error(`[Dialer Worker] call=${p.callId} refused by ${p.provider}: ${p.reason} (no retry)`);
}

/**
 * Credit, payment, authentication or suspension refusal: the call is failed 'provider_credit', the attempt is
 * given back, and the dialer pauses (one ERROR line per 30 minutes). Used by dispatch and status webhooks.
 */
export async function recordCreditFailure(p: {
  callId: string;
  leadId: string;
  provider: string;
  httpStatus: number;
  callbackId?: string;
}): Promise<void> {
  await query(
    "UPDATE calls SET status = 'failed', outcome = 'provider_credit', ended_at = COALESCE(ended_at, NOW()) WHERE id = $1",
    [p.callId]
  );
  await query(`INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'provider_credit_error', $2)`, [
    p.callId,
    JSON.stringify({ provider: p.provider, http_status: p.httpStatus }),
  ]);
  // The call was never placed: give the attempt back and pause the dialer.
  await query(
    "UPDATE leads SET status = 'pending', attempts = GREATEST(attempts - 1, 0), next_attempt_at = NOW() + ($1 || ' milliseconds')::INTERVAL WHERE id = $2",
    [CREDIT_BLOCK_RECHECK_MS, p.leadId]
  );
  if (p.callbackId) {
    await query(
      "UPDATE callbacks SET status = 'scheduled', attempts = GREATEST(attempts - 1, 0), reason = 'provider_credit' WHERE id = $1",
      [p.callbackId]
    );
  }
  await markProviderCreditBlocked({ provider: p.provider, httpStatus: p.httpStatus, callId: p.callId });
  await logCreditErrorRateLimited(
    `[Dialer] ERROR provider_credit: call=${p.callId} rejected by ${p.provider} (HTTP ${p.httpStatus}). ` +
      "Dialing is paused until the block is cleared."
  );
}
