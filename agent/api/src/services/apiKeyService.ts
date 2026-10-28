import crypto from "crypto";
import { query } from "../db/index";

/**
 * Per-client API keys for lead intake (website forms, portals). Only a sha256 hash is stored;
 * the plaintext key is returned once at creation. Format: vak_<prefix>_<secret>.
 */
export interface CreatedApiKey {
  id: string;
  tenant_id: string;
  label: string;
  key_prefix: string;
  key: string; // shown once
}

export function hashApiKey(raw: string): string {
  return crypto.createHash("sha256").update(raw, "utf8").digest("hex");
}

export async function createApiKey(tenantId: string, label: string): Promise<CreatedApiKey> {
  const prefix = crypto.randomBytes(4).toString("hex");
  const secret = crypto.randomBytes(24).toString("base64url");
  const key = `vak_${prefix}_${secret}`;
  const res = await query<{ id: string }>(
    `INSERT INTO api_keys (tenant_id, label, key_prefix, key_hash) VALUES ($1, $2, $3, $4) RETURNING id`,
    [tenantId, label.trim().slice(0, 255) || "default", `vak_${prefix}`, hashApiKey(key)]
  );
  return { id: res.rows[0].id, tenant_id: tenantId, label, key_prefix: `vak_${prefix}`, key };
}

/** Returns the tenant of an active key, or null. Updates last_used_at. */
export async function resolveApiKeyTenant(raw: string): Promise<string | null> {
  if (!raw || !raw.startsWith("vak_")) return null;
  const res = await query<{ id: string; tenant_id: string }>(
    `UPDATE api_keys SET last_used_at = NOW()
     WHERE key_hash = $1 AND revoked_at IS NULL
     RETURNING id, tenant_id`,
    [hashApiKey(raw)]
  );
  return res.rows[0]?.tenant_id || null;
}

export async function revokeApiKey(keyPrefix: string): Promise<boolean> {
  const res = await query("UPDATE api_keys SET revoked_at = NOW() WHERE key_prefix = $1 AND revoked_at IS NULL", [
    keyPrefix,
  ]);
  return (res.rowCount || 0) > 0;
}
