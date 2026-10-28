import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { ExotelStreamProvider, parseCallSid, missingExotelStreamConfig } from "../telephony/exotel_stream.provider";
import { ProviderConfigError, ProviderCreditError, ProviderTimeoutError } from "../telephony/errors";
import { config } from "../config";
import * as dncService from "../services/dncService";
import * as db from "../db/index";

const BASE = "http://localhost:9999/v1/Accounts/test_account_sid";
const FLOW_URL = "http://my.exotel.com/test_account_sid/exoml/start_voice/12345";
const CALL_ID = "0b6f7a52-3c7e-4f0e-9a51-1d2a9f3c4e5d";

function testEnv(overrides: Record<string, string | undefined> = {}): NodeJS.ProcessEnv {
  return {
    EXOTEL_CALLER_ID: "+918047491899",
    EXOTEL_FLOW_URL: FLOW_URL,
    EXOTEL_API_KEY: "test_api_key",
    EXOTEL_API_TOKEN: "test_api_token",
    EXOTEL_ACCOUNT_SID: "test_account_sid",
    PUBLIC_API_URL: "https://api.example.test",
    TELEPHONY_WEBHOOK_SECRET: "hook_secret",
    EXOTEL_API_TIMEOUT_MS: "200",
    ...overrides,
  };
}

/** db.query mock: phone_numbers lookup returns the tenant caller ID; consent lookup returns a row. */
function mockDb(callerId: string | null = "+918047491899") {
  return vi.spyOn(db, "query").mockImplementation(async (text: string) => {
    if (text.includes("FROM phone_numbers")) {
      return { rows: callerId ? [{ e164: callerId }] : [] } as any;
    }
    if (text.includes("FROM consent_logs")) {
      return { rows: [{ id: "consent-1" }] } as any;
    }
    return { rows: [] } as any;
  });
}

describe("ExotelStreamProvider (documented connect-to-flow request)", () => {
  const mockLead = {
    id: "lead-123",
    name: "Lead",
    tenant_id: "tenant-456",
    phone_e164: "+919876543210",
  };
  const agentConfig = {
    id: "agent-1",
    name: "మాయ",
    voice: "roopa",
    systemPrompt: "x",
    projectName: "p",
    companyName: "c",
  };

  beforeEach(() => {
    vi.clearAllMocks();
    config.isProduction = false;
    config.dialAllowlist = ["+919876543210"];
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("9.9: refuses to start with a clear message when EXOTEL_CALLER_ID or EXOTEL_FLOW_URL is missing", () => {
    expect(() => new ExotelStreamProvider(BASE, testEnv({ EXOTEL_CALLER_ID: "" }))).toThrow(ProviderConfigError);
    expect(() => new ExotelStreamProvider(BASE, testEnv({ EXOTEL_FLOW_URL: "" }))).toThrow(
      /EXOTEL_FLOW_URL not set.*Inbound calls are not affected/
    );
    expect(missingExotelStreamConfig(testEnv({ EXOTEL_CALLER_ID: "", EXOTEL_FLOW_URL: "" }))).toEqual([
      "EXOTEL_CALLER_ID",
      "EXOTEL_FLOW_URL",
    ]);
  });

  it("blocks dialing if phone is not on DIAL_ALLOWLIST in dev", async () => {
    config.dialAllowlist = ["+919999999999"];
    const provider = new ExotelStreamProvider(BASE, testEnv());
    await expect(provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig })).rejects.toThrow(
      "DEV_ALLOWLIST_BLOCKED"
    );
  });

  it("blocks dialing if phone is on DNC list", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(true);
    const provider = new ExotelStreamProvider(BASE, testEnv());
    await expect(provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig })).rejects.toThrow(
      "DNC_BLOCKED"
    );
  });

  it("R4.3: refuses when the tenant has no outbound_enabled number in phone_numbers", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(false);
    mockDb(null);
    const provider = new ExotelStreamProvider(BASE, testEnv());
    await expect(provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig })).rejects.toThrow(
      "CALLER_ID_NOT_CONFIGURED"
    );
  });

  it("R6.1: POSTs From=lead, CallerId=phone_numbers number, Url=EXOTEL_FLOW_URL, CustomField=call id, StatusCallback", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(false);
    mockDb("+918047491899");

    let capturedUrl = "";
    let capturedHeaders: any = {};
    let capturedBody = "";
    global.fetch = vi.fn().mockImplementation(async (url: string, opts: any) => {
      capturedUrl = url;
      capturedHeaders = opts.headers;
      capturedBody = opts.body.toString();
      // Response example from the outgoing-call-to-flow page
      return {
        status: 200,
        text: async () =>
          JSON.stringify({
            Call: { Sid: "80bfbec2d78bbbf10fb851f4fa165211", Status: "in-progress", Direction: "outbound-api" },
          }),
      } as any;
    });

    const provider = new ExotelStreamProvider(BASE, testEnv());
    const res = await provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig });

    expect(res.providerCallId).toBe("80bfbec2d78bbbf10fb851f4fa165211");
    expect(capturedUrl).toBe(`${BASE}/Calls/connect.json`);
    expect(capturedHeaders["Authorization"]).toBe(
      `Basic ${Buffer.from("test_api_key:test_api_token").toString("base64")}`
    );

    const p = new URLSearchParams(capturedBody);
    expect(p.get("From")).toBe("+919876543210");
    expect(p.get("CallerId")).toBe("+918047491899");
    expect(p.get("Url")).toBe(FLOW_URL);
    expect(p.get("To")).toBeNull();
    expect(p.get("CustomField")).toBe(CALL_ID);
    expect((p.get("CustomField") || "").length).toBeLessThanOrEqual(128);
    expect(p.get("StatusCallback")).toBe("https://api.example.test/webhooks/telephony/status?secret=hook_secret");
    expect(p.get("StatusCallbackContentType")).toBe("application/json");
    expect(p.getAll("StatusCallbackEvents[]")).toEqual(["terminal", "answered"]);
  });

  it("parses the Call Sid from an XML (default) response", () => {
    const xml = "<TwilioResponse><Call><Sid>abc123def</Sid><Status>in-progress</Status></Call></TwilioResponse>";
    expect(parseCallSid(xml)).toBe("abc123def");
    expect(parseCallSid('{"Call":{"Sid":"j1"}}')).toBe("j1");
    expect(parseCallSid("<RestException><Message>x</Message></RestException>")).toBeNull();
  });

  it("R6.7: HTTP 402 is a ProviderCreditError", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(false);
    mockDb();
    global.fetch = vi.fn().mockResolvedValue({ status: 402, text: async () => "Payment Required" } as any);
    const provider = new ExotelStreamProvider(BASE, testEnv());
    await expect(provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig })).rejects.toBeInstanceOf(
      ProviderCreditError
    );
  });

  it("R6.7: HTTP 403 with a balance message is a ProviderCreditError; other 403 is a plain error", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(false);
    mockDb();
    global.fetch = vi
      .fn()
      .mockResolvedValueOnce({ status: 403, text: async () => "<Message>Insufficient balance</Message>" } as any)
      .mockResolvedValueOnce({ status: 403, text: async () => "<Message>Account suspended</Message>" } as any);
    const provider = new ExotelStreamProvider(BASE, testEnv());
    await expect(provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig })).rejects.toBeInstanceOf(
      ProviderCreditError
    );
    const second = provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig });
    await expect(second).rejects.toThrow("HTTP 403");
    await expect(second).rejects.not.toBeInstanceOf(ProviderCreditError);
  });

  it("R6.8: a request that exceeds EXOTEL_API_TIMEOUT_MS is a ProviderTimeoutError", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(false);
    mockDb();
    global.fetch = vi.fn().mockImplementation(
      (_url: string, opts: any) =>
        new Promise((_resolve, reject) => {
          opts.signal.addEventListener("abort", () => {
            const e = new Error("aborted");
            e.name = "AbortError";
            reject(e);
          });
        })
    );
    const provider = new ExotelStreamProvider(BASE, testEnv({ EXOTEL_API_TIMEOUT_MS: "50" }));
    await expect(provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig })).rejects.toBeInstanceOf(
      ProviderTimeoutError
    );
  });

  it("getCallDetails reads Status and ConversationDuration (read-only GET)", async () => {
    let method = "";
    let url = "";
    global.fetch = vi.fn().mockImplementation(async (u: string, opts: any) => {
      method = opts.method;
      url = u;
      return {
        ok: true,
        json: async () => ({ Call: { Sid: "s1", Status: "completed", Duration: "17", Details: { ConversationDuration: 8 } } }),
      } as any;
    });
    const provider = new ExotelStreamProvider(BASE, testEnv());
    const d = await provider.getCallDetails("s1");
    expect(method).toBe("GET");
    expect(url).toBe(`${BASE}/Calls/s1.json?details=true`);
    expect(d).toEqual({ status: "completed", durationSeconds: 8 });
  });
});
