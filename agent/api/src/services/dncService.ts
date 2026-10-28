import { query } from "../db/index";
import { normalizeIndianPhone } from "../utils/phone";
import { AppError } from "../middleware/errorHandler";

export interface DncRecord {
  id: string;
  tenant_id: string;
  phone_e164: string;
  reason: string | null;
  created_at: string;
}

/**
 * Checks whether a phone number is registered on the tenant's Do Not Call (DNC) list.
 */
export async function isNumberDnc(tenantId: string, phoneE164: string): Promise<boolean> {
  const res = await query<{ count: string }>(
    "SELECT COUNT(*) AS count FROM dnc_numbers WHERE tenant_id = $1 AND phone_e164 = $2",
    [tenantId, phoneE164]
  );
  return parseInt(res.rows[0]?.count || "0", 10) > 0;
}

/**
 * Adds a phone number to the Do Not Call (DNC) list.
 */
export async function addDncNumber(
  tenantId: string,
  rawPhone: string,
  reason?: string
): Promise<DncRecord> {
  const normalized = normalizeIndianPhone(rawPhone);
  if (!normalized) {
    throw new AppError(
      "Invalid Indian mobile number. Must be a 10-digit number starting with 6-9.",
      400,
      "INVALID_PHONE_NUMBER"
    );
  }

  const res = await query<DncRecord>(
    `
    INSERT INTO dnc_numbers (tenant_id, phone_e164, reason)
    VALUES ($1, $2, $3)
    ON CONFLICT (tenant_id, phone_e164)
    DO UPDATE SET reason = EXCLUDED.reason, created_at = NOW()
    RETURNING id, tenant_id, phone_e164, reason, created_at
    `,
    [tenantId, normalized, reason || "Requested Do Not Call"]
  );

  // R8: Cancel scheduled callbacks when the lead is added to DNC
  await query(
    `UPDATE callbacks
     SET status = 'cancelled', reason = 'lead_added_to_dnc'
     WHERE lead_id IN (SELECT id FROM leads WHERE tenant_id = $1 AND phone_e164 = $2)
       AND status = 'scheduled'`,
    [tenantId, normalized]
  );

  return res.rows[0];
}

/**
 * Removes a phone number from the Do Not Call (DNC) list.
 */
export async function removeDncNumber(tenantId: string, rawPhone: string): Promise<boolean> {
  const normalized = normalizeIndianPhone(rawPhone);
  if (!normalized) {
    throw new AppError(
      "Invalid Indian mobile number.",
      400,
      "INVALID_PHONE_NUMBER"
    );
  }

  const res = await query(
    `DELETE FROM dnc_numbers WHERE tenant_id = $1 AND phone_e164 = $2`,
    [tenantId, normalized]
  );
  return (res.rowCount ?? 0) > 0;
}

/**
 * Lists all DNC registered numbers for a tenant.
 */
export async function listDncNumbers(tenantId: string): Promise<DncRecord[]> {
  const res = await query<DncRecord>(
    `
    SELECT id, tenant_id, phone_e164, reason, created_at
    FROM dnc_numbers
    WHERE tenant_id = $1
    ORDER BY created_at DESC
    `,
    [tenantId]
  );
  return res.rows;
}
