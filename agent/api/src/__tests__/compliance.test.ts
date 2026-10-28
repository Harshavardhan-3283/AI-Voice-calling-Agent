import { describe, it, expect, beforeAll, afterAll } from "vitest";
import { query, pool } from "../db/index";
import { addDncNumber, isNumberDnc } from "../services/dncService";
import { createLeadAndEnqueueDial, isDuplicateLead } from "../services/leadService";
import { seed } from "../db/seed";
import { config } from "../config";

describe("Compliance & Deduplication Service Rules", () => {
  const testTenantId = config.defaultTenantId;
  const dncTestNumber = "9988776655";
  const duplicateTestNumber = "9123456780";

  beforeAll(async () => {
    await seed();
    // Clean test data
    await query("DELETE FROM dnc_numbers WHERE phone_e164 IN ($1, $2)", [
      "+919988776655",
      "+919123456780",
    ]);
    await query("DELETE FROM leads WHERE phone_e164 IN ($1, $2)", [
      "+919988776655",
      "+919123456780",
    ]);
  });

  afterAll(async () => {
    await pool.end();
  });

  it("adds a number to DNC and recognizes it as registered", async () => {
    const dnc = await addDncNumber(testTenantId, dncTestNumber, "Customer requested opt-out");
    expect(dnc.phone_e164).toBe("+919988776655");
    expect(dnc.reason).toBe("Customer requested opt-out");

    const isDnc = await isNumberDnc(testTenantId, "+919988776655");
    expect(isDnc).toBe(true);
  });

  it("rejects lead intake if phone number is on DNC list", async () => {
    await expect(
      createLeadAndEnqueueDial({
        tenantId: testTenantId,
        name: "DNC Customer",
        phone: dncTestNumber,
        source: "website_form",
      })
    ).rejects.toThrow(/Do Not Call/);
  });

  it("successfully creates a new compliant lead with consent log and enqueues dial job", async () => {
    const result = await createLeadAndEnqueueDial({
      tenantId: testTenantId,
      name: "Ramesh Kumar",
      phone: duplicateTestNumber,
      project: "Aparna Cyber Heights",
      source: "facebook_ad",
      consentText: "User clicked submit on Facebook Lead Ad form",
    });

    expect(result.lead).toBeDefined();
    expect(result.lead.phone_e164).toBe("+919123456780");
    expect(result.lead.status).toBe("pending");
    expect(result.jobId).toBeDefined();
    expect(result.consentLogged).toBe(true);

    // Verify consent log in DB
    const consentRes = await query(
      "SELECT * FROM consent_logs WHERE lead_id = $1",
      [result.lead.id]
    );
    expect(consentRes.rows.length).toBe(1);
    expect(consentRes.rows[0].source).toBe("facebook_ad");
  });

  it("rejects duplicate lead creation for the same phone within 24 hours", async () => {
    const dupCheck = await isDuplicateLead(testTenantId, "+919123456780");
    expect(dupCheck.isDuplicate).toBe(true);

    await expect(
      createLeadAndEnqueueDial({
        tenantId: testTenantId,
        name: "Ramesh Kumar Duplicate",
        phone: duplicateTestNumber,
        source: "google_ad",
      })
    ).rejects.toThrow(/Duplicate lead/);
  });
});
