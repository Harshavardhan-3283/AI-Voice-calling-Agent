import { Worker, Job } from "bullmq";
import { config } from "../config";
import { query, withTransaction } from "../db/index";
import { DIAL_QUEUE_NAME, DialJobData, enqueueDialLead, dialQueue, enqueueCallback } from "./queue";
import { evaluateDialGate } from "./gate";
import { getTelephonyProvider } from "../telephony/index";
import { sweepStuckCalls, reconcileOutboundCalls } from "./sweeper";
import { dispatchOutboundCall, getDialBlockReason, resolveProviderOrNull } from "./dispatch";
import { CREDIT_BLOCK_RECHECK_MS } from "./providerHealth";
import { ProviderConfigError } from "../telephony/errors";
import { last4 } from "../utils/phone";
import { checkCallingWindow } from "../utils/callingWindow";

function getRedisConnectionOptions() {
  const url = new URL(config.redisUrl);
  return {
    host: url.hostname || "localhost",
    port: parseInt(url.port || "6379", 10),
    maxRetriesPerRequest: null,
  };
}

export async function processCallbackJob(
  job: Job<DialJobData>,
  overrideNow?: Date
): Promise<void> {
  const callbackId = job.data.callbackId;
  const tenantId = job.data.tenantId;
  const now = overrideNow || new Date();

  if (!callbackId) {
    console.warn("[Dialer Worker] Callback job missing callbackId. Skipping.");
    return;
  }

  // 1. Fetch callback
  const cbRes = await query<{
    id: string;
    lead_id: string;
    call_id: string | null;
    requested_for: string;
    status: string;
    attempts: number;
  }>("SELECT id, lead_id, call_id, requested_for, status, attempts FROM callbacks WHERE id = $1", [
    callbackId,
  ]);

  if (cbRes.rows.length === 0) {
    console.warn(`[Dialer Worker] Callback ${callbackId} not found. Skipping.`);
    return;
  }

  const callback = cbRes.rows[0];

  // If status is not scheduled (e.g. cancelled, done, failed), skip
  if (callback.status !== "scheduled") {
    console.log(`[Dialer Worker] Callback ${callbackId} status is '${callback.status}'. Skipping.`);
    return;
  }

  // 2. Fetch Lead
  const leadRes = await query<{
    id: string;
    tenant_id: string;
    name: string;
    phone_e164: string;
    status: string;
    attempts: number;
    created_at: string;
  }>(
    "SELECT id, tenant_id, name, phone_e164, status, attempts, created_at FROM leads WHERE id = $1",
    [callback.lead_id]
  );

  if (leadRes.rows.length === 0) {
    await query("UPDATE callbacks SET status = 'failed', reason = 'LEAD_NOT_FOUND' WHERE id = $1", [
      callbackId,
    ]);
    return;
  }

  const lead = leadRes.rows[0];

  // Provider credit block (R6.7): start no new calls; check again in 30 minutes.
  if (await getDialBlockReason()) {
    await enqueueCallback(callbackId, lead.id, tenantId, {
      delayMs: CREDIT_BLOCK_RECHECK_MS,
      concurrencyRetries: job.data.concurrencyRetries || 0,
      attempt: job.data.attempt || 1,
    });
    return;
  }

  // 3. Evaluate Dial Gate (R6)
  // full gate (allowlist, DNC, window, attempt cap, concurrency)
  const gateResult = await evaluateDialGate(tenantId, lead, now);

  if (!gateResult.allowed) {
    console.warn(
      `[Dialer Gate] Callback ${callbackId} (Lead ${last4(lead.phone_e164)}) refused: ${gateResult.reason}`
    );

    switch (gateResult.action) {
      case "block":
        await query("UPDATE callbacks SET status = 'cancelled', reason = $1 WHERE id = $2", [
          gateResult.reason,
          callbackId,
        ]);
        await query("UPDATE leads SET status = 'blocked' WHERE id = $1", [lead.id]);
        return;

      case "exhaust":
        await query(
          "UPDATE callbacks SET status = 'failed', reason = 'MAX_ATTEMPTS_EXHAUSTED' WHERE id = $1",
          [callbackId]
        );
        await query("UPDATE leads SET status = 'exhausted' WHERE id = $1", [lead.id]);
        return;

      case "retry_10s": {
        // Concurrency cap reached: "retry after 2 minutes, at most 5 times" (R6)
        const retries = (job.data.concurrencyRetries || 0) + 1;
        if (retries <= 5) {
          console.log(
            `[Dialer Gate] Callback ${callbackId} concurrency blocked. Retrying after 2 min (${retries}/5)...`
          );
          await enqueueCallback(callbackId, lead.id, tenantId, {
            delayMs: 2 * 60 * 1000,
            concurrencyRetries: retries,
            attempt: job.data.attempt || 1,
          });
        } else {
          console.warn(
            `[Dialer Gate] Callback ${callbackId} concurrency retries exhausted (5/5). Marking failed.`
          );
          await query(
            "UPDATE callbacks SET status = 'failed', reason = 'CONCURRENCY_RETRY_LIMIT_EXCEEDED' WHERE id = $1",
            [callbackId]
          );
        }
        return;
      }

      case "reschedule": {
        // Calling window blocked it: "move it to the next 09:00" (R6)
        const next0900 = gateResult.details?.nextWindowStart
          ? new Date(gateResult.details.nextWindowStart)
          : checkCallingWindow(now).nextWindowStart;
        const delayMs = Math.max(0, next0900.getTime() - now.getTime());

        console.log(
          `[Dialer Gate] Callback ${callbackId} outside window. Rescheduling to ${next0900.toISOString()}`
        );
        await query(
          "UPDATE callbacks SET requested_for = $1, reason = 'moved_to_next_window' WHERE id = $2",
          [next0900.toISOString(), callbackId]
        );
        await enqueueCallback(callbackId, lead.id, tenantId, {
          delayMs,
          concurrencyRetries: 0,
          attempt: job.data.attempt || 1,
        });
        return;
      }
    }
  }

  // 4. Dial Gate Passed -> Start Outbound Call (same provider as first dials, R6.9)
  const provider = resolveProviderOrNull();
  if (!provider) {
    await enqueueCallback(callbackId, lead.id, tenantId, {
      delayMs: CREDIT_BLOCK_RECHECK_MS,
      concurrencyRetries: 0,
      attempt: job.data.attempt || 1,
    });
    return;
  }

  const requestedForMs = new Date(callback.requested_for).getTime();
  const dialTimeMs = now.getTime();
  const driftSeconds = (dialTimeMs - requestedForMs) / 1000;

  // Fetch active agent config
  const agentRes = await query<{
    id: string;
    name: string;
    voice: string;
    system_prompt: string;
    project_name: string;
    company_name: string;
  }>(
    "SELECT id, name, voice, system_prompt, project_name, company_name FROM agents WHERE tenant_id = $1 ORDER BY created_at ASC LIMIT 1",
    [tenantId]
  );

  const agent = agentRes.rows[0];
  if (!agent) {
    throw new Error(`[Dialer Worker] No active voice agent found for tenant ${tenantId}`);
  }

  const call = await withTransaction(async (client) => {
    // Update callback to 'dialing' and increment callback attempts
    await client.query(
      "UPDATE callbacks SET status = 'dialing', attempts = attempts + 1 WHERE id = $1",
      [callbackId]
    );

    // Update lead status to 'calling' and increment lead attempts
    await client.query(
      "UPDATE leads SET status = 'calling', attempts = attempts + 1 WHERE id = $1",
      [lead.id]
    );

    // Create call record with initial status 'queued'
    const cRes = await client.query<{ id: string }>(
      `INSERT INTO calls (tenant_id, lead_id, agent_id, status, started_at)
       VALUES ($1, $2, $3, 'queued', NOW())
       RETURNING id`,
      [tenantId, lead.id, agent.id]
    );
    const callId = cRes.rows[0].id;

    // Link call_id to callback record
    await client.query("UPDATE callbacks SET call_id = $1 WHERE id = $2", [callId, callbackId]);

    // Log dial_initiated event
    const eventPayload = {
      ...gateResult.details,
      callback_id: callbackId,
      requested_for: callback.requested_for,
      dial_initiated_at: new Date(dialTimeMs).toISOString(),
      drift_seconds: Number(driftSeconds.toFixed(2)),
      is_callback: true,
    };

    await client.query(
      `INSERT INTO call_events (call_id, type, payload_json)
       VALUES ($1, 'dial_initiated', $2)`,
      [callId, JSON.stringify(eventPayload)]
    );

    return { id: callId };
  });

  // 5. Trigger Telephony Provider
  await dispatchOutboundCall({ provider, callId: call.id, lead, agent, callbackId });
}

export async function processDialJob(job: Job<DialJobData>, overrideNow?: Date): Promise<void> {
  // Check if job is the repeatable stuck-call sweeper
  if (job.name === "sweep-stuck-calls") {
    await reconcileOutboundCalls({ provider: resolveProviderOrNull() });
    await sweepStuckCalls();
    return;
  }

  // Handle callback jobs
  if (job.data.callbackId || job.name === "dial-callback") {
    await processCallbackJob(job, overrideNow);
    return;
  }

  const { leadId, tenantId, attempt = 1, instantCallId } = job.data;
  if (instantCallId) {
    const { resumeScheduledInstantCall } = await import("../services/instantCallService.js");
    await resumeScheduledInstantCall(instantCallId, tenantId);
    return;
  }

  // 1. Fetch Lead from DB
  const leadRes = await query<{
    id: string;
    tenant_id: string;
    name: string;
    phone_e164: string;
    status: string;
    attempts: number;
    created_at: string;
  }>(
    "SELECT id, tenant_id, name, phone_e164, status, attempts, created_at FROM leads WHERE id = $1",
    [leadId]
  );

  if (leadRes.rows.length === 0) {
    console.warn(`[Dialer Worker] Lead ${leadId} not found. Skipping.`);
    return;
  }

  const lead = leadRes.rows[0];

  // 2. Prevent dialing already completed/blocked/calling leads
  if (["completed", "blocked", "exhausted", "calling"].includes(lead.status)) {
    console.log(`[Dialer Worker] Lead ${leadId} status is '${lead.status}'. Not eligible for dialing.`);
    return;
  }

  // Provider credit block (R6.7): start no new calls; check again in 30 minutes.
  if (await getDialBlockReason()) {
    await enqueueDialLead(leadId, tenantId, {
      delayMs: CREDIT_BLOCK_RECHECK_MS,
      attempt,
      reason: "provider_blocked",
    });
    return;
  }

  // 3. Evaluate Dial Gate
  const gateResult = await evaluateDialGate(tenantId, lead, overrideNow);

  if (!gateResult.allowed) {
    console.warn(`[Dialer Gate] Lead ${last4(lead.phone_e164)} refused: ${gateResult.reason}`);

    switch (gateResult.action) {
      case "block":
        await withTransaction(async (client) => {
          await client.query("UPDATE leads SET status = 'blocked' WHERE id = $1", [leadId]);

          // Create a record in calls and call_events to log the compliance decision
          const callRes = await client.query<{ id: string }>(
            `INSERT INTO calls (tenant_id, lead_id, status, outcome)
             VALUES ($1, $2, 'failed', $3) RETURNING id`,
            [tenantId, leadId, gateResult.reason]
          );
          await client.query(
            `INSERT INTO call_events (call_id, type, payload_json)
             VALUES ($1, 'dial_gate_blocked', $2)`,
            [callRes.rows[0].id, JSON.stringify(gateResult.details || {})]
          );
        });
        return;

      case "exhaust":
        await withTransaction(async (client) => {
          await client.query("UPDATE leads SET status = 'exhausted' WHERE id = $1", [leadId]);
          const callRes = await client.query<{ id: string }>(
            `INSERT INTO calls (tenant_id, lead_id, status, outcome)
             VALUES ($1, $2, 'failed', 'ATTEMPTS_EXHAUSTED') RETURNING id`,
            [tenantId, leadId]
          );
          await client.query(
            `INSERT INTO call_events (call_id, type, payload_json)
             VALUES ($1, 'dial_gate_exhausted', $2)`,
            [callRes.rows[0].id, JSON.stringify(gateResult.details || {})]
          );
        });
        return;

      case "reschedule":
        await query(
          "UPDATE leads SET next_attempt_at = $1 WHERE id = $2",
          [gateResult.details?.nextWindowStart, leadId]
        );
        // Reschedule BullMQ job to next window start with distinct reschedule job ID
        await enqueueDialLead(leadId, tenantId, {
          delayMs: gateResult.details?.delayMs || 3600000,
          attempt,
          reason: "reschedule_window",
        });
        return;

      case "retry_10s":
        // Concurrency limit reached, retry in 10 seconds with distinct retry job ID
        await enqueueDialLead(leadId, tenantId, {
          delayMs: 10000,
          attempt,
          reason: "retry_concurrency",
        });
        return;
    }
  }

  // 4. Dial Gate Passed -> Initiate Outbound Call
  const provider = resolveProviderOrNull();
  if (!provider) {
    await enqueueDialLead(leadId, tenantId, {
      delayMs: CREDIT_BLOCK_RECHECK_MS,
      attempt,
      reason: "provider_blocked",
    });
    return;
  }

  // Calculate Speed-to-Lead Metric (seconds from lead.created_at to dial initiation)
  const leadCreatedMs = new Date(lead.created_at).getTime();
  const nowMs = Date.now();
  const speedToLeadSeconds = Math.max(0, (nowMs - leadCreatedMs) / 1000);
  const speedToLeadMs = Math.max(0, nowMs - leadCreatedMs);

  // Fetch active agent config
  const agentRes = await query<{
    id: string;
    name: string;
    voice: string;
    system_prompt: string;
    project_name: string;
    company_name: string;
  }>(
    "SELECT id, name, voice, system_prompt, project_name, company_name FROM agents WHERE tenant_id = $1 ORDER BY created_at ASC LIMIT 1",
    [tenantId]
  );

  const agent = agentRes.rows[0];
  if (!agent) {
    throw new Error(`[Dialer Worker] No active voice agent found for tenant ${tenantId}`);
  }

  const call = await withTransaction(async (client) => {
    // Increment lead attempts when dial is ACTUALLY started
    await client.query(
      "UPDATE leads SET status = 'calling', attempts = attempts + 1 WHERE id = $1",
      [leadId]
    );

    // Create call record with initial status 'queued'
    const cRes = await client.query<{ id: string }>(
      `INSERT INTO calls (tenant_id, lead_id, agent_id, status, started_at, training_concept, training_welcome, training_agent_name)
       VALUES ($1, $2, $3, 'queued', NOW(), $4, $5, $6)
       RETURNING id`,
      [
        tenantId,
        leadId,
        agent.id,
        job.data.trainingConcept || null,
        job.data.trainingWelcome || null,
        job.data.trainingAgentName || null,
      ]
    );
    const callId = cRes.rows[0].id;

    // Log dial_initiated with speed-to-lead metric
    const eventPayload = {
      ...gateResult.details,
      lead_created_at: lead.created_at,
      dial_initiated_at: new Date(nowMs).toISOString(),
      speed_to_lead_seconds: Number(speedToLeadSeconds.toFixed(2)),
      speed_to_lead_ms: speedToLeadMs,
    };

    await client.query(
      `INSERT INTO call_events (call_id, type, payload_json)
       VALUES ($1, 'dial_initiated', $2)`,
      [callId, JSON.stringify(eventPayload)]
    );

    return { id: callId };
  });

  // 5. Trigger Telephony Provider (call row already exists, R6.2)
  await dispatchOutboundCall({ provider, callId: call.id, lead, agent });
}

export function createDialerWorker(): Worker<DialJobData> {
  const worker = new Worker<DialJobData>(DIAL_QUEUE_NAME, (job) => processDialJob(job), {
    connection: getRedisConnectionOptions(),
    concurrency: 5,
  });

  // Schedule repeatable stuck-call sweeper job (every 60 seconds)
  dialQueue
    .upsertJobScheduler(
      "stuck-call-sweeper",
      { every: 60000 },
      {
        name: "sweep-stuck-calls",
        data: { leadId: "system", tenantId: "system" },
        opts: {
          removeOnComplete: true,
          removeOnFail: true,
        },
      }
    )
    .catch((err) => {
      console.warn("[Dialer Worker] Could not schedule repeatable sweeper:", err.message);
    });

  worker.on("completed", (job) => {
    if (job.name !== "sweep-stuck-calls") {
      console.log(`[Dialer Worker] Job ${job.id} (Lead ${job.data.leadId}) processed successfully.`);
    }
  });

  worker.on("failed", (job, err) => {
    console.error(`[Dialer Worker] Job ${job?.id} failed:`, err);
  });

  return worker;
}

// Standalone execution
if (process.argv[1]?.endsWith("worker.ts") || process.argv[1]?.endsWith("worker.js")) {
  process.on("SIGHUP", () => {
    console.log("[Dialer Worker] Received SIGHUP (ignored)");
  });
  try {
    const provider = getTelephonyProvider();
    console.log(`[Dialer Worker] Telephony provider: ${provider.name}`);
  } catch (err: any) {
    if (err instanceof ProviderConfigError) {
      console.error(`[Dialer Worker] Refusing to start: ${err.message}`);
      process.exit(1);
    }
    throw err;
  }
  console.log("[Dialer Worker] Starting standalone BullMQ dialer worker with stuck-call sweeper...");
  createDialerWorker();
}
