import { describe, it, expect, beforeAll, afterAll, vi } from "vitest";
import request from "supertest";
import app from "../app";
import { query, pool } from "../db/index";
import { seed } from "../db/seed";
import { config, maskPhoneNumber, logAllowlistWarnings } from "../config";
import { getTelephonyProvider } from "../telephony";
import { MockProvider } from "../telephony/mock.provider";
import { ExotelProvider } from "../telephony/exotel.provider";

describe("Telephony Provider, Webhooks & Safety Rules", () => {
  const testSecret = config.telephonyWebhookSecret || "test_telephony_secret_key_12345";
  const tenantId = config.defaultTenantId;
  const allowlistedPhone = "+919999999999";
  const nonAllowlistedPhone = "+910000000000"; // Strictly not on DIAL_ALLOWLIST

  beforeAll(async () => {
    config.telephonyWebhookSecret = testSecret;
    await seed();
    // Ensure allowlist contains test phone
    if (!config.dialAllowlist.includes(allowlistedPhone)) {
      config.dialAllowlist.push(allowlistedPhone);
    }
  });

  afterAll(async () => {
    await pool.end();
  });

  describe("1. Provider Selection & Trunk ID Gating", () => {
    it("returns MockProvider when TELEPHONY_PROVIDER=mock", () => {
      const provider = getTelephonyProvider("mock");
      expect(provider).toBeInstanceOf(MockProvider);
      expect(provider.name).toBe("mock");
    });

    it("returns ExotelProvider when TELEPHONY_PROVIDER=exotel", () => {
      const provider = getTelephonyProvider("exotel");
      expect(provider).toBeInstanceOf(ExotelProvider);
      expect(provider.name).toBe("exotel");
    });

    it("fails with 'LIVEKIT_SIP_TRUNK_ID is not set' when trunk ID is missing", async () => {
      const provider = new ExotelProvider();
      const originalTrunkId = config.livekitSipTrunkId;
      try {
        config.livekitSipTrunkId = "";
        await expect(
          provider.startOutboundCall({
            callId: "test_call_missing_trunk",
            lead: {
              id: "00000000-0000-0000-0000-000000000001",
              tenant_id: tenantId,
              name: "Trunk Test Lead",
              phone_e164: allowlistedPhone,
              attempts: 0,
              status: "pending",
            },
          })
        ).rejects.toThrow("LIVEKIT_SIP_TRUNK_ID is not set");
      } finally {
        config.livekitSipTrunkId = originalTrunkId;
      }
    });
  });

  describe("2. Webhook Authentication & Security", () => {
    it("rejects webhook requests without secret with 401", async () => {
      const res = await request(app)
        .post("/webhooks/telephony/status")
        .send({ CallSid: "dummy_sid", Status: "in-progress" });

      expect(res.status).toBe(401);
      expect(res.body.error).toBe("UNAUTHORIZED");
    });

    it("rejects webhook requests with invalid secret with 401", async () => {
      const res = await request(app)
        .post("/webhooks/telephony/status")
        .set("x-telephony-secret", "invalid_secret_key")
        .send({ CallSid: "dummy_sid", Status: "in-progress" });

      expect(res.status).toBe(401);
      expect(res.body.error).toBe("UNAUTHORIZED");
    });

    it("accepts valid secret passed in x-telephony-secret header", async () => {
      const res = await request(app)
        .post("/webhooks/telephony/status")
        .set("x-telephony-secret", testSecret)
        .send({ CallSid: "non_existent_call", Status: "in-progress" });

      expect(res.status).toBe(404); // Secret passed authentication, failed on call not found
    });

    it("accepts valid secret passed as ?secret= query parameter", async () => {
      const res = await request(app)
        .post(`/webhooks/telephony/status?secret=${encodeURIComponent(testSecret)}`)
        .send({ CallSid: "non_existent_call", Status: "in-progress" });

      expect(res.status).toBe(404); // Secret passed authentication
    });

    it("accepts valid secret passed as ?token= query parameter", async () => {
      const res = await request(app)
        .post(`/webhooks/telephony/status?token=${encodeURIComponent(testSecret)}`)
        .send({ CallSid: "non_existent_call", Status: "in-progress" });

      expect(res.status).toBe(404); // Secret passed authentication
    });
  });

  describe("3. Status Mapping, Idempotency & Cost Measurements", () => {
    let testLeadId: string;
    let testCallId: string;
    const providerCallSid = `exotel_test_${Date.now()}`;

    beforeAll(async () => {
      // Create lead
      const leadRes = await query<{ id: string }>(
        `INSERT INTO leads (tenant_id, name, phone_e164, status)
         VALUES ($1, 'Suresh Reddy', $2, 'pending')
         RETURNING id`,
        [tenantId, allowlistedPhone]
      );
      testLeadId = leadRes.rows[0].id;

      // Create call with started_at
      const callRes = await query<{ id: string }>(
        `INSERT INTO calls (tenant_id, lead_id, status, provider_call_id, created_at, started_at)
         VALUES ($1, $2, 'queued', $3, NOW() - INTERVAL '5 seconds', NOW() - INTERVAL '3 seconds')
         RETURNING id`,
        [tenantId, testLeadId, providerCallSid]
      );
      testCallId = callRes.rows[0].id;
    });

    it("maps 'ringing' to 'ringing' and logs dial_to_ringing timing", async () => {
      const res = await request(app)
        .post(`/webhooks/telephony/status?secret=${testSecret}`)
        .send({
          CallSid: providerCallSid,
          Status: "ringing",
        });

      expect(res.status).toBe(200);
      expect(res.body.status).toBe("ringing");
      expect(res.body.internalStatus).toBe("ringing");

      const call = await query<{ status: string }>(
        `SELECT status FROM calls WHERE id = $1`,
        [testCallId]
      );
      expect(call.rows[0].status).toBe("ringing");

      const events = await query<{ type: string; payload_json: any }>(
        `SELECT type, payload_json FROM call_events WHERE call_id = $1 AND type = 'call_ringing'`,
        [testCallId]
      );
      expect(events.rows.length).toBe(1);
      expect(events.rows[0].payload_json.dial_to_ringing_ms).toBeGreaterThanOrEqual(0);
    });

    it("maps 'in-progress' to 'answered' per Exotel documentation", async () => {
      const inProgressSid = `exotel_inprogress_${Date.now()}`;
      await query(
        `INSERT INTO calls (tenant_id, lead_id, status, provider_call_id, created_at, started_at)
         VALUES ($1, $2, 'ringing', $3, NOW() - INTERVAL '4 seconds', NOW() - INTERVAL '2 seconds')`,
        [tenantId, testLeadId, inProgressSid]
      );

      const res = await request(app)
        .post(`/webhooks/telephony/status?secret=${testSecret}`)
        .send({
          CallSid: inProgressSid,
          Status: "in-progress",
        });

      expect(res.status).toBe(200);
      expect(res.body.status).toBe("answered");
      expect(res.body.internalStatus).toBe("answered");

      const call = await query<{ status: string; answered_at: Date }>(
        `SELECT status, answered_at FROM calls WHERE provider_call_id = $1`,
        [inProgressSid]
      );
      expect(call.rows[0].status).toBe("answered");
      expect(call.rows[0].answered_at).toBeDefined();
    });

    it("maps 'answered' to 'answered' and logs ringing_duration & time_to_answer", async () => {
      const res = await request(app)
        .post(`/webhooks/telephony/status?secret=${testSecret}`)
        .send({
          CallSid: providerCallSid,
          Status: "answered",
        });

      expect(res.status).toBe(200);
      expect(res.body.status).toBe("answered");
      expect(res.body.internalStatus).toBe("answered");

      const call = await query<{ status: string; answered_at: Date }>(
        `SELECT status, answered_at FROM calls WHERE id = $1`,
        [testCallId]
      );
      expect(call.rows[0].status).toBe("answered");
      expect(call.rows[0].answered_at).toBeDefined();

      const events = await query<{ type: string; payload_json: any }>(
        `SELECT type, payload_json FROM call_events WHERE call_id = $1 AND type = 'call_answered'`,
        [testCallId]
      );
      expect(events.rows.length).toBe(1);
      expect(events.rows[0].payload_json.time_to_answer_ms).toBeGreaterThanOrEqual(0);
    });

    it("is idempotent: duplicate 'answered' webhook returns ignored=true without state change", async () => {
      const res = await request(app)
        .post(`/webhooks/telephony/status?secret=${testSecret}`)
        .send({
          CallSid: providerCallSid,
          Status: "answered",
        });

      expect(res.status).toBe(200);
      expect(res.body.ignored).toBe(true);
      expect(res.body.reason).toBe("idempotent");
    });

    it("maps 'completed' with unset TELEPHONY_RATE_PER_MINUTE setting cost_telephony to null", async () => {
      const originalRate = config.telephonyRatePerMinute;
      try {
        config.telephonyRatePerMinute = null;
        const durationSeconds = 75;
        const res = await request(app)
          .post(`/webhooks/telephony/status?secret=${testSecret}`)
          .send({
            CallSid: providerCallSid,
            Status: "completed",
            ConversationDuration: `${durationSeconds}`,
            RecordingUrl: "https://exotel.test/recordings/call_123.mp3",
          });

        expect(res.status).toBe(200);
        expect(res.body.status).toBe("completed");
        expect(res.body.internalStatus).toBe("completed");
        expect(res.body.telephonyCostINR).toBeNull();

        const call = await query<{ status: string; cost_telephony: number | null }>(
          `SELECT status, cost_telephony FROM calls WHERE id = $1`,
          [testCallId]
        );
        expect(call.rows[0].status).toBe("completed");
        expect(call.rows[0].cost_telephony).toBeNull();

        const summaryEvents = await query<{ payload_json: any }>(
          `SELECT payload_json FROM call_events WHERE call_id = $1 AND type = 'call_telephony_summary'`,
          [testCallId]
        );
        expect(summaryEvents.rows.length).toBe(1);
        expect(summaryEvents.rows[0].payload_json.cost_telephony).toBeNull();
      } finally {
        config.telephonyRatePerMinute = originalRate;
      }
    });

    it("calculates cost with pulse 60 and configured rate", async () => {
      const pulse60Sid = `pulse60_test_${Date.now()}`;
      await query(
        `INSERT INTO calls (tenant_id, lead_id, status, provider_call_id, started_at)
         VALUES ($1, $2, 'answered', $3, NOW() - INTERVAL '100 seconds')`,
        [tenantId, testLeadId, pulse60Sid]
      );

      const originalRate = config.telephonyRatePerMinute;
      const originalPulse = config.telephonyBillingPulseSeconds;
      try {
        config.telephonyRatePerMinute = 0.60;
        config.telephonyBillingPulseSeconds = 60;

        const durationSeconds = 75; // 75 seconds -> billed as 2 pulses (120s) -> 2 * 0.60 = 1.20 INR
        const res = await request(app)
          .post(`/webhooks/telephony/status?secret=${testSecret}`)
          .send({
            CallSid: pulse60Sid,
            Status: "completed",
            ConversationDuration: `${durationSeconds}`,
          });

        expect(res.status).toBe(200);
        expect(res.body.telephonyCostINR).toBe(1.20);

        const call = await query<{ cost_telephony: number }>(
          `SELECT cost_telephony FROM calls WHERE provider_call_id = $1`,
          [pulse60Sid]
        );
        expect(Number(call.rows[0].cost_telephony)).toBe(1.20);

        const summaryEvents = await query<{ payload_json: any }>(
          `SELECT payload_json FROM call_events WHERE call_id = (SELECT id FROM calls WHERE provider_call_id = $1) AND type = 'call_telephony_summary'`,
          [pulse60Sid]
        );
        expect(summaryEvents.rows[0].payload_json.cost_telephony).toBe(1.20);
        expect(summaryEvents.rows[0].payload_json.billed_minutes).toBe(2);
      } finally {
        config.telephonyRatePerMinute = originalRate;
        config.telephonyBillingPulseSeconds = originalPulse;
      }
    });

    it("calculates cost with pulse 1 and configured rate", async () => {
      const pulse1Sid = `pulse1_test_${Date.now()}`;
      await query(
        `INSERT INTO calls (tenant_id, lead_id, status, provider_call_id, started_at)
         VALUES ($1, $2, 'answered', $3, NOW() - INTERVAL '100 seconds')`,
        [tenantId, testLeadId, pulse1Sid]
      );

      const originalRate = config.telephonyRatePerMinute;
      const originalPulse = config.telephonyBillingPulseSeconds;
      try {
        config.telephonyRatePerMinute = 0.60;
        config.telephonyBillingPulseSeconds = 1;

        const durationSeconds = 75; // 75 seconds with pulse 1 -> ceil(75/1)*1/60 * 0.60 = 0.75 INR
        const res = await request(app)
          .post(`/webhooks/telephony/status?secret=${testSecret}`)
          .send({
            CallSid: pulse1Sid,
            Status: "completed",
            ConversationDuration: `${durationSeconds}`,
          });

        expect(res.status).toBe(200);
        expect(res.body.telephonyCostINR).toBe(0.75);

        const call = await query<{ cost_telephony: number }>(
          `SELECT cost_telephony FROM calls WHERE provider_call_id = $1`,
          [pulse1Sid]
        );
        expect(Number(call.rows[0].cost_telephony)).toBe(0.75);

        const summaryEvents = await query<{ payload_json: any }>(
          `SELECT payload_json FROM call_events WHERE call_id = (SELECT id FROM calls WHERE provider_call_id = $1) AND type = 'call_telephony_summary'`,
          [pulse1Sid]
        );
        expect(summaryEvents.rows[0].payload_json.cost_telephony).toBe(0.75);
        expect(summaryEvents.rows[0].payload_json.billed_seconds).toBe(75);
      } finally {
        config.telephonyRatePerMinute = originalRate;
        config.telephonyBillingPulseSeconds = originalPulse;
      }
    });

    it("handles unknown status value: logs WARN, saves raw payload to call_events, leaves call status unchanged", async () => {
      const unknownSid = `unknown_status_test_${Date.now()}`;
      const callRes = await query<{ id: string }>(
        `INSERT INTO calls (tenant_id, lead_id, status, provider_call_id)
         VALUES ($1, $2, 'ringing', $3)
         RETURNING id`,
        [tenantId, testLeadId, unknownSid]
      );
      const unknownCallId = callRes.rows[0].id;

      const res = await request(app)
        .post(`/webhooks/telephony/status?secret=${testSecret}`)
        .send({
          CallSid: unknownSid,
          Status: "some_unrecognized_exotel_code",
          CustomField: "extra_telephony_meta",
        });

      expect(res.status).toBe(200);
      expect(res.body.ignored).toBe(true);
      expect(res.body.reason).toBe("unknown_status");

      // Verify status in DB remains unchanged
      const call = await query<{ status: string }>(
        `SELECT status FROM calls WHERE id = $1`,
        [unknownCallId]
      );
      expect(call.rows[0].status).toBe("ringing");

      // Verify event was saved to call_events
      const events = await query<{ type: string; payload_json: any }>(
        `SELECT type, payload_json FROM call_events WHERE call_id = $1 AND type = 'telephony_unknown_status'`,
        [unknownCallId]
      );
      expect(events.rows.length).toBe(1);
      expect(events.rows[0].payload_json.raw_status).toBe("some_unrecognized_exotel_code");
      expect(events.rows[0].payload_json.payload.CustomField).toBe("extra_telephony_meta");
    });

    it("ignores out-of-order 'ringing' status arriving after call was already completed", async () => {
      const res = await request(app)
        .post(`/webhooks/telephony/status?secret=${testSecret}`)
        .send({
          CallSid: providerCallSid,
          Status: "ringing",
        });

      expect(res.status).toBe(200);
      expect(res.body.ignored).toBe(true);

      const call = await query<{ status: string }>(
        `SELECT status FROM calls WHERE id = $1`,
        [testCallId]
      );
      expect(call.rows[0].status).toBe("completed"); // Remained completed!
    });
  });

  describe("4. Non-Answered Status Mappings", () => {
    it("maps 'busy' to 'busy'", async () => {
      const sid = `busy_test_${Date.now()}`;
      await query(
        `INSERT INTO calls (tenant_id, lead_id, status, provider_call_id)
         VALUES ($1, (SELECT id FROM leads LIMIT 1), 'queued', $2)`,
        [tenantId, sid]
      );

      const res = await request(app)
        .post(`/webhooks/telephony/status?secret=${testSecret}`)
        .send({ CallSid: sid, Status: "busy" });

      expect(res.status).toBe(200);
      expect(res.body.internalStatus).toBe("busy");
    });

    it("maps 'no-answer' to 'no-answer'", async () => {
      const sid = `noanswer_test_${Date.now()}`;
      await query(
        `INSERT INTO calls (tenant_id, lead_id, status, provider_call_id)
         VALUES ($1, (SELECT id FROM leads LIMIT 1), 'queued', $2)`,
        [tenantId, sid]
      );

      const res = await request(app)
        .post(`/webhooks/telephony/status?secret=${testSecret}`)
        .send({ CallSid: sid, Status: "no-answer" });

      expect(res.status).toBe(200);
      expect(res.body.internalStatus).toBe("no-answer");
    });

    it("maps 'failed' to 'failed'", async () => {
      const sid = `failed_test_${Date.now()}`;
      await query(
        `INSERT INTO calls (tenant_id, lead_id, status, provider_call_id)
         VALUES ($1, (SELECT id FROM leads LIMIT 1), 'queued', $2)`,
        [tenantId, sid]
      );

      const res = await request(app)
        .post(`/webhooks/telephony/status?secret=${testSecret}`)
        .send({ CallSid: sid, Status: "failed" });

      expect(res.status).toBe(200);
      expect(res.body.internalStatus).toBe("failed");
    });
  });

  describe("5. Dev Allowlist Enforcement & Masking", () => {
    it("blocks numbers not in DIAL_ALLOWLIST when dialing via ExotelProvider", async () => {
      const provider = new ExotelProvider();

      const nonAllowlistedLead = {
        id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        tenant_id: tenantId,
        name: "Forbidden Lead",
        phone_e164: nonAllowlistedPhone,
        attempts: 0,
        status: "pending",
      };

      await expect(
        provider.startOutboundCall({
          callId: "test_call_allowlist",
          lead: nonAllowlistedLead,
        })
      ).rejects.toThrow(/DEV_ALLOWLIST_BLOCKED/);
    });

    it("masks phone numbers correctly except the last 4 digits in non-production environments", () => {
      expect(maskPhoneNumber("+919999999999")).toBe("+91******9999");
      expect(maskPhoneNumber("+919876543210")).toBe("+91******3210");
      expect(maskPhoneNumber("1234")).toBe("1234");
    });

    it("logs warning when placeholder number +919999999999 is in DIAL_ALLOWLIST", () => {
      const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
      const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});

      logAllowlistWarnings(false, ["+919999999999", "+919876543210"]);

      expect(warnSpy).toHaveBeenCalledWith("placeholder number in DIAL_ALLOWLIST");
      expect(logSpy).toHaveBeenCalledWith(expect.stringContaining("+91******9999"));

      warnSpy.mockRestore();
      logSpy.mockRestore();
    });
  });
});
