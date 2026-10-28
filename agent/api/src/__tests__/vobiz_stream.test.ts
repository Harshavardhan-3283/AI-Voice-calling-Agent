import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import crypto from "crypto";
import request from "supertest";
import app from "../app";
import { VobizStreamProvider, missingVobizConfig, vobizUnansweredStatus } from "../telephony/vobiz_stream.provider";
import {
  NonceCache,
  checkVobizSignature,
  isValidVobizToken,
  vobizHangupXml,
  vobizStreamToken,
  vobizStreamXml,
} from "../telephony/vobizAuth";
import { ProviderConfigError, ProviderCreditError, ProviderPermanentError, ProviderTimeoutError } from "../telephony/errors";
import { config } from "../config";
import * as dncService from "../services/dncService";
import * as db from "../db/index";

/** Prompt 25: Vobiz provider, webhook authentication and XML (docs/telephony/vobiz-stream.md). */
const CALL_ID = "0b6f7a52-3c7e-4f0e-9a51-1d2a9f3c4e5d";
const TOKEN = "unit_vobiz_token";

function testEnv(overrides: Record<string, string | undefined> = {}): NodeJS.ProcessEnv {
  return {
    VOBIZ_AUTH_ID: "MA_UNIT",
    VOBIZ_AUTH_TOKEN: TOKEN,
    VOBIZ_FROM_NUMBER: "+918071387423",
    PUBLIC_STREAM_URL: "https://stream.example.com",
    PUBLIC_API_URL: "https://api.example.com",
    VOBIZ_API_BASE_URL: "http://127.0.0.1:9",
    VOBIZ_API_TIMEOUT_MS: "200",
    ...overrides,
  };
}

function sign(url: string, token = TOKEN): Record<string, string> {
  const base = url.split("?")[0];
  const nonce = String(crypto.randomInt(1e9, 9e9)) + String(crypto.randomInt(1e9, 9e9)) + "00";
  const sig = crypto.createHmac("sha256", token).update(`${base}.${nonce}`).digest("base64");
  return { "X-Vobiz-Signature-V3": sig, "X-Vobiz-Signature-V3-Nonce": nonce };
}

const lead = { id: "lead-1", name: "Lead", tenant_id: "tenant-1", phone_e164: "+919876543210" };
const agentConfig = { id: "a", name: "మాయ", voice: "roopa", systemPrompt: "x", projectName: "p", companyName: "c" };

describe("Vobiz auth helpers and XML", () => {
  it("per-call token matches the Python vectors (agent/tests/test_vobiz_stream.py)", () => {
    expect(vobizStreamToken("vector_token", "11111111-2222-3333-4444-555555555555", "outbound")).toBe(
      "1a2e4fd72356474745e031faefd4b6a3"
    );
    expect(vobizStreamToken("vector_token", "call-uuid-1", "inbound")).toBe("251bee38245114a625892724035040d2");
    expect(isValidVobizToken(TOKEN, CALL_ID, "outbound", vobizStreamToken(TOKEN, CALL_ID, "outbound"))).toBe(true);
    expect(isValidVobizToken(TOKEN, CALL_ID, "inbound", vobizStreamToken(TOKEN, CALL_ID, "outbound"))).toBe(false);
    expect(isValidVobizToken(TOKEN, CALL_ID, "outbound", "")).toBe(false);
  });

  it("checks X-Vobiz-Signature-V3/V2 over the URL without its query", () => {
    const url = "https://api.example.com/webhooks/vobiz/status?call_id=x&token=y";
    const h = Object.fromEntries(Object.entries(sign(url)).map(([k, v]) => [k.toLowerCase(), v]));
    expect(checkVobizSignature(url, h, TOKEN)).toBe(true);
    expect(checkVobizSignature("https://api.example.com/webhooks/vobiz/status", h, TOKEN)).toBe(true);
    expect(checkVobizSignature(url, h, "other")).toBe(false);
    expect(checkVobizSignature(url, {}, TOKEN)).toBeNull();
    const nonce = "12345678901234567890";
    const v2 = crypto.createHmac("sha256", TOKEN).update(`https://h/p${nonce}`).digest("base64");
    expect(checkVobizSignature("https://h/p?q=1", { "x-vobiz-signature-v2": v2, "x-vobiz-signature-v2-nonce": nonce }, TOKEN)).toBe(true);
    const n = new NonceCache();
    expect([n.seenBefore("a"), n.seenBefore("a"), n.seenBefore("")]).toEqual([false, true, false]);
  });

  it("R7.5: Stream XML has the documented attributes, an escaped URL and alphanumeric extraHeaders", () => {
    const xml = vobizStreamXml("https://stream.example.com", {
      direction: "outbound",
      callId: CALL_ID,
      token: vobizStreamToken(TOKEN, CALL_ID, "outbound"),
      from: "+919876543210",
      to: "+918071387423",
    });
    expect(xml).toContain('bidirectional="true"');
    expect(xml).toContain('keepCallAlive="true"');
    expect(xml).toContain('contentType="audio/x-mulaw;rate=8000"');
    expect(xml).toContain('statusCallbackUrl="https://stream.example.com/vobiz/stream-status?dir=outbound&amp;token=');
    expect(xml).toContain(">wss://stream.example.com/vobiz/stream?dir=outbound&amp;token=");
    expect(xml).not.toMatch(/&(?!amp;|quot;|lt;|gt;|apos;)/); // a bare & is invalid XML (Vobiz 8011)
    const extra = /extraHeaders="([^"]*)"/.exec(xml)![1];
    for (const pair of extra.split(",")) expect(pair).toMatch(/^[A-Za-z0-9]+=[A-Za-z0-9]+$/);
    expect(extra).toContain(`callid=${CALL_ID.replace(/-/g, "")}`);
    expect(vobizHangupXml("Sorry")).toBe('<?xml version="1.0" encoding="UTF-8"?><Response><Speak language="en-US">Sorry</Speak><Hangup/></Response>');
  });

  it("maps unanswered hangup cause codes", () => {
    expect([3010, 3100, 3000, 6010, 5020].map(vobizUnansweredStatus)).toEqual(["busy", "busy", "no-answer", "no-answer", "failed"]);
  });
});

describe("VobizStreamProvider (R7)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    config.isProduction = false;
    config.dialAllowlist = ["+919876543210"];
  });
  afterEach(() => vi.restoreAllMocks());

  it("9.11: refuses to start with the missing variable names (never the values)", () => {
    for (const name of ["VOBIZ_AUTH_ID", "VOBIZ_AUTH_TOKEN", "VOBIZ_FROM_NUMBER", "PUBLIC_API_URL", "PUBLIC_STREAM_URL"]) {
      expect(() => new VobizStreamProvider(testEnv({ [name]: "" }))).toThrow(ProviderConfigError);
      expect(() => new VobizStreamProvider(testEnv({ [name]: "" }))).toThrow(new RegExp(name));
    }
    expect(missingVobizConfig(testEnv())).toEqual([]);
    try {
      new VobizStreamProvider(testEnv({ VOBIZ_AUTH_ID: "" }));
    } catch (e: any) {
      expect(e.message).not.toContain(TOKEN);
    }
  });

  it("9.2 / R7.3: allowlist and DNC are checked in the provider: no API request", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const p = new VobizStreamProvider(testEnv());
    await expect(p.startOutboundCall({ callId: CALL_ID, lead: { ...lead, phone_e164: "+919000000000" }, agentConfig })).rejects.toThrow(
      /DEV_ALLOWLIST_BLOCKED/
    );
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(true);
    await expect(p.startOutboundCall({ callId: CALL_ID, lead, agentConfig })).rejects.toThrow(/DNC_BLOCKED/);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("R7.1: posts the documented Make Call fields with the per-call token and stores the request_uuid", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(false);
    const q = vi.spyOn(db, "query").mockResolvedValue({ rows: [], rowCount: 1 } as any);
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(JSON.stringify({ api_id: "a", message: "Call fired", request_uuid: "uuid-1" }), { status: 200 }));
    const p = new VobizStreamProvider(testEnv());
    expect(await p.startOutboundCall({ callId: CALL_ID, lead, agentConfig })).toEqual({ providerCallId: "uuid-1" });
    const [url, init] = fetchSpy.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:9/api/v1/Account/MA_UNIT/Call/");
    expect((init.headers as Record<string, string>)["X-Auth-ID"]).toBe("MA_UNIT");
    const body = JSON.parse(String(init.body));
    expect(Object.keys(body).sort()).toEqual(
      ["answer_method", "answer_url", "from", "hangup_method", "hangup_url", "ring_method", "ring_url", "time_limit", "to"].sort()
    );
    expect(body.from).toBe("+918071387423");
    expect(body.to).toBe("+919876543210");
    const token = vobizStreamToken(TOKEN, CALL_ID, "outbound");
    expect(body.answer_url).toBe(`https://api.example.com/webhooks/vobiz/answer?call_id=${CALL_ID}&token=${token}`);
    expect(body.hangup_url).toBe(`https://api.example.com/webhooks/vobiz/status?call_id=${CALL_ID}&token=${token}`);
    expect(q.mock.calls[0][0]).toContain("vobiz_dial_initiated");
    expect(JSON.stringify(q.mock.calls[0][1])).not.toContain("9876543210");
  });

  it("R7.6: 401 / 402 / 403 -> provider_credit; barred destination -> permanent; other -> plain error", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(false);
    const p = new VobizStreamProvider(testEnv());
    for (const status of [401, 402, 403]) {
      vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(JSON.stringify({ status: "error", error: { code: "X" } }), { status }));
      await expect(p.startOutboundCall({ callId: CALL_ID, lead, agentConfig })).rejects.toBeInstanceOf(ProviderCreditError);
    }
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ status: "error", error: { message: "Destination Country Barred" } }), { status: 400 })
    );
    await expect(p.startOutboundCall({ callId: CALL_ID, lead, agentConfig })).rejects.toBeInstanceOf(ProviderPermanentError);
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response("{}", { status: 429 }));
    const err = await p.startOutboundCall({ callId: CALL_ID, lead, agentConfig }).catch((e) => e);
    expect(err).toBeInstanceOf(Error);
    expect(err).not.toBeInstanceOf(ProviderCreditError);
  });

  it("R7.7: an aborted request is a ProviderTimeoutError", async () => {
    vi.spyOn(dncService, "isNumberDnc").mockResolvedValue(false);
    vi.spyOn(globalThis, "fetch").mockRejectedValue(Object.assign(new Error("aborted"), { name: "AbortError" }));
    const p = new VobizStreamProvider(testEnv());
    await expect(p.startOutboundCall({ callId: CALL_ID, lead, agentConfig })).rejects.toBeInstanceOf(ProviderTimeoutError);
  });
});

describe("Vobiz webhooks: authentication (9.4, 11.5)", () => {
  beforeEach(() => {
    process.env.VOBIZ_AUTH_TOKEN = TOKEN;
    process.env.PUBLIC_API_URL = "https://api.example.com";
    process.env.PUBLIC_STREAM_URL = "https://stream.example.com";
    delete process.env.VOBIZ_REQUIRE_SIGNATURE;
    delete process.env.VOBIZ_WEBHOOK_SECRET;
  });
  afterEach(() => vi.restoreAllMocks());

  it("rejects answer and status requests with a wrong token, a bad signature, or nothing: 403, no query", async () => {
    const q = vi.spyOn(db, "query");
    const good = `call_id=${CALL_ID}&token=${vobizStreamToken(TOKEN, CALL_ID, "outbound")}`;
    const cases: Array<[string, Record<string, string>]> = [
      [`/webhooks/vobiz/answer?call_id=${CALL_ID}&token=${"0".repeat(32)}`, {}],
      [`/webhooks/vobiz/status?${good}`, { ...sign("https://api.example.com/webhooks/vobiz/status", "wrong") }],
      ["/webhooks/vobiz/answer", {}], // inbound without signature or key
      ["/webhooks/vobiz/status?key=guess", {}],
    ];
    for (const [path, headers] of cases) {
      const res = await request(app).post(path).set(headers).type("form").send({ CallUUID: "u1", Event: "Hangup", CallStatus: "completed" });
      expect(res.status).toBe(403);
    }
    process.env.VOBIZ_REQUIRE_SIGNATURE = "1";
    const res = await request(app).post(`/webhooks/vobiz/status?${good}`).type("form").send({ CallUUID: "u1", CallStatus: "completed" });
    expect(res.status).toBe(403);
    expect(q).not.toHaveBeenCalled();
  });

  it("inbound answer to an unknown number: short apology and hang-up (9.13); missing stream URL: hang-up", async () => {
    process.env.VOBIZ_WEBHOOK_SECRET = "inbound-secret";
    const res = await request(app)
      .post("/webhooks/vobiz/answer?key=inbound-secret")
      .type("form")
      .send({ CallUUID: "u2", From: "+919876543210", To: "+910000000001", Direction: "inbound" });
    expect(res.status).toBe(200);
    expect(res.headers["content-type"]).toContain("application/xml");
    expect(res.text).toContain("<Speak");
    expect(res.text).toContain("<Hangup/>");
    expect(res.text).not.toContain("<Stream");
    const signed = sign("https://api.example.com/webhooks/vobiz/answer");
    delete process.env.PUBLIC_STREAM_URL;
    const res2 = await request(app).post("/webhooks/vobiz/answer").set(signed).type("form").send({ CallUUID: "u3", Direction: "inbound" });
    expect(res2.text).toContain("<Hangup/>");
  });
});
