import { describe, it, expect, beforeAll, afterAll } from "vitest";
import request from "supertest";
import app from "../app";
import { config } from "../config";
import { pool, query } from "../db/index";
import { deliverPendingCrmEvents, enqueueCrmEvent } from "../services/crmOutboxService";

describe("Phase 1 C-01: Hardcoded fallback secrets removed & fail-closed runtime", () => {
  const prevInternal = config.internalApiToken;
  const prevTelephony = config.telephonyWebhookSecret;
  const prevWebhookKey = config.webhookApiKey;
  const prevVoiceWebhookSecret = process.env.VOICE_WEBHOOK_SECRET;
  const prevVoiceServiceKey = process.env.VOICE_SERVICE_KEY;

  beforeAll(() => {
    config.internalApiToken = "";
    config.telephonyWebhookSecret = "";
    config.webhookApiKey = "";
  });

  afterAll(async () => {
    config.internalApiToken = prevInternal;
    config.telephonyWebhookSecret = prevTelephony;
    config.webhookApiKey = prevWebhookKey;
    if (prevVoiceWebhookSecret === undefined) delete process.env.VOICE_WEBHOOK_SECRET;
    else process.env.VOICE_WEBHOOK_SECRET = prevVoiceWebhookSecret;
    if (prevVoiceServiceKey === undefined) delete process.env.VOICE_SERVICE_KEY;
    else process.env.VOICE_SERVICE_KEY = prevVoiceServiceKey;
    await pool.end();
  });

  it("returns 503 for /internal/* when INTERNAL_API_TOKEN is empty (even with legacy fallback header)", async () => {
    config.internalApiToken = "";
    const res = await request(app)
      .get("/callbacks")
      .set("x-internal-token", "your_internal_worker_secret_token");
    expect(res.status).toBe(503);
    expect(res.body.error).toBe("SERVICE_UNAVAILABLE");
  });

  it("rejects legacy fallback INTERNAL_API_TOKEN with 401 when a strong token is configured", async () => {
    config.internalApiToken = "test-strong-internal-token-min-32-chars-ok";
    const bad = await request(app)
      .get("/callbacks")
      .set("x-internal-token", "your_internal_worker_secret_token");
    expect(bad.status).toBe(401);

    const good = await request(app)
      .get("/callbacks")
      .set("x-internal-token", config.internalApiToken);
    expect(good.status).toBe(200);
  });

  it("returns 503 for /webhooks/telephony/status when TELEPHONY_WEBHOOK_SECRET is empty", async () => {
    config.telephonyWebhookSecret = "";
    const res = await request(app)
      .post("/webhooks/telephony/status")
      .set("x-telephony-secret", "your_telephony_webhook_secret")
      .send({ CallSid: "none", Status: "completed" });
    expect(res.status).toBe(503);
    expect(res.body.error).toBe("SERVICE_UNAVAILABLE");
  });

  it("rejects legacy fallback TELEPHONY_WEBHOOK_SECRET with 401 when configured", async () => {
    config.telephonyWebhookSecret = "test-strong-telephony-secret-min-32-chars";
    const bad = await request(app)
      .post("/webhooks/telephony/status")
      .set("x-telephony-secret", "your_telephony_webhook_secret")
      .send({ CallSid: "none", Status: "completed" });
    expect(bad.status).toBe(401);

    const validHeaderPassedAuth = await request(app)
      .post("/webhooks/telephony/status")
      .set("x-telephony-secret", config.telephonyWebhookSecret)
      .send({ CallSid: "non_existent_call_c01", Status: "completed" });
    expect(validHeaderPassedAuth.status).toBe(404);
  });

  it("rejects legacy fallback API_KEY_FOR_WEBHOOKS on /webhooks/leads", async () => {
    config.webhookApiKey = "";
    const res1 = await request(app)
      .post("/webhooks/leads")
      .set("x-api-key", "your_webhook_api_key_secret")
      .send({ name: "Test Lead", phone: "+919876543210" });
    expect(res1.status).toBe(401);

    config.webhookApiKey = "test-strong-webhook-api-key-32-chars-min";
    const res2 = await request(app)
      .post("/webhooks/leads")
      .set("x-api-key", "your_webhook_api_key_secret")
      .send({ name: "Test Lead", phone: "+919876543210" });
    expect(res2.status).toBe(401);
  });

  it("refuses CRM outbox delivery instead of using hardcoded fallback-voice-webhook-secret", async () => {
    delete process.env.VOICE_WEBHOOK_SECRET;
    delete process.env.VOICE_SERVICE_KEY;
    const outboxId = await enqueueCrmEvent(
      config.defaultTenantId,
      "org_c01_test",
      "call.completed",
      { event: "call.completed" }
    );
    try {
      await query(
        `UPDATE crm_events_outbox SET next_attempt_at = NOW() - interval '1 second' WHERE id = $1`,
        [outboxId]
      );
      const summary = await deliverPendingCrmEvents(20);
      expect(summary.failed).toBeGreaterThanOrEqual(1);
      const after = await query<{ last_error: string | null; attempts: number }>(
        `SELECT last_error, attempts FROM crm_events_outbox WHERE id = $1`,
        [outboxId]
      );
      expect(after.rows[0].attempts).toBeGreaterThanOrEqual(1);
      expect(after.rows[0].last_error || "").toContain("VOICE_WEBHOOK_SECRET");
    } finally {
      await query(`DELETE FROM crm_events_outbox WHERE id = $1`, [outboxId]);
    }
  });
});
