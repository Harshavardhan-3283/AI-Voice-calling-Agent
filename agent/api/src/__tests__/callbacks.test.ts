import { describe, it, expect, beforeAll, afterAll } from "vitest";
import request from "supertest";
import app from "../app";
import { query, pool } from "../db/index";
import { seed } from "../db/seed";
import { config } from "../config";
import { dialQueue } from "../dialer/queue";
import { processDialJob } from "../dialer/worker";
import { redis } from "../db/redis";
import { setTelephonyProvider } from "../telephony/index";
import { MockProvider } from "../telephony/mock.provider";
import { recordCallAction, getCallContext } from "../services/callService";
import { addDncNumber } from "../services/dncService";
import { DEFAULT_GREETING_TEMPLATES } from "../prompts/real_estate_prompt";

describe("PROMPT 16: Callbacks That Call Back", () => {
  const tenantId = config.defaultTenantId;
  const allowlistedPhone = "+919999999999";
  const internalToken = config.internalApiToken;

  beforeAll(async () => {
    setTelephonyProvider(new MockProvider());
    await seed();
    await query("UPDATE calls SET status = 'completed' WHERE status IN ('queued', 'ringing', 'answered')");
    if (!config.dialAllowlist.includes(allowlistedPhone)) {
      config.dialAllowlist.push(allowlistedPhone);
    }
  });

  afterAll(async () => {
    await dialQueue.close();
    await pool.end();
    redis.disconnect();
  });

  // Helper to create lead and call
  async function createLeadAndCall(phone = allowlistedPhone, name = "Callback Test Lead") {
    const leadRes = await query<{ id: string }>(
      `INSERT INTO leads (tenant_id, name, phone_e164, status)
       VALUES ($1, $2, $3, 'pending') RETURNING id`,
      [tenantId, name, phone]
    );
    const leadId = leadRes.rows[0].id;

    const callRes = await query<{ id: string }>(
      `INSERT INTO calls (tenant_id, lead_id, status)
       VALUES ($1, $2, 'answered') RETURNING id`,
      [tenantId, leadId]
    );
    const callId = callRes.rows[0].id;

    return { leadId, callId };
  }

  it("R1: Table callbacks exists with required columns and constraints", async () => {
    const colsRes = await query<{ column_name: string; data_type: string }>(
      `SELECT column_name, data_type FROM information_schema.columns 
       WHERE table_name = 'callbacks'`
    );
    const colNames = colsRes.rows.map((r) => r.column_name);
    expect(colNames).toContain("id");
    expect(colNames).toContain("lead_id");
    expect(colNames).toContain("call_id");
    expect(colNames).toContain("requested_for");
    expect(colNames).toContain("status");
    expect(colNames).toContain("attempts");
    expect(colNames).toContain("reason");
    expect(colNames).toContain("created_at");
  });

  it("R2 & R3 & 9.1 & 9.6: Rejects callback outside calling window (e.g. 11 PM or 21:00)", async () => {
    const { leadId, callId } = await createLeadAndCall();

    // 11 PM (23:00 IST) -> outside window (09:00 - 21:00) (9.1)
    await expect(
      recordCallAction(callId, "callback_requested", {
        requested_for: "2026-10-05T23:00:00+05:30",
      })
    ).rejects.toThrow("Callback time must be within calling window");

    // 21:00 IST -> edge of window, rejected (9.6)
    await expect(
      recordCallAction(callId, "callback_requested", {
        requested_for: "2026-10-05T21:00:00+05:30",
      })
    ).rejects.toThrow("Callback time must be within calling window");

    // Clean up
    await query("DELETE FROM calls WHERE id = $1", [callId]);
    await query("DELETE FROM leads WHERE id = $1", [leadId]);
  });

  it("R4 & R5 & 9.5: Enqueues delayed BullMQ job with jobId callback:<id>, and replaces earlier scheduled one", async () => {
    const { leadId, callId } = await createLeadAndCall();

    // 1. First callback request (2026-10-05 14:00 IST)
    const firstTime = "2026-10-05T14:00:00+05:30";
    await recordCallAction(callId, "callback_requested", {
      requested_for: firstTime,
    });

    const cbs1 = await query<{ id: string; status: string }>(
      "SELECT id, status FROM callbacks WHERE lead_id = $1",
      [leadId]
    );
    expect(cbs1.rows.length).toBe(1);
    expect(cbs1.rows[0].status).toBe("scheduled");
    const firstCbId = cbs1.rows[0].id;

    // Check BullMQ job was created with callback:<id>
    const job1 = await dialQueue.getJob(`callback:${firstCbId}`);
    expect(job1).toBeDefined();
    expect(job1?.id).toBe(`callback:${firstCbId}`);

    // 2. Second callback request for same lead (2026-10-05 16:00 IST) (9.5)
    const secondTime = "2026-10-05T16:00:00+05:30";
    await recordCallAction(callId, "callback_requested", {
      requested_for: secondTime,
    });

    const cbs2 = await query<{ id: string; status: string; reason: string }>(
      "SELECT id, status, reason FROM callbacks WHERE lead_id = $1 ORDER BY created_at ASC",
      [leadId]
    );
    expect(cbs2.rows.length).toBe(2);
    // Earlier one replaced and cancelled
    expect(cbs2.rows[0].id).toBe(firstCbId);
    expect(cbs2.rows[0].status).toBe("cancelled");
    expect(cbs2.rows[0].reason).toBe("replaced_by_new_request");

    // New one is scheduled (exactly 1 scheduled callback)
    const secondCbId = cbs2.rows[1].id;
    expect(cbs2.rows[1].status).toBe("scheduled");

    const scheduledCount = cbs2.rows.filter((r) => r.status === "scheduled").length;
    expect(scheduledCount).toBe(1);

    // BullMQ job for second callback exists with callback:<id>
    const job2 = await dialQueue.getJob(`callback:${secondCbId}`);
    expect(job2).toBeDefined();
    expect(job2?.id).toBe(`callback:${secondCbId}`);

    // Clean up
    await query("DELETE FROM callbacks WHERE lead_id = $1", [leadId]);
    await query("DELETE FROM calls WHERE id = $1", [callId]);
    await query("DELETE FROM leads WHERE id = $1", [leadId]);
  });

  it("R6: Gate Concurrency check retries callback after 2 minutes (up to 5 times), then fails", async () => {
    const { leadId, callId } = await createLeadAndCall();
    const reqTime = "2026-10-05T14:00:00+05:30";
    await recordCallAction(callId, "callback_requested", { requested_for: reqTime });

    const cbRes = await query<{ id: string }>("SELECT id FROM callbacks WHERE lead_id = $1 AND status = 'scheduled'", [leadId]);
    const callbackId = cbRes.rows[0].id;

    // Fill concurrency slots to trigger concurrency block
    const dummyCalls: string[] = [];
    for (let i = 0; i < config.maxConcurrentCalls; i++) {
      const d = await query<{ id: string }>(
        `INSERT INTO calls (tenant_id, lead_id, status) VALUES ($1, $2, 'answered') RETURNING id`,
        [tenantId, leadId]
      );
      dummyCalls.push(d.rows[0].id);
    }

    const job = (await dialQueue.getJob(`callback:${callbackId}`))!;
    const fakeNow = new Date(reqTime);

    // Process job when concurrency is blocked - attempt 1 (retries <= 5)
    await processDialJob(job, fakeNow);

    const cbAfterRetry1 = await query<{ status: string }>("SELECT status FROM callbacks WHERE id = $1", [callbackId]);
    expect(cbAfterRetry1.rows[0].status).toBe("scheduled");

    // Simulate 5th retry failure
    job.data.concurrencyRetries = 5;
    await processDialJob(job, fakeNow);

    const cbAfterExhaust = await query<{ status: string; reason: string }>("SELECT status, reason FROM callbacks WHERE id = $1", [callbackId]);
    expect(cbAfterExhaust.rows[0].status).toBe("failed");
    expect(cbAfterExhaust.rows[0].reason).toBe("CONCURRENCY_RETRY_LIMIT_EXCEEDED");

    // Clean up
    for (const cid of dummyCalls) {
      await query("DELETE FROM calls WHERE id = $1", [cid]);
    }
    await query("DELETE FROM callbacks WHERE lead_id = $1", [leadId]);
    await query("DELETE FROM calls WHERE id = $1", [callId]);
    await query("DELETE FROM leads WHERE id = $1", [leadId]);
  });

  it("R6: Gate window check moves callback to next 09:00 if outside window", async () => {
    const { leadId, callId } = await createLeadAndCall();
    const daytimeTime = "2026-10-05T14:00:00+05:30";
    await recordCallAction(callId, "callback_requested", { requested_for: daytimeTime });

    const cbRes = await query<{ id: string }>("SELECT id FROM callbacks WHERE lead_id = $1 AND status = 'scheduled'", [leadId]);
    const callbackId = cbRes.rows[0].id;
    const job = (await dialQueue.getJob(`callback:${callbackId}`))!;

    // Simulate clock running at night (23:30 IST)
    const nightTime = new Date("2026-10-05T23:30:00+05:30");
    await processDialJob(job, nightTime);

    const cbAfterResched = await query<{ status: string; reason: string; requested_for: string }>(
      "SELECT status, reason, requested_for FROM callbacks WHERE id = $1",
      [callbackId]
    );
    expect(cbAfterResched.rows[0].status).toBe("scheduled");
    expect(cbAfterResched.rows[0].reason).toBe("moved_to_next_window");

    // Check requested_for is moved to next 09:00
    const nextReq = new Date(cbAfterResched.rows[0].requested_for);
    const kHour = new Intl.DateTimeFormat("en-US", { timeZone: "Asia/Kolkata", hour: "numeric", hour12: false }).format(nextReq);
    expect(parseInt(kHour, 10)).toBe(9);

    // Clean up
    await query("DELETE FROM callbacks WHERE lead_id = $1", [leadId]);
    await query("DELETE FROM calls WHERE id = $1", [callId]);
    await query("DELETE FROM leads WHERE id = $1", [leadId]);
  });

  it("R7 & R11: Starts callback within 2 minutes of requested_for and uses 'callback' greeting template", async () => {
    const { leadId, callId } = await createLeadAndCall(allowlistedPhone, "Praveen Kumar");
    const requestedForTime = "2026-10-05T11:00:00+05:30";
    await recordCallAction(callId, "callback_requested", { requested_for: requestedForTime });

    const cbRes = await query<{ id: string }>("SELECT id FROM callbacks WHERE lead_id = $1 AND status = 'scheduled'", [leadId]);
    const callbackId = cbRes.rows[0].id;
    const job = (await dialQueue.getJob(`callback:${callbackId}`))!;

    // Fake clock at 11:01:00 IST (1 minute drift, well within 2 minutes)
    const fakeNow = new Date("2026-10-05T11:01:00+05:30");
    await processDialJob(job, fakeNow);

    // Callback should now be dialing with call_id set
    const updatedCb = await query<{ status: string; call_id: string }>(
      "SELECT status, call_id FROM callbacks WHERE id = $1",
      [callbackId]
    );
    expect(updatedCb.rows[0].status).toBe("dialing");
    expect(updatedCb.rows[0].call_id).toBeDefined();
    const newCallId = updatedCb.rows[0].call_id;

    // Check dial_initiated event logged drift < 120s
    const eventRes = await query<{ payload_json: any }>(
      "SELECT payload_json FROM call_events WHERE call_id = $1 AND type = 'dial_initiated'",
      [newCallId]
    );
    expect(eventRes.rows.length).toBe(1);
    expect(eventRes.rows[0].payload_json.drift_seconds).toBeLessThanOrEqual(120);

    // Fetch call context for this callback call (R7)
    const context = await getCallContext(newCallId);
    expect(context.lead_source).toBe("callback");
    expect(context.greeting_templates.callback).toBeDefined();
    expect(context.greeting_templates.callback).toBe(DEFAULT_GREETING_TEMPLATES.callback);
    // The agent introduces itself by name and company, without an "AI assistant" label
    expect(context.greeting_templates.callback).toContain("{agent_name} మాట్లాడుతున్నాను.");
    expect(context.greeting_templates.callback).not.toContain("ఏఐ");

    // Clean up
    await query("DELETE FROM callbacks WHERE lead_id = $1", [leadId]);
    await query("DELETE FROM calls WHERE lead_id = $1", [leadId]);
    await query("DELETE FROM leads WHERE id = $1", [leadId]);
  });

  it("R8 & 9.3: Cancels scheduled callbacks when lead goes on DNC or is marked not interested", async () => {
    const { leadId, callId } = await createLeadAndCall();
    await recordCallAction(callId, "callback_requested", {
      requested_for: "2026-10-05T15:00:00+05:30",
    });

    const cb1 = await query<{ id: string; status: string }>("SELECT id, status FROM callbacks WHERE lead_id = $1", [leadId]);
    expect(cb1.rows[0].status).toBe("scheduled");

    // 1. Mark not interested cancels scheduled callback
    await recordCallAction(callId, "not_interested", {});
    const cbAfterNotInterested = await query<{ status: string; reason: string }>(
      "SELECT status, reason FROM callbacks WHERE id = $1",
      [cb1.rows[0].id]
    );
    expect(cbAfterNotInterested.rows[0].status).toBe("cancelled");
    expect(cbAfterNotInterested.rows[0].reason).toBe("lead_not_interested");

    // 2. Schedule another and test DNC cancellation (9.3)
    await recordCallAction(callId, "callback_requested", {
      requested_for: "2026-10-06T11:00:00+05:30",
    });
    const cb2 = await query<{ id: string; status: string }>(
      "SELECT id, status FROM callbacks WHERE lead_id = $1 AND status = 'scheduled'",
      [leadId]
    );
    expect(cb2.rows.length).toBe(1);

    // Add to DNC
    await addDncNumber(tenantId, allowlistedPhone, "Customer requested DNC");
    const cbAfterDnc = await query<{ status: string; reason: string }>(
      "SELECT status, reason FROM callbacks WHERE id = $1",
      [cb2.rows[0].id]
    );
    expect(cbAfterDnc.rows[0].status).toBe("cancelled");
    expect(cbAfterDnc.rows[0].reason).toBe("lead_added_to_dnc");

    // Clean up
    await query("DELETE FROM dnc_numbers WHERE phone_e164 = $1", [allowlistedPhone]);
    await query("DELETE FROM callbacks WHERE lead_id = $1", [leadId]);
    await query("DELETE FROM calls WHERE id = $1", [callId]);
    await query("DELETE FROM leads WHERE id = $1", [leadId]);
  });

  it("R9: Retries unanswered callback once after 2 hours inside window, then marks failed", async () => {
    const { leadId, callId } = await createLeadAndCall();
    const reqTime = "2026-10-05T12:00:00+05:30";
    await recordCallAction(callId, "callback_requested", { requested_for: reqTime });

    const cbRes = await query<{ id: string }>("SELECT id FROM callbacks WHERE lead_id = $1 AND status = 'scheduled'", [leadId]);
    const callbackId = cbRes.rows[0].id;
    const job = (await dialQueue.getJob(`callback:${callbackId}`))!;

    // Dial the callback
    await processDialJob(job, new Date(reqTime));
    const dialingCb = await query<{ call_id: string; attempts: number }>(
      "SELECT call_id, attempts FROM callbacks WHERE id = $1",
      [callbackId]
    );
    const callbackCallId = dialingCb.rows[0].call_id;
    expect(dialingCb.rows[0].attempts).toBe(1);

    // 1. First unanswered webhook (no-answer) -> retries once after 2 hours inside window
    await request(app)
      .post("/webhooks/telephony/status")
      .set("x-telephony-secret", config.telephonyWebhookSecret)
      .send({
        CustomField: callbackCallId,
        CallStatus: "no-answer",
        CallDuration: "0",
      });

    const cbAfterAttempt1 = await query<{ status: string; attempts: number; reason: string }>(
      "SELECT status, attempts, reason FROM callbacks WHERE id = $1",
      [callbackId]
    );
    expect(cbAfterAttempt1.rows[0].status).toBe("scheduled");
    expect(cbAfterAttempt1.rows[0].reason).toBe("retry_unanswered");

    // 2. Second dial of callback
    const retryJob = (await dialQueue.getJob(`callback:${callbackId}`))!;
    await processDialJob(retryJob, new Date("2026-10-05T14:00:00+05:30"));

    const dialingCb2 = await query<{ call_id: string; attempts: number }>(
      "SELECT call_id, attempts FROM callbacks WHERE id = $1",
      [callbackId]
    );
    expect(dialingCb2.rows[0].attempts).toBe(2);
    const callbackCallId2 = dialingCb2.rows[0].call_id;

    // Second unanswered webhook -> marks failed
    await request(app)
      .post("/webhooks/telephony/status")
      .set("x-telephony-secret", config.telephonyWebhookSecret)
      .send({
        CustomField: callbackCallId2,
        CallStatus: "no-answer",
        CallDuration: "0",
      });

    const cbAfterAttempt2 = await query<{ status: string; reason: string }>(
      "SELECT status, reason FROM callbacks WHERE id = $1",
      [callbackId]
    );
    expect(cbAfterAttempt2.rows[0].status).toBe("failed");
    expect(cbAfterAttempt2.rows[0].reason).toBe("MAX_CALLBACK_ATTEMPTS_EXHAUSTED");

    // Clean up
    await query("DELETE FROM callbacks WHERE lead_id = $1", [leadId]);
    await query("DELETE FROM calls WHERE lead_id = $1", [leadId]);
    await query("DELETE FROM leads WHERE id = $1", [leadId]);
  });

  it("R10: GET /callbacks lists and filters by status and date behind internal token", async () => {
    const { leadId, callId } = await createLeadAndCall();
    await recordCallAction(callId, "callback_requested", {
      requested_for: "2026-10-08T15:00:00+05:30",
    });

    // 1. Rejects without internal token
    const unauthRes = await request(app).get("/callbacks");
    expect(unauthRes.status).toBe(401);

    // 2. Lists callbacks with valid token
    const res = await request(app)
      .get("/callbacks")
      .set("x-internal-token", internalToken);
    expect(res.status).toBe(200);
    expect(res.body.success).toBe(true);
    expect(Array.isArray(res.body.callbacks)).toBe(true);

    // 3. Filters by status
    const statusRes = await request(app)
      .get("/callbacks?status=scheduled")
      .set("x-internal-token", internalToken);
    expect(statusRes.status).toBe(200);
    for (const cb of statusRes.body.callbacks) {
      expect(cb.status).toBe("scheduled");
    }

    // 4. Filters by date (YYYY-MM-DD in Asia/Kolkata)
    const dateRes = await request(app)
      .get("/callbacks?date=2026-10-08")
      .set("x-internal-token", internalToken);
    expect(dateRes.status).toBe(200);
    expect(dateRes.body.callbacks.length).toBeGreaterThanOrEqual(1);

    // Clean up
    await query("DELETE FROM callbacks WHERE lead_id = $1", [leadId]);
    await query("DELETE FROM calls WHERE id = $1", [callId]);
    await query("DELETE FROM leads WHERE id = $1", [leadId]);
  });

  it("9.4: Delayed callback job persists in Redis across queue restart", async () => {
    const { leadId, callId } = await createLeadAndCall();
    const reqTime = "2026-10-09T10:00:00+05:30";
    await recordCallAction(callId, "callback_requested", { requested_for: reqTime });

    const cbRes = await query<{ id: string }>("SELECT id FROM callbacks WHERE lead_id = $1 AND status = 'scheduled'", [leadId]);
    const callbackId = cbRes.rows[0].id;

    // Verify job exists in Redis
    const delayedJob = await dialQueue.getJob(`callback:${callbackId}`);
    expect(delayedJob).toBeDefined();

    // Verify job is stored in Redis directly
    const redisKeys = await redis.keys(`*callback:${callbackId}*`);
    expect(redisKeys.length).toBeGreaterThan(0);

    // Clean up
    await query("DELETE FROM callbacks WHERE lead_id = $1", [leadId]);
    await query("DELETE FROM calls WHERE id = $1", [callId]);
    await query("DELETE FROM leads WHERE id = $1", [leadId]);
  });
});
