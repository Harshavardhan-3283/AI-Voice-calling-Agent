import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import request from "supertest";
import app from "../app";
import {
  TwilioStreamProvider,
  missingTwilioConfig,
} from "../telephony/twilio_stream.provider";
import {
  computeTwilioSignature,
  isValidTwilioSignature,
  twilioStreamSecret,
  connectStreamTwiml,
} from "../telephony/twilioAuth";
import {
  ProviderConfigError,
  ProviderCreditError,
  ProviderPermanentError,
  ProviderTimeoutError,
} from "../telephony/errors";
import { config } from "../config";
import * as dncService from "../services/dncService";
import * as db from "../db/index";

const CALL_ID = "0b6f7a52-3c7e-4f0e-9a51-1d2a9f3c4e5d";
const AUTH_TOKEN = "test_auth_token_secret";

function testEnv(overrides: Record<string, string | undefined> = {}): NodeJS.ProcessEnv {
  return {
    TWILIO_ACCOUNT_SID: "AC1234567890abcdef",
    TWILIO_AUTH_TOKEN: AUTH_TOKEN,
    TWILIO_FROM_NUMBER: "+12055550100",
    TWILIO_TEST_TO_NUMBER: "+919876543210",
    PUBLIC_STREAM_URL: "https://stream.example.com",
    PUBLIC_API_URL: "https://api.example.com",
    TWILIO_API_BASE_URL: "http://localhost:9099",
    TWILIO_API_TIMEOUT_MS: "200",
    ...overrides,
  };
}

describe("TwilioStreamProvider & twilioAuth (Prompt 24 R5, R6)", () => {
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

  // --- R5.8 / 9.13 Missing Config ---
  it("9.13: refuses to start when required environment variables are missing", () => {
    expect(() => new TwilioStreamProvider(testEnv({ TWILIO_ACCOUNT_SID: "" }))).toThrow(ProviderConfigError);
    expect(() => new TwilioStreamProvider(testEnv({ TWILIO_AUTH_TOKEN: "" }))).toThrow(ProviderConfigError);
    expect(() => new TwilioStreamProvider(testEnv({ TWILIO_FROM_NUMBER: "" }))).toThrow(ProviderConfigError);
    expect(() => new TwilioStreamProvider(testEnv({ PUBLIC_STREAM_URL: "" }))).toThrow(ProviderConfigError);

    expect(
      missingTwilioConfig(
        testEnv({
          TWILIO_ACCOUNT_SID: "",
          TWILIO_AUTH_TOKEN: "",
          TWILIO_FROM_NUMBER: "",
          PUBLIC_STREAM_URL: "",
        })
      )
    ).toEqual(["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER", "PUBLIC_STREAM_URL"]);
  });

  // --- 9.1 Allowlist blocked ---
  it("9.1: blocks dialing if destination phone is not on DIAL_ALLOWLIST in dev", async () => {
    config.dialAllowlist = ["+919999999999"];
    const provider = new TwilioStreamProvider(testEnv());
    await expect(provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig })).rejects.toThrow(
      "DEV_ALLOWLIST_BLOCKED"
    );
  });

  // --- 9.3 DNC blocked ---
  it("9.3: blocks dialing if phone is on Do Not Call (DNC) list", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(true);
    const provider = new TwilioStreamProvider(testEnv());
    await expect(provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig })).rejects.toThrow(
      "DNC_BLOCKED"
    );
  });

  // --- Outbound TwiML ---
  it("generates bidirectional Connect Stream TwiML with call_id, direction, secret parameters", () => {
    const provider = new TwilioStreamProvider(testEnv());
    const twiml = provider.outboundTwiml(CALL_ID, "+919876543210");
    expect(twiml).toContain('<Response><Connect><Stream url="wss://stream.example.com/twilio/stream">');
    expect(twiml).toContain('<Parameter name="call_id" value="0b6f7a52-3c7e-4f0e-9a51-1d2a9f3c4e5d"/>');
    expect(twiml).toContain('<Parameter name="direction" value="outbound"/>');
    expect(twiml).toContain('<Parameter name="secret"');
  });

  // --- Secret calculation ---
  it("computes 32-character urlsafe base64 stream secret", () => {
    const s1 = twilioStreamSecret("token1", "call1", "outbound");
    const s2 = twilioStreamSecret("token1", "call1", "outbound");
    expect(s1).toBe(s2);
    expect(s1.length).toBe(32);
    expect(twilioStreamSecret("token1", "call1", "inbound")).not.toBe(s1);
  });

  it("connectStreamTwiml formats valid TwiML and isValidTwilioSignature validates signatures", () => {
    const twiml = connectStreamTwiml("wss://example.com/twilio/stream", { call_id: "c1", direction: "inbound" });
    expect(twiml).toContain('<Response><Connect><Stream url="wss://example.com/twilio/stream">');
    expect(twiml).toContain('<Parameter name="call_id" value="c1"/>');

    const url = "https://example.com/webhook";
    const params = { foo: "bar" };
    const sig = computeTwilioSignature(AUTH_TOKEN, url, params);
    expect(isValidTwilioSignature(AUTH_TOKEN, sig, url, params)).toBe(true);
    expect(isValidTwilioSignature(AUTH_TOKEN, "bad_sig", url, params)).toBe(false);
  });

  // --- 9.10 Error mapping: 21219 (trial unverified number) & 21215 (geo block) ---
  it("9.10: Twilio error 21219 throws ProviderPermanentError with reason twilio_to_not_verified", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(false);
    const mockFetch = vi.fn().mockResolvedValue({
      status: 400,
      text: async () => JSON.stringify({ code: 21219, message: "The number is unverified" }),
    });
    vi.stubGlobal("fetch", mockFetch);

    const provider = new TwilioStreamProvider(testEnv());
    await expect(provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig })).rejects.toThrow(
      ProviderPermanentError
    );
    try {
      await provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig });
    } catch (err: any) {
      expect(err.reason).toBe("twilio_to_not_verified");
    }
  });

  it("Twilio error 21215 throws ProviderPermanentError with reason twilio_geo_permission", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(false);
    const mockFetch = vi.fn().mockResolvedValue({
      status: 400,
      text: async () => JSON.stringify({ code: 21215, message: "Geo permission blocked" }),
    });
    vi.stubGlobal("fetch", mockFetch);

    const provider = new TwilioStreamProvider(testEnv());
    try {
      await provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig });
    } catch (err: any) {
      expect(err).toBeInstanceOf(ProviderPermanentError);
      expect(err.reason).toBe("twilio_geo_permission");
    }
  });

  // --- Credit error ---
  it("Twilio error 20003 or 20005 or HTTP 401 throws ProviderCreditError", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(false);
    const mockFetch = vi.fn().mockResolvedValue({
      status: 401,
      text: async () => JSON.stringify({ code: 20003, message: "Permission Denied" }),
    });
    vi.stubGlobal("fetch", mockFetch);

    const provider = new TwilioStreamProvider(testEnv());
    await expect(provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig })).rejects.toThrow(
      ProviderCreditError
    );
  });

  // --- API Timeout ---
  it("times out and throws ProviderTimeoutError when request aborts", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(false);
    const mockFetch = vi.fn().mockImplementation(() => {
      const err = new Error("aborted");
      err.name = "AbortError";
      throw err;
    });
    vi.stubGlobal("fetch", mockFetch);

    const provider = new TwilioStreamProvider(testEnv());
    await expect(provider.startOutboundCall({ callId: CALL_ID, lead: mockLead, agentConfig })).rejects.toThrow(
      ProviderTimeoutError
    );
  });
});

describe("Twilio Webhooks (Prompt 24 9.5, 9.6)", () => {
  const OLD_ENV = process.env;

  beforeEach(() => {
    process.env = {
      ...OLD_ENV,
      TWILIO_AUTH_TOKEN: AUTH_TOKEN,
      PUBLIC_API_URL: "https://api.example.com",
      PUBLIC_STREAM_URL: "https://stream.example.com",
    };
  });

  afterEach(() => {
    process.env = OLD_ENV;
    vi.restoreAllMocks();
  });

  // --- 9.5 Signature check ---
  it("9.5: rejects POST /webhooks/twilio/status with 403 when signature is missing or invalid", async () => {
    const resNoSig = await request(app).post("/webhooks/twilio/status").send({ CallSid: "CA123" });
    expect(resNoSig.status).toBe(403);

    const resBadSig = await request(app)
      .post("/webhooks/twilio/status")
      .set("x-twilio-signature", "invalid_signature")
      .send({ CallSid: "CA123" });
    expect(resBadSig.status).toBe(403);
  });

  it("9.5: rejects POST /webhooks/twilio/voice with 403 when signature is missing or invalid", async () => {
    const res = await request(app).post("/webhooks/twilio/voice").send({ CallSid: "CA123" });
    expect(res.status).toBe(403);
  });

  // --- Valid voice webhook ---
  it("R6.1: accepts valid voice webhook and returns TwiML <Connect><Stream>", async () => {
    const url = "https://api.example.com/webhooks/twilio/voice";
    const body = { CallSid: "CA999", From: "+919876543210", To: "+12055550100" };
    const sig = computeTwilioSignature(AUTH_TOKEN, url, body);

    const res = await request(app)
      .post("/webhooks/twilio/voice")
      .set("x-twilio-signature", sig)
      .type("form")
      .send(body);

    expect(res.status).toBe(200);
    expect(res.header["content-type"]).toContain("xml");
    expect(res.text).toContain('<Stream url="wss://stream.example.com/twilio/stream">');
    expect(res.text).toContain('<Parameter name="direction" value="inbound"/>');
    expect(res.text).toContain('<Parameter name="from" value="+919876543210"/>');
  });

  // --- 9.6 Status callback handling and out-of-order protection ---
  it("9.6: handles status callback with valid signature and ignores out-of-order events", async () => {
    vi.spyOn(db, "query").mockResolvedValue({ rows: [{ status: "answered" }] } as any);

    const url = "https://api.example.com/webhooks/twilio/status?call_id=" + CALL_ID;
    const body = { CallSid: "CA123", CallStatus: "ringing" }; // ringing is lower rank than answered
    const sig = computeTwilioSignature(AUTH_TOKEN, url, body);

    const res = await request(app)
      .post("/webhooks/twilio/status?call_id=" + CALL_ID)
      .set("x-twilio-signature", sig)
      .type("form")
      .send(body);

    expect(res.status).toBe(200);
    expect(res.body.ignored).toBe(true);
    expect(res.body.reason).toBe("out_of_order");
  });
});
