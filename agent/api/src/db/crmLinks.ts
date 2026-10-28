import { pool, query } from "./index";
import { config } from "../config";

/**
 * Links a CRM organization id to a tenant for the CRM service API (/service, header X-Crm-Org-Id).
 *   npm run crm-link -- set <crm-org-id> [tenant-uuid]   (default tenant: DEFAULT_TENANT_ID)
 *   npm run crm-link -- list
 *   npm run crm-link -- remove <crm-org-id>
 */
export async function linkCrmOrganization(crmOrgId: string, tenantId: string): Promise<void> {
  await query(
    `INSERT INTO crm_links (crm_org_id, tenant_id) VALUES ($1, $2)
     ON CONFLICT (crm_org_id) DO UPDATE SET tenant_id = EXCLUDED.tenant_id`,
    [crmOrgId, tenantId]
  );
}

async function main(): Promise<number> {
  const [cmd, orgId, tenantArg] = process.argv.slice(2);
  if (cmd === "set" && orgId) {
    const tenantId = tenantArg || config.defaultTenantId;
    const exists = await query("SELECT 1 FROM tenants WHERE id = $1", [tenantId]);
    if (exists.rows.length === 0) {
      console.error("Tenant not found");
      return 1;
    }
    await linkCrmOrganization(orgId.trim(), tenantId);
    console.log(`Linked CRM organization ${orgId.trim()} to tenant ${tenantId}.`);
    return 0;
  }
  if (cmd === "list") {
    const res = await query<{ crm_org_id: string; tenant_id: string }>(
      "SELECT crm_org_id, tenant_id FROM crm_links ORDER BY created_at"
    );
    for (const r of res.rows) console.log(`${r.crm_org_id} -> ${r.tenant_id}`);
    if (res.rows.length === 0) console.log("No CRM organizations linked.");
    return 0;
  }
  if (cmd === "remove" && orgId) {
    const res = await query("DELETE FROM crm_links WHERE crm_org_id = $1", [orgId.trim()]);
    console.log(res.rowCount ? `Removed ${orgId.trim()}` : `No link for ${orgId.trim()}`);
    return res.rowCount ? 0 : 1;
  }
  console.error("Usage: npm run crm-link -- set <crm-org-id> [tenant-uuid] | list | remove <crm-org-id>");
  return 2;
}

if (process.argv[1]?.endsWith("crmLinks.ts")) {
  main()
    .then(async (code) => {
      await pool.end();
      process.exit(code);
    })
    .catch(async (err) => {
      console.error("[crm-link]", err.message);
      await pool.end();
      process.exit(1);
    });
}
