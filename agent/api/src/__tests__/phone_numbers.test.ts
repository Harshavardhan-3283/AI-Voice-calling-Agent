import { describe, it, expect, beforeAll, afterAll, vi } from "vitest";
import { query, pool } from "../db/index";
import { seed } from "../db/seed";
import { config } from "../config";
import { DEMO_AGENT } from "../prompts/real_estate_prompt";
import { normalizeE164, last4 } from "../utils/phone";
import { findInboundNumber, upsertPhoneNumber } from "../services/phoneNumberService";
import { seedPhoneNumbers } from "../db/seedPhoneNumbers";

const SEED_VOBIZ = "08047491811";

describe("phone_numbers mapping (R4)", () => {
  beforeAll(async () => {
    await seed();
    await query("DELETE FROM phone_numbers WHERE e164 IN ($1, $2)", ["+918047491811", "+918047491833"]);
  });

  afterAll(async () => {
    await query("DELETE FROM phone_numbers WHERE e164 IN ($1, $2)", ["+918047491811", "+918047491833"]);
    await pool.end();
  });

  it("normalizes Indian number formats to E.164 and masks to last 4", () => {
    expect(normalizeE164("08047491899")).toBe("+918047491899");
    expect(normalizeE164("8047491899")).toBe("+918047491899");
    expect(normalizeE164("918047491899")).toBe("+918047491899");
    expect(normalizeE164("+91 80474 91899")).toBe("+918047491899");
    expect(normalizeE164("12345")).toBeNull();
    expect(normalizeE164("")).toBeNull();
    expect(last4("+918047491899")).toBe("***1899");
  });

  it("seed script upserts VOBIZ_FROM_NUMBER and prints the name and last 4 digits only", async () => {
    const logSpy = vi.spyOn(console, "log");
    const n = await seedPhoneNumbers({ VOBIZ_FROM_NUMBER: SEED_VOBIZ });
    expect(n).toBe(1);
    const printed = logSpy.mock.calls.map((c) => String(c[0])).join("\n");
    expect(printed).toContain("VOBIZ_FROM_NUMBER");
    expect(printed).not.toContain("8047491811");
    logSpy.mockRestore();

    const row = await findInboundNumber("+918047491811");
    expect(row?.tenant_id).toBe(config.defaultTenantId);
    expect(row?.agent_id).toBe(DEMO_AGENT.id);
    expect(row?.outbound_enabled).toBe(true);

    // idempotent
    expect(await seedPhoneNumbers({ VOBIZ_FROM_NUMBER: SEED_VOBIZ })).toBe(1);
    const count = await query("SELECT COUNT(*)::int AS n FROM phone_numbers WHERE e164 = '+918047491811'");
    expect(count.rows[0].n).toBe(1);
  });

  it("an inbound-disabled number does not map an inbound call", async () => {
    await upsertPhoneNumber({
      e164: "+918047491833",
      tenantId: config.defaultTenantId,
      inboundEnabled: false,
      outboundEnabled: true,
    });
    expect(await findInboundNumber("+918047491833")).toBeNull();
  });
});
