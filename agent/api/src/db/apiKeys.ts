import { pool, query } from "./index";
import { createApiKey, revokeApiKey } from "../services/apiKeyService";
import { getTenantIdByRef } from "../services/tenantService";

/**
 * Per-client API keys for lead intake.
 *   npm run api-key -- create <tenant-uuid | CRM organization ref> "<label>"
 *   npm run api-key -- revoke <key_prefix>
 * The key is printed once at creation (only its hash is stored). Give it to the client's developer
 * over a private channel; it must stay on their server, never in browser JavaScript.
 */
async function main(): Promise<number> {
  const [cmd, arg, label] = process.argv.slice(2);
  if (cmd === "create" && arg) {
    const isUuid = /^[0-9a-f-]{36}$/i.test(arg);
    const tenantId = isUuid ? arg : await getTenantIdByRef(arg);
    const exists = tenantId ? await query("SELECT 1 FROM tenants WHERE id = $1", [tenantId]) : null;
    if (!tenantId || !exists || exists.rows.length === 0) {
      console.error("Tenant not found");
      return 1;
    }
    const created = await createApiKey(tenantId, label || "default");
    console.log(`Created API key ${created.key_prefix} for tenant ${tenantId} (label: ${created.label}).`);
    console.log("Copy it now; it cannot be shown again:");
    console.log(created.key);
    return 0;
  }
  if (cmd === "revoke" && arg) {
    const ok = await revokeApiKey(arg);
    console.log(ok ? `Revoked ${arg}` : `No active key with prefix ${arg}`);
    return ok ? 0 : 1;
  }
  console.error('Usage: npm run api-key -- create <tenant-uuid|crm-org-ref> "<label>" | revoke <key_prefix>');
  return 2;
}

if (process.argv[1]?.endsWith("apiKeys.ts")) {
  main()
    .then(async (code) => {
      await pool.end();
      process.exit(code);
    })
    .catch(async (err) => {
      console.error("[api-key]", err.message);
      await pool.end();
      process.exit(1);
    });
}
