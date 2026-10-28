import { query } from "../db/index";
import { normalizeE164 } from "../utils/phone";

export interface PhoneNumberRow {
  id: string;
  e164: string;
  tenant_id: string;
  agent_id: string | null;
  label: string | null;
  inbound_enabled: boolean;
  outbound_enabled: boolean;
}

/**
 * Resolves the tenant and agent that own an inbound ExoPhone ("to" of the start event).
 * Returns null when the number is unknown or inbound is disabled for it.
 */
export async function findInboundNumber(rawTo: string): Promise<PhoneNumberRow | null> {
  const e164 = normalizeE164(rawTo);
  if (!e164) {
    return null;
  }
  const res = await query<PhoneNumberRow>(
    `SELECT id, e164, tenant_id, agent_id, label, inbound_enabled, outbound_enabled
     FROM phone_numbers WHERE e164 = $1 AND inbound_enabled = TRUE`,
    [e164]
  );
  return res.rows[0] || null;
}

/**
 * Returns the Exotel caller ID for outbound calls of a tenant: the oldest outbound_enabled number
 * (excluding the Twilio and Vobiz numbers, which their providers use directly from TWILIO_FROM_NUMBER /
 * VOBIZ_FROM_NUMBER).
 */
export async function getOutboundCallerId(tenantId: string): Promise<string | null> {
  const res = await query<{ e164: string }>(
    // The Twilio and Vobiz numbers (labels TWILIO_FROM_NUMBER, VOBIZ_FROM_NUMBER) are never an Exotel caller ID.
    `SELECT e164 FROM phone_numbers
     WHERE tenant_id = $1 AND outbound_enabled = TRUE
       AND COALESCE(label, '') NOT IN ('TWILIO_FROM_NUMBER', 'VOBIZ_FROM_NUMBER')
     ORDER BY created_at ASC LIMIT 1`,
    [tenantId]
  );
  return res.rows[0]?.e164 || null;
}

/**
 * Inserts or updates a phone number mapping (idempotent on e164).
 */
export async function upsertPhoneNumber(input: {
  e164: string;
  tenantId: string;
  agentId?: string | null;
  label?: string | null;
  inboundEnabled?: boolean;
  outboundEnabled?: boolean;
}): Promise<PhoneNumberRow> {
  const e164 = normalizeE164(input.e164);
  if (!e164) {
    throw new Error("Invalid phone number for phone_numbers (not E.164)");
  }
  const res = await query<PhoneNumberRow>(
    `INSERT INTO phone_numbers (e164, tenant_id, agent_id, label, inbound_enabled, outbound_enabled)
     VALUES ($1, $2, $3, $4, $5, $6)
     ON CONFLICT (e164) DO UPDATE SET
       tenant_id = EXCLUDED.tenant_id,
       agent_id = EXCLUDED.agent_id,
       label = EXCLUDED.label,
       inbound_enabled = EXCLUDED.inbound_enabled,
       outbound_enabled = EXCLUDED.outbound_enabled
     RETURNING id, e164, tenant_id, agent_id, label, inbound_enabled, outbound_enabled`,
    [
      e164,
      input.tenantId,
      input.agentId ?? null,
      input.label ?? null,
      input.inboundEnabled ?? true,
      input.outboundEnabled ?? true,
    ]
  );
  return res.rows[0];
}
