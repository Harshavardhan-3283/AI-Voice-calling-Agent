import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { VobizStreamProvider } from "../telephony/vobiz_stream.provider";
import { config } from "../config";
import {
  VobizApiError,
  assignVobizNumberToSubaccount,
  assignVobizNumberToTrunk,
  listVobizInventory,
  listVobizOwnedNumbers,
  purchaseVobizNumber,
  releaseVobizNumber,
} from "../services/vobizNumberService";
import * as db from "../db/index";
import * as dncService from "../services/dncService";
import * as phoneNumberService from "../services/phoneNumberService";

function vobizEnv(overrides: Record<string, string | undefined> = {}): NodeJS.ProcessEnv {
  return {
    VOBIZ_AUTH_ID: "MA_TEST",
    VOBIZ_AUTH_TOKEN: "tok_test_123456",
    VOBIZ_FROM_NUMBER: "+918071387423",
    PUBLIC_STREAM_URL: "https://stream.example.com",
    PUBLIC_API_URL: "https://api.example.com",
    VOBIZ_API_BASE_URL: "https://vobiz.mock.local",
    VOBIZ_API_TIMEOUT_MS: "2000",
    ...overrides,
  };
}

describe("Vobiz per-call Caller ID & Number Purchasing", () => {
  const originalFetch = globalThis.fetch;
  const originalAllowlist = [...config.dialAllowlist];

  beforeEach(() => {
    vi.restoreAllMocks();
    if (!config.dialAllowlist.includes("+919876543210")) {
      config.dialAllowlist.push("+919876543210");
    }
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    config.dialAllowlist.splice(0, config.dialAllowlist.length, ...originalAllowlist);
  });

  it("VobizStreamProvider uses per-call fromNumber when supplied and falls back to VOBIZ_FROM_NUMBER", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(false);
    const querySpy = vi.spyOn(db, "query").mockResolvedValue({ rows: [], rowCount: 0 } as any);

    const fetchCalls: any[] = [];
    globalThis.fetch = vi.fn(async (_url: any, init: any) => {
      fetchCalls.push(JSON.parse(String(init?.body || "{}")));
      return new Response(JSON.stringify({ request_uuid: "req-123" }), { status: 201 });
    }) as any;

    const provider = new VobizStreamProvider(vobizEnv());
    await provider.startOutboundCall({
      callId: "call-1",
      lead: { id: "lead-1", name: "Ravi", phone_e164: "+919876543210", tenant_id: "t-1" },
      agentConfig: { id: "a", name: "Maya", voice: "roopa", systemPrompt: "x", projectName: "Skyline", companyName: "Co" },
      fromNumber: "+918064273375",
    });

    await provider.startOutboundCall({
      callId: "call-2",
      lead: { id: "lead-1", name: "Ravi", phone_e164: "+919876543210", tenant_id: "t-1" },
      agentConfig: { id: "a", name: "Maya", voice: "roopa", systemPrompt: "x", projectName: "Skyline", companyName: "Co" },
    });

    expect(fetchCalls[0].from).toBe("+918064273375");
    expect(fetchCalls[1].from).toBe("+918071387423");
    const events = querySpy.mock.calls.filter(([sql]) => String(sql).includes("vobiz_dial_initiated"));
    expect(JSON.parse(String(events[0][1]![1])).from_last4).toBe("***3375");
    expect(JSON.parse(String(events[1][1]![1])).from_last4).toBe("***7423");
  });

  it("listVobizInventory normalizes items, filters locally by search, and returns balance", async () => {
    globalThis.fetch = vi.fn(async (url: any) => {
      const s = String(url);
      if (s.includes("/inventory/numbers")) {
        return new Response(
          JSON.stringify({
            items: [
              { id: "1", e164: "+918064273375", country: "IN", region: "Karnataka", status: "available", setup_fee: 100, monthly_fee: 500, currency: "INR" },
              { id: "2", e164: "+917965862766", country: "IN", region: "Gujarat", status: "available", setup_fee: 100, monthly_fee: 600, currency: "INR" },
            ],
            page: 1,
            per_page: 25,
            total: 2,
          }),
          { status: 200 }
        );
      }
      if (s.includes("/balance/INR")) {
        return new Response(JSON.stringify({ balance: 1250, currency: "INR" }), { status: 200 });
      }
      return new Response("{}", { status: 404 });
    }) as any;

    const result = await listVobizInventory({ country: "IN", search: "8064" }, vobizEnv());
    expect(result.items).toHaveLength(1);
    expect(result.items[0].e164).toBe("+918064273375");
    expect(result.items[0].monthly_fee).toBe(500);
    expect(result.balance).toEqual({ balance: 1250, currency: "INR" });
  });

  it("listVobizOwnedNumbers lists owned DIDs", async () => {
    globalThis.fetch = vi.fn(async () =>
      new Response(
        JSON.stringify({
          items: [{ id: "o1", e164: "+918064273375", country: "IN", region: "Karnataka", status: "active", voice_enabled: true }],
          page: 1,
          per_page: 50,
          total: 1,
        }),
        { status: 200 }
      )
    ) as any;

    const result = await listVobizOwnedNumbers({}, vobizEnv());
    expect(result.items).toHaveLength(1);
    expect(result.items[0].e164).toBe("+918064273375");
  });

  it("purchaseVobizNumber buys from inventory, attaches application if set, and upserts phone_numbers", async () => {
    const upsertSpy = vi.spyOn(phoneNumberService, "upsertPhoneNumber").mockResolvedValue({
      id: "pn-1",
      e164: "+918064273375",
      tenant_id: "tenant-1",
      agent_id: null,
      label: "Skyline Villa",
      inbound_enabled: true,
      outbound_enabled: true,
    });

    const calls: Array<{ url: string; method: string; body: any }> = [];
    globalThis.fetch = vi.fn(async (url: any, init: any) => {
      calls.push({ url: String(url), method: init?.method || "GET", body: init?.body ? JSON.parse(String(init.body)) : null });
      return new Response(JSON.stringify({ status: "active" }), { status: 200 });
    }) as any;

    const res = await purchaseVobizNumber(
      { e164: "+918064273375", currency: "INR", tenantId: "tenant-1", label: "Skyline Villa" },
      vobizEnv({ VOBIZ_APPLICATION_ID: "app_xyz" })
    );

    expect(calls).toHaveLength(2);
    expect(calls[0].url).toContain("/numbers/purchase-from-inventory");
    expect(calls[0].body).toEqual({ e164: "+918064273375", currency: "INR" });
    expect(calls[1].url).toContain("/numbers/%2B918064273375/application");
    expect(calls[1].body).toEqual({ application_id: "app_xyz" });
    expect(upsertSpy).toHaveBeenCalledWith({
      e164: "+918064273375",
      tenantId: "tenant-1",
      label: "Skyline Villa",
      inboundEnabled: true,
      outboundEnabled: true,
    });
    expect(res.application_attached).toBe(true);
    expect(res.e164).toBe("+918064273375");
  });

  it("purchaseVobizNumber maps HTTP 402 insufficient balance cleanly", async () => {
    globalThis.fetch = vi.fn(async () =>
      new Response(JSON.stringify({ error: { message: "Wallet balance too low" } }), { status: 402 })
    ) as any;

    await expect(
      purchaseVobizNumber({ e164: "+918064273375", tenantId: "tenant-1" }, vobizEnv())
    ).rejects.toMatchObject<Partial<VobizApiError>>({
      httpStatus: 402,
      code: "VOBIZ_INSUFFICIENT_BALANCE",
    });

    globalThis.fetch = vi.fn(async () =>
      new Response(JSON.stringify({ error: { code: "paid_balance_required", message: "paid_balance_required" } }), { status: 403 })
    ) as any;

    await expect(
      purchaseVobizNumber({ e164: "+918064273375", tenantId: "tenant-1" }, vobizEnv())
    ).rejects.toMatchObject<Partial<VobizApiError>>({
      httpStatus: 402,
      code: "VOBIZ_PAID_BALANCE_REQUIRED",
    });
  });

  it("throws 503 VOBIZ_NOT_CONFIGURED when Vobiz credentials are missing", async () => {
    await expect(
      listVobizInventory({}, vobizEnv({ VOBIZ_AUTH_ID: "", VOBIZ_AUTH_TOKEN: "" }))
    ).rejects.toMatchObject<Partial<VobizApiError>>({
      httpStatus: 503,
      code: "VOBIZ_NOT_CONFIGURED",
    });
  });

  it("assigns number to SIP trunk and customer subaccount using exact Vobiz endpoints", async () => {
    const calls: Array<{ url: string; method: string; body: any }> = [];
    globalThis.fetch = vi.fn(async (url: any, init: any) => {
      calls.push({ url: String(url), method: init?.method || "GET", body: init?.body ? JSON.parse(String(init.body)) : null });
      return new Response(JSON.stringify({ status: "assigned" }), { status: 200 });
    }) as any;

    await assignVobizNumberToTrunk({ e164: "+918064273375", trunkGroupId: "trunk-abc" }, vobizEnv());
    await assignVobizNumberToSubaccount({ e164: "+918064273375", subAccountId: "SA_123" }, vobizEnv());

    expect(calls[0].url).toBe("https://vobiz.mock.local/api/v1/Account/MA_TEST/numbers/%2B918064273375/assign");
    expect(calls[0].body).toEqual({ trunk_group_id: "trunk-abc" });
    expect(calls[1].url).toBe("https://vobiz.mock.local/api/v1/account/MA_TEST/numbers/%2B918064273375/assign-subaccount");
    expect(calls[1].body).toEqual({ sub_account_id: "SA_123" });
  });

  it("releaseVobizNumber calls DELETE /Account/{auth_id}/numbers/{number} and cleans phone_numbers", async () => {
    const querySpy = vi.spyOn(db, "query").mockResolvedValue({ rows: [], rowCount: 1 } as any);
    const calls: Array<{ url: string; method: string }> = [];
    globalThis.fetch = vi.fn(async (url: any, init: any) => {
      calls.push({ url: String(url), method: init?.method || "GET" });
      return new Response(JSON.stringify({ status: "released" }), { status: 200 });
    }) as any;

    const res = await releaseVobizNumber({ e164: "+918064273375", tenantId: "tenant-1" }, vobizEnv());
    expect(res.released).toBe(true);
    expect(calls[0].method).toBe("DELETE");
    expect(calls[0].url).toBe("https://vobiz.mock.local/api/v1/Account/MA_TEST/numbers/%2B918064273375");
    expect(querySpy).toHaveBeenCalledWith(
      expect.stringContaining("DELETE FROM phone_numbers"),
      ["tenant-1", "+918064273375"]
    );
  });
});
