import { describe, it, expect, beforeAll, afterAll } from "vitest";
import { query, pool } from "../db/index";
import { seed } from "../db/seed";
import { config } from "../config";
import { evaluateDialGate } from "../dialer/gate";
import { addDncNumber } from "../services/dncService";
import { enqueueDialLead, dialQueue } from "../dialer/queue";
import { processDialJob } from "../dialer/worker";
import { sweepStuckCalls } from "../dialer/sweeper";
import { redis } from "../db/redis";
import { setTelephonyProvider } from "../telephony/index";
import { MockProvider } from "../telephony/mock.provider";
import request from "supertest";
import app from "../app";

describe("Dialer Queue & Compliance Gate", () => {
  const tenantId = config.defaultTenantId;
  const allowlistedPhone = "+919999999999";
  const nonAllowlistedPhone = "+919876543211";

  beforeAll(async () => {
    setTelephonyProvider(new MockProvider());
    await seed();
    // Clean up any lingering active calls from previous tests so concurrency gate is clean
    await query("UPDATE calls SET status = 'completed' WHERE status IN ('queued', 'ringing', 'answered')");
    // Ensure allowlist in config includes allowlistedPhone
    if (!config.dialAllowlist.includes(allowlistedPhone)) {
      config.dialAllowlist.push(allowlistedPhone);
    }
  });

  afterAll(async () => {
    await dialQueue.close();
    await pool.end();
    redis.disconnect();
  });

  it("blocks a number not on the dev allowlist in non-production", async () => {
    const lead = {
      id: "11111111-1111-1111-1111-111111111111",
      tenant_id: tenantId,
      name: "Non Allowlisted Lead",
      phone_e164: nonAllowlistedPhone,
      attempts: 0,
      status: "pending",
    };

    const gate = await evaluateDialGate(tenantId, lead);
    expect(gate.allowed).toBe(false);
    expect(gate.action).toBe("block");
    expect(gate.reason).toBe("DEV_ALLOWLIST_RESTRICTED");
  });

  it("blocks DNC number at dial time even if added after lead creation", async () => {
    const dncPhone = "+919999999999"; // on allowlist, but will be added to DNC
    await addDncNumber(tenantId, dncPhone, "Customer opted out after intake");

    const lead = {
      id: "22222222-2222-2222-2222-222222222222",
      tenant_id: tenantId,
      name: "Post-Intake DNC Lead",
      phone_e164: dncPhone,
      attempts: 0,
      status: "pending",
    };

    const gate = await evaluateDialGate(tenantId, lead);
    expect(gate.allowed).toBe(false);
    expect(gate.action).toBe("block");
    expect(gate.reason).toBe("DNC_REGISTERED_AT_DIAL_TIME");

    // Clean up DNC
    await query("DELETE FROM dnc_numbers WHERE phone_e164 = $1", [dncPhone]);
  });

  it("reschedules to the next window start when evaluated outside the calling window", async () => {
    const lead = {
      id: "33333333-3333-3333-3333-333333333333",
      tenant_id: tenantId,
      name: "Night Lead",
      phone_e164: allowlistedPhone,
      attempts: 0,
      status: "pending",
    };

    // Construct a time at 23:30 Asia/Kolkata (outside 09:00 - 21:00)
    // 23:30 IST is 18:00 UTC
    const nightTimeUtc = new Date(Date.UTC(2026, 8, 30, 18, 0, 0));

    const gate = await evaluateDialGate(tenantId, lead, nightTimeUtc);
    expect(gate.allowed).toBe(false);
    expect(gate.action).toBe("reschedule");
    expect(gate.reason).toBe("OUTSIDE_CALLING_HOURS_WINDOW");
    expect(gate.details?.nextWindowStart).toBeDefined();
    expect(gate.details?.delayMs).toBeGreaterThan(0);
  });

  it("respects the concurrency cap and counts 'answered' calls toward MAX_CONCURRENT_CALLS", async () => {
    // Create MAX_CONCURRENT_CALLS in status 'answered'
    const dummyCallIds: string[] = [];
    for (let i = 0; i < config.maxConcurrentCalls; i++) {
      const res = await query<{ id: string }>(
        `INSERT INTO calls (tenant_id, lead_id, status)
         SELECT $1, id, 'answered' FROM leads LIMIT 1
         RETURNING id`,
        [tenantId]
      );
      dummyCallIds.push(res.rows[0].id);
    }

    const lead = {
      id: "44444444-4444-4444-4444-444444444444",
      tenant_id: tenantId,
      name: "Concurrent Queue Lead",
      phone_e164: allowlistedPhone,
      attempts: 0,
      status: "pending",
    };

    // Provide a time inside window: 14:00 IST (08:30 UTC)
    const middayUtc = new Date(Date.UTC(2026, 8, 30, 8, 30, 0));
    const gate = await evaluateDialGate(tenantId, lead, middayUtc);

    expect(gate.allowed).toBe(false);
    expect(gate.action).toBe("retry_10s");
    expect(gate.reason).toBe("CONCURRENCY_LIMIT_REACHED");

    // Clean up dummy calls
    await query("DELETE FROM calls WHERE id = ANY($1)", [dummyCallIds]);
  });

  it("marks lead exhausted when attempts reach 3", async () => {
    const lead = {
      id: "55555555-5555-5555-5555-555555555555",
      tenant_id: tenantId,
      name: "3x Attempted Lead",
      phone_e164: allowlistedPhone,
      attempts: 3,
      status: "pending",
    };

    const middayUtc = new Date(Date.UTC(2026, 8, 30, 8, 30, 0));
    const gate = await evaluateDialGate(tenantId, lead, middayUtc);

    expect(gate.allowed).toBe(false);
    expect(gate.action).toBe("exhaust");
    expect(gate.reason).toBe("MAX_ATTEMPTS_EXHAUSTED");
  });

  it("creates only one dial job when the same lead is sent twice on first dial", async () => {
    const testLeadRes = await query<{ id: string }>(
      `INSERT INTO leads (tenant_id, name, phone_e164, status)
       VALUES ($1, 'Idempotency Lead', $2, 'pending')
       RETURNING id`,
      [tenantId, allowlistedPhone]
    );
    const testLeadId = testLeadRes.rows[0].id;

    // Enqueue first time
    const job1 = await enqueueDialLead(testLeadId, tenantId);
    expect(job1.id).toBe(testLeadId);

    // Enqueue second time with same leadId
    const job2 = await enqueueDialLead(testLeadId, tenantId);
    expect(job2.id).toBe(testLeadId);

    // Clean up
    await query("DELETE FROM leads WHERE id = $1", [testLeadId]);
  });

  it("assigns unique job IDs for retries and reschedules without deduplication dropping", async () => {
    const leadId = "77777777-7777-7777-7777-777777777777";

    const retryAttemptJob = await enqueueDialLead(leadId, tenantId, {
      delayMs: 1000,
      attempt: 2,
      reason: "retry_attempt",
    });
    expect(retryAttemptJob.id).toContain(`${leadId}:attempt-2:`);

    const retryConcurrencyJob = await enqueueDialLead(leadId, tenantId, {
      delayMs: 10000,
      attempt: 1,
      reason: "retry_concurrency",
    });
    expect(retryConcurrencyJob.id).toContain(`${leadId}:retry-concurrency:`);

    const reschedJob = await enqueueDialLead(leadId, tenantId, {
      delayMs: 3600000,
      attempt: 1,
      reason: "reschedule_window",
    });
    expect(reschedJob.id).toContain(`${leadId}:resched:`);

    // Verify all 3 jobs exist distinctly in the queue
    expect(retryAttemptJob.id).not.toBe(retryConcurrencyJob.id);
    expect(retryConcurrencyJob.id).not.toBe(reschedJob.id);
  });

  it("end-to-end retry: lead gets no-answer -> retry job is created -> runs and dials again", async () => {
    // 1. Create a lead with 0 attempts
    const leadRes = await query<{ id: string; attempts: number }>(
      `INSERT INTO leads (tenant_id, name, phone_e164, status, attempts)
       VALUES ($1, 'Retry Test Customer', $2, 'pending', 0)
       RETURNING id, attempts`,
      [tenantId, allowlistedPhone]
    );
    const retryLeadId = leadRes.rows[0].id;

    // 2. Run first dial job (use daytime timestamp so test runs deterministically at any hour)
    const daytimeDate = new Date("2026-09-30T10:00:00.000Z"); // 15:30 IST
    const firstJob = await enqueueDialLead(retryLeadId, tenantId);
    await processDialJob(firstJob, daytimeDate);

    // Verify attempts incremented to 1 on dial start
    const leadAfterFirstDial = await query<{ attempts: number; status: string }>(
      "SELECT attempts, status FROM leads WHERE id = $1",
      [retryLeadId]
    );
    expect(leadAfterFirstDial.rows[0].attempts).toBe(1);
    expect(leadAfterFirstDial.rows[0].status).toBe("calling");

    // Retrieve created call
    const callRes = await query<{ id: string; provider_call_id: string }>(
      "SELECT id, provider_call_id FROM calls WHERE lead_id = $1 ORDER BY created_at DESC LIMIT 1",
      [retryLeadId]
    );
    const firstCall = callRes.rows[0];
    expect(firstCall.provider_call_id).toBeDefined();

    // 3. Telephony provider sends 'no-answer' status callback
    const statusRes = await request(app)
      .post("/webhooks/telephony/status")
      .set("x-telephony-secret", config.telephonyWebhookSecret)
      .send({
        provider_call_id: firstCall.provider_call_id,
        status: "no-answer",
      });
    expect(statusRes.status).toBe(200);

    // Verify lead status reset to 'pending' with a next_attempt_at set
    const leadAfterFailure = await query<{ status: string; next_attempt_at: string; attempts: number }>(
      "SELECT status, next_attempt_at, attempts FROM leads WHERE id = $1",
      [retryLeadId]
    );
    expect(leadAfterFailure.rows[0].status).toBe("pending");
    expect(leadAfterFailure.rows[0].next_attempt_at).toBeDefined();
    // Attempts was NOT double-incremented by the failure status
    expect(leadAfterFailure.rows[0].attempts).toBe(1);

    // 4. Find the retry job in BullMQ
    const delayedJobs = await dialQueue.getDelayed();
    const retryJob = delayedJobs.find((j) => j.data.leadId === retryLeadId);
    expect(retryJob).toBeDefined();
    expect(retryJob?.id).toContain(`${retryLeadId}:attempt-2:`);

    // 5. Execute the retry job and verify it actually dials again
    await processDialJob(retryJob!, daytimeDate);

    // Verify attempts incremented to 2 and a second call record was created
    const leadAfterSecondDial = await query<{ attempts: number; status: string }>(
      "SELECT attempts, status FROM leads WHERE id = $1",
      [retryLeadId]
    );
    expect(leadAfterSecondDial.rows[0].attempts).toBe(2);

    const allCallsRes = await query(
      "SELECT id, status FROM calls WHERE lead_id = $1",
      [retryLeadId]
    );
    expect(allCallsRes.rows.length).toBe(2);

    // Clean up
    await query("DELETE FROM calls WHERE lead_id = $1", [retryLeadId]);
    await query("DELETE FROM leads WHERE id = $1", [retryLeadId]);
  });

  it("logs speed-to-lead seconds in dial_initiated event", async () => {
    // Insert a lead created 5 seconds ago
    const pastDate = new Date(Date.now() - 5000).toISOString();
    const leadRes = await query<{ id: string }>(
      `INSERT INTO leads (tenant_id, name, phone_e164, status, created_at)
       VALUES ($1, 'Speed Lead', $2, 'pending', $3)
       RETURNING id`,
      [tenantId, allowlistedPhone, pastDate]
    );
    const speedLeadId = leadRes.rows[0].id;

    const daytimeDate = new Date("2026-09-30T10:00:00.000Z"); // 15:30 IST
    const job = await enqueueDialLead(speedLeadId, tenantId);
    await processDialJob(job, daytimeDate);

    const callRes = await query<{ id: string }>(
      "SELECT id FROM calls WHERE lead_id = $1 LIMIT 1",
      [speedLeadId]
    );
    expect(callRes.rows.length).toBe(1);

    const eventRes = await query<{ payload_json: any }>(
      "SELECT payload_json FROM call_events WHERE call_id = $1 AND type = 'dial_initiated'",
      [callRes.rows[0].id]
    );
    expect(eventRes.rows.length).toBe(1);

    const payload = eventRes.rows[0].payload_json;
    expect(payload.speed_to_lead_seconds).toBeGreaterThanOrEqual(4.5);
    expect(payload.speed_to_lead_ms).toBeGreaterThanOrEqual(4500);

    // Clean up
    await query("DELETE FROM calls WHERE lead_id = $1", [speedLeadId]);
    await query("DELETE FROM leads WHERE id = $1", [speedLeadId]);
  });

  describe("Stuck-Call Sweeper", () => {
    it("sweeps ringing calls older than 2 minutes and marks them failed/stale", async () => {
      // Create a stale ringing call
      const leadRes = await query<{ id: string }>(
        `INSERT INTO leads (tenant_id, name, phone_e164, status)
         VALUES ($1, 'Stale Call Lead', $2, 'calling')
         RETURNING id`,
        [tenantId, allowlistedPhone]
      );
      const staleLeadId = leadRes.rows[0].id;

      const callRes = await query<{ id: string }>(
        `INSERT INTO calls (tenant_id, lead_id, status, created_at)
         VALUES ($1, $2, 'ringing', NOW() - INTERVAL '3 minutes')
         RETURNING id`,
        [tenantId, staleLeadId]
      );
      const staleCallId = callRes.rows[0].id;

      // Run sweeper
      const sweepResult = await sweepStuckCalls();
      expect(sweepResult.sweptCount).toBeGreaterThanOrEqual(1);

      // Verify call is now failed with outcome 'stale'
      const updatedCall = await query<{ status: string; outcome: string }>(
        "SELECT status, outcome FROM calls WHERE id = $1",
        [staleCallId]
      );
      expect(updatedCall.rows[0].status).toBe("failed");
      expect(updatedCall.rows[0].outcome).toBe("stale");

      // Verify event was logged
      const eventRes = await query<{ payload_json: any }>(
        "SELECT payload_json FROM call_events WHERE call_id = $1 AND type = 'call_stale_swept'",
        [staleCallId]
      );
      expect(eventRes.rows.length).toBe(1);
      expect(eventRes.rows[0].payload_json.reason).toBe("stale");
      expect(eventRes.rows[0].payload_json.previous_status).toBe("ringing");

      // Clean up
      await query("DELETE FROM calls WHERE id = $1", [staleCallId]);
      await query("DELETE FROM leads WHERE id = $1", [staleLeadId]);
    });

    it("sweeps answered calls older than 15 minutes and marks them failed/stale", async () => {
      const leadRes = await query<{ id: string }>(
        `INSERT INTO leads (tenant_id, name, phone_e164, status)
         VALUES ($1, 'Stale Answered Lead', $2, 'calling')
         RETURNING id`,
        [tenantId, allowlistedPhone]
      );
      const staleLeadId = leadRes.rows[0].id;

      const callRes = await query<{ id: string }>(
        `INSERT INTO calls (tenant_id, lead_id, status, answered_at, created_at)
         VALUES ($1, $2, 'answered', NOW() - INTERVAL '16 minutes', NOW() - INTERVAL '17 minutes')
         RETURNING id`,
        [tenantId, staleLeadId]
      );
      const staleCallId = callRes.rows[0].id;

      // Run sweeper
      const sweepResult = await sweepStuckCalls();
      expect(sweepResult.sweptCount).toBeGreaterThanOrEqual(1);

      const updatedCall = await query<{ status: string; outcome: string }>(
        "SELECT status, outcome FROM calls WHERE id = $1",
        [staleCallId]
      );
      expect(updatedCall.rows[0].status).toBe("failed");
      expect(updatedCall.rows[0].outcome).toBe("stale");

      // Clean up
      await query("DELETE FROM calls WHERE id = $1", [staleCallId]);
      await query("DELETE FROM leads WHERE id = $1", [staleLeadId]);
    });
  });
});
