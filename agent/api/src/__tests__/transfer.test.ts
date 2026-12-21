/**
 * P0 Human Transfer integration & provider unit tests:
 *  - vobizTransferXml XML escaping & structure
 *  - VobizStreamProvider.transferCall (200 confirmation, non-2xx rejection, AbortError timeout, invalid E.164)
 *  - MockProvider.transferCall (success and simulated failure)
 *  - POST /internal/calls/:id/transfer authorization, config validation, carrier failure & confirmed success
 */
import { describe, it, expect, beforeAll, afterAll, beforeEach, vi } from "vitest";
import request from "supertest";
import app from "../app";
import { query, pool } from "../db/index";
import { redis } from "../db/redis";
import { seed } from "../db/seed";
import { config } from "../config";
import { dialQueue } from "../dialer/queue";
import { setTelephonyProvider } from "../telephony/index";
import { MockProvider } from "../telephony/mock.provider";
import { VobizStreamProvider } from "../telephony/vobiz_stream.provider";
import { vobizTransferXml } from "../telephony/vobizAuth";
import { upsertTenantByRef } from "../services/tenantService";

const PHONE = "+919876543210";
const DEST_E164 = "+919800000099";

describe("P0 Human Transfer (Vobiz & Internal API)", () => {
  let tenantId: string;
  let mockProvider: MockProvider;
  const createdCallIds: string[] = [];

  beforeAll(async () => {
    await seed();
    config.internalApiToken = config.internalApiToken || "internal-test-token-1234";
    const t = await upsertTenantByRef(`transfer_test_${Date.now()}`, "Transfer Test Co", {
      company_name: "Transfer Homes",
      project_name: "Transfer Tower",
    });
    tenantId = t.tenant_id;
    mockProvider = new MockProvider();
    setTelephonyProvider(mockProvider);
  });

  beforeEach(() => {
    mockProvider.simulateTransferFailure = null;
    mockProvider.transfers = [];
  });

  afterAll(async () => {
    if (createdCallIds.length > 0) {
      await query(`DELETE FROM call_events WHERE call_id = ANY($1::uuid[])`, [createdCallIds]);
      await query(`DELETE FROM calls WHERE id = ANY($1::uuid[])`, [createdCallIds]);
    }
    await query(`DELETE FROM leads WHERE tenant_id = $1`, [tenantId]);
    await query(`DELETE FROM tenants WHERE id = $1`, [tenantId]);
    await dialQueue.close();
    await pool.end();
    redis.disconnect();
  });

  async function seedAnsweredCall(specJson: Record<string, any> | null, providerCallId: string | null = "vbz-call-100") {
    const leadRes = await query<{ id: string }>(
      `INSERT INTO leads (tenant_id, phone_e164, name) VALUES ($1, $2, 'Transfer Lead') RETURNING id`,
      [tenantId, PHONE]
    );
    const callRes = await query<{ id: string }>(
      `INSERT INTO calls (tenant_id, lead_id, agent_id, status, direction, provider_call_id, training_spec_json)
       VALUES ($1, $2, $3, 'answered', 'outbound', $4, $5::jsonb)
       RETURNING id`,
      [tenantId, leadRes.rows[0].id, config.defaultAgentId, providerCallId, specJson ? JSON.stringify(specJson) : null]
    );
    const callId = callRes.rows[0].id;
    createdCallIds.push(callId);
    return callId;
  }

  it("renders valid <Dial><Number> Vobiz transfer XML", () => {
    const xml = vobizTransferXml({
      targetNumber: DEST_E164,
      callerId: "+914012345678",
      speakText: "Connecting to senior specialist & advisor.",
      actionUrl: "https://example.test/webhooks/vobiz/transfer-status?call_id=c1",
    });
    expect(xml).toContain('<Speak language="en-US">Connecting to senior specialist &amp; advisor.</Speak>');
    expect(xml).toContain(
      '<Dial callerId="+914012345678" action="https://example.test/webhooks/vobiz/transfer-status?call_id=c1" method="POST"><Number>+919800000099</Number></Dial>'
    );
  });

  it("VobizStreamProvider.transferCall confirms 200 and classifies HTTP/timeout/invalid errors", async () => {
    const vp = new VobizStreamProvider({
      VOBIZ_AUTH_ID: "auth_1",
      VOBIZ_AUTH_TOKEN: "tok_1",
      VOBIZ_FROM_NUMBER: "+914000000000",
      PUBLIC_API_URL: "https://example.test",
      PUBLIC_STREAM_URL: "wss://example.test",
      VOBIZ_WEBHOOK_SECRET: "sec_1",
      VOBIZ_TRANSFER_TIMEOUT_MS: "5000",
    });

    const bad = await vp.transferCall({
      callId: "c1",
      providerCallId: "vbz-1",
      targetNumber: "9800000099",
    });
    expect(bad).toEqual({ ok: false, reason: "invalid_destination" });

    const origFetch = globalThis.fetch;
    try {
      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: true,
        status: 202,
        text: async () => "accepted",
      }) as any;
      const okRes = await vp.transferCall({
        callId: "c1",
        providerCallId: "vbz-1",
        targetNumber: DEST_E164,
      });
      expect(okRes.ok).toBe(true);

      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: false,
        status: 503,
        text: async () => "carrier busy",
      }) as any;
      const failRes = await vp.transferCall({
        callId: "c1",
        providerCallId: "vbz-1",
        targetNumber: DEST_E164,
      });
      expect(failRes.ok).toBe(false);
      expect(failRes.reason).toBe("http_503");

      const abortErr = new Error("Aborted");
      abortErr.name = "AbortError";
      globalThis.fetch = vi.fn().mockRejectedValue(abortErr) as any;
      const timeoutRes = await vp.transferCall({
        callId: "c1",
        providerCallId: "vbz-1",
        targetNumber: DEST_E164,
      });
      expect(timeoutRes.ok).toBe(false);
      expect(timeoutRes.reason).toBe("carrier_timeout");
    } finally {
      globalThis.fetch = origFetch;
    }
  });

  it("rejects unauthorized, disabled, or invalid E.164 transfer requests without recording success", async () => {
    const callDisabled = await seedAnsweredCall({
      human_transfer_enabled: false,
      human_transfer_number: DEST_E164,
    });
    const noAuth = await request(app).post(`/internal/calls/${callDisabled}/transfer`).send({});
    expect(noAuth.status).toBe(401);

    const disabledRes = await request(app)
      .post(`/internal/calls/${callDisabled}/transfer`)
      .set("x-internal-token", config.internalApiToken)
      .send({});
    expect(disabledRes.status).toBe(422);
    expect(disabledRes.body).toEqual({ ok: false, reason: "human_transfer_not_enabled" });

    const callBadNum = await seedAnsweredCall({
      human_transfer_enabled: true,
      human_transfer_number: "invalid-phone",
    });
    const badNumRes = await request(app)
      .post(`/internal/calls/${callBadNum}/transfer`)
      .set("x-internal-token", config.internalApiToken)
      .send({});
    expect(badNumRes.status).toBe(422);
    expect(badNumRes.body).toEqual({ ok: false, reason: "invalid_transfer_destination" });
  });

  it("tracks all 6 transfer states: transfer_requested -> accepted -> ringing -> connected/completed vs failed", async () => {
    const callId = await seedAnsweredCall({
      human_transfer_enabled: true,
      human_transfer_number: DEST_E164,
    });
    process.env.VOBIZ_AUTH_TOKEN = process.env.VOBIZ_AUTH_TOKEN || "vobiz-test-auth-token";
    process.env.PUBLIC_API_URL = "https://example.test";
    const { vobizStreamToken } = await import("../telephony/vobizAuth");
    const token = vobizStreamToken(process.env.VOBIZ_AUTH_TOKEN, callId, "outbound");

    mockProvider.simulateTransferFailure = "carrier_rejected_486";
    const failRes = await request(app)
      .post(`/internal/calls/${callId}/transfer`)
      .set("x-internal-token", config.internalApiToken)
      .send({ department: "sales", urgency: "high", whisper_summary: "Needs senior advisor" });
    expect(failRes.status).toBe(502);
    expect(failRes.body.ok).toBe(false);
    expect(failRes.body.state).toBe("transfer_failed");
    expect(failRes.body.reason).toBe("carrier_rejected_486");

    mockProvider.simulateTransferFailure = null;
    const okRes = await request(app)
      .post(`/internal/calls/${callId}/transfer`)
      .set("x-internal-token", config.internalApiToken)
      .send({ department: "sales", urgency: "high", whisper_summary: "Needs senior advisor" });
    expect(okRes.status).toBe(200);
    expect(okRes.body).toEqual({ ok: true, state: "transfer_accepted", transferred_to_last4: "***0099" });

    // Carrier redirect accepted must NOT prematurely mark call outcome='transferred'
    const midCall = await query<{ outcome: string | null }>(`SELECT outcome FROM calls WHERE id = $1`, [callId]);
    expect(midCall.rows[0].outcome).not.toBe("transferred");

    // Vobiz fetches /webhooks/vobiz/transfer -> logs transfer_ringing and returns <Dial action=...transfer-status>
    const xmlRes = await request(app)
      .post(`/webhooks/vobiz/transfer?call_id=${callId}&token=${token}&to=${encodeURIComponent(DEST_E164)}`)
      .send({});
    expect(xmlRes.status).toBe(200);
    expect(xmlRes.text).toContain("transfer-status");
    expect(xmlRes.text).toContain("<Dial");

    // Carrier Dial action reports no-answer -> transfer_failed
    const unansweredRes = await request(app)
      .post(`/webhooks/vobiz/transfer-status?call_id=${callId}&token=${token}`)
      .send({ DialStatus: "no-answer", DialHangupCause: "NO_ANSWER", DialDuration: "0" });
    expect(unansweredRes.status).toBe(200);
    const failedOutcome = await query<{ outcome: string }>(`SELECT outcome FROM calls WHERE id = $1`, [callId]);
    expect(failedOutcome.rows[0].outcome).toBe("transfer_failed");

    // Carrier Dial action reports answered/completed -> transfer_connected + transfer_completed + outcome='transferred'
    const completedRes = await request(app)
      .post(`/webhooks/vobiz/transfer-status?call_id=${callId}&token=${token}`)
      .send({ DialStatus: "completed", DialDuration: "42" });
    expect(completedRes.status).toBe(200);
    const finalOutcome = await query<{ outcome: string }>(`SELECT outcome FROM calls WHERE id = $1`, [callId]);
    expect(finalOutcome.rows[0].outcome).toBe("transferred");

    const events = await query<{ type: string }>(
      `SELECT type FROM call_events WHERE call_id = $1 ORDER BY created_at ASC`,
      [callId]
    );
    const types = events.rows.map((r) => r.type);
    expect(types).toContain("transfer_requested");
    expect(types).toContain("transfer_accepted");
    expect(types).toContain("transfer_ringing");
    expect(types).toContain("transfer_connected");
    expect(types).toContain("transfer_completed");
    expect(types).toContain("transfer_failed");
  });
});
