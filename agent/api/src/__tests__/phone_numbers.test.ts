import { describe, it, expect, beforeAll, afterAll, vi } from "vitest";
import { query, pool } from "../db/index";
import { seed } from "../db/seed";
import { config } from "../config";
import { DEMO_AGENT } from "../prompts/real_estate_prompt";
import { normalizeE164, last4 } from "../utils/phone";
import { findInboundNumber, getOutboundCallerId, upsertPhoneNumber } from "../services/phoneNumberService";
import { seedPhoneNumbers } from "../db/seedPhoneNumbers";

const SEED_CALLER = "08047491811";
const SEED_INBOUND = "+918047491822";

describe("phone_numbers mapping (R4)", () => {
  beforeAll(async () => {
    await seed();
    await query("DELETE FROM phone_numbers WHERE e164 IN ($1, $2, $3)", ["+918047491811", SEED_INBOUND, "+918047491833"]);
  });

  afterAll(async () => {
    await query("DELETE FROM phone_numbers WHERE e164 IN ($1, $2, $3)", ["+918047491811", SEED_INBOUND, "+918047491833"]);
    await pool.end();
  });

  it("normalizes ExoPhone formats to E.164 and masks to last 4", () => {
    expect(normalizeE164("08047491899")).toBe("+918047491899");
    expect(normalizeE164("8047491899")).toBe("+918047491899");
    expect(normalizeE164("918047491899")).toBe("+918047491899");
    expect(normalizeE164("+91 80474 91899")).toBe("+918047491899");
    expect(normalizeE164("12345")).toBeNull();
    expect(normalizeE164("")).toBeNull();
    expect(last4("+918047491899")).toBe("***1899");
  });

  it("seed script upserts EXOTEL_CALLER_ID and EXOTEL_INBOUND_NUMBERS and prints names only", async () => {
    const logSpy = vi.spyOn(console, "log");
    const n = await seedPhoneNumbers({ EXOTEL_CALLER_ID: SEED_CALLER, EXOTEL_INBOUND_NUMBERS: SEED_INBOUND });
    expect(n).toBe(2);
    const printed = logSpy.mock.calls.map((c) => String(c[0])).join("\n");
    expect(printed).toContain("EXOTEL_CALLER_ID");
    expect(printed).toContain("EXOTEL_INBOUND_NUMBERS");
    expect(printed).not.toContain("8047491811");
    expect(printed).not.toContain("8047491822");
    logSpy.mockRestore();

    const caller = await findInboundNumber("+918047491811");
    expect(caller?.tenant_id).toBe(config.defaultTenantId);
    expect(caller?.agent_id).toBe(DEMO_AGENT.id);
    expect(caller?.outbound_enabled).toBe(true);
    const inboundOnly = await findInboundNumber(SEED_INBOUND);
    expect(inboundOnly?.outbound_enabled).toBe(false);

    // idempotent
    expect(await seedPhoneNumbers({ EXOTEL_CALLER_ID: SEED_CALLER })).toBe(1);
    const count = await query("SELECT COUNT(*)::int AS n FROM phone_numbers WHERE e164 = '+918047491811'");
    expect(count.rows[0].n).toBe(1);
  });

  it("outbound caller ID is an outbound_enabled number of the lead's tenant; inbound disabled numbers do not map", async () => {
    await upsertPhoneNumber({
      e164: "+918047491833",
      tenantId: config.defaultTenantId,
      inboundEnabled: false,
      outboundEnabled: true,
    });
    const callerId = await getOutboundCallerId(config.defaultTenantId);
    expect(callerId).not.toBeNull();
    const row = await query("SELECT outbound_enabled FROM phone_numbers WHERE e164 = $1", [callerId]);
    expect(row.rows[0].outbound_enabled).toBe(true);
    expect(await findInboundNumber("+918047491833")).toBeNull();
    expect(await getOutboundCallerId("00000000-0000-0000-0000-00000000dead")).toBeNull();
  });
});
