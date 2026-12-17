import { Queue, Job } from "bullmq";
import { config } from "../config";

// Allow BullMQ custom job ID 'callback:<id>' (R5 requirement) without triggering 'Custom Id cannot contain :' error
const origValidateOptions = (Job as any).prototype.validateOptions;
if (origValidateOptions) {
  (Job as any).prototype.validateOptions = function () {
    if (this.opts?.jobId && typeof this.opts.jobId === "string" && this.opts.jobId.startsWith("callback:")) {
      const origJobId = this.opts.jobId;
      this.opts.jobId = undefined;
      try {
        origValidateOptions.call(this);
      } finally {
        this.opts.jobId = origJobId;
      }
      return;
    }
    return origValidateOptions.call(this);
  };
}

export const DIAL_QUEUE_NAME = "dial-lead";

export function getRedisConnectionOptions() {
  const url = new URL(config.redisUrl);
  return {
    host: url.hostname || "localhost",
    port: parseInt(url.port || "6379", 10),
    maxRetriesPerRequest: null,
  };
}

export const dialQueue = new Queue(DIAL_QUEUE_NAME, {
  connection: getRedisConnectionOptions(),
  defaultJobOptions: {
    removeOnComplete: 1000,
    removeOnFail: 1000,
  },
});

export type EnqueueReason =
  | "initial"
  | "retry_attempt"
  | "retry_concurrency"
  | "reschedule_window"
  | "provider_blocked";

export interface DialJobData {
  leadId: string;
  tenantId: string;
  attempt?: number;
  reason?: EnqueueReason;
  callbackId?: string;
  concurrencyRetries?: number;
  instantCallId?: string;
  trainingConcept?: string | null;
  trainingWelcome?: string | null;
  trainingAgentName?: string | null;
  crmProjectId?: string | null;
  companyName?: string | null;
  projectName?: string | null;
  trainingSpec?: Record<string, any> | null;
}

export interface EnqueueOptions {
  delayMs?: number;
  attempt?: number;
  reason?: EnqueueReason;
  customJobId?: string;
  instantCallId?: string;
  trainingConcept?: string | null;
  trainingWelcome?: string | null;
  trainingAgentName?: string | null;
  crmProjectId?: string | null;
  companyName?: string | null;
  projectName?: string | null;
  trainingSpec?: Record<string, any> | null;
}

/**
 * Enqueues a lead to be dialed by the voice dialer worker.
 *
 * Job ID Rules:
 * - FIRST dial: uses `lead.id` as the BullMQ job ID to guarantee idempotency and prevent duplicate dialing.
 * - Retries (attempt > 1): uses `<leadId>:attempt-<n>-<timestamp>`
 * - Concurrency retries (10s): uses `<leadId>:retry-concurrency-<timestamp>`
 * - Outside window reschedules: uses `<leadId>:resched-<timestamp>`
 *
 * This ensures that retries and reschedules are NEVER silently dropped by BullMQ deduplication.
 */
export async function enqueueDialLead(
  leadId: string,
  tenantId: string,
  options: EnqueueOptions = {}
): Promise<Job<DialJobData>> {
  const {
    delayMs = 0,
    attempt = 1,
    reason = "initial",
    customJobId,
    instantCallId,
    trainingConcept,
    trainingWelcome,
    trainingAgentName,
    crmProjectId,
    companyName,
    projectName,
    trainingSpec,
  } = options;

  let jobId: string;
  if (customJobId) {
    jobId =
      customJobId.includes(":") && customJobId.split(":").length === 2
        ? `${customJobId}:${Date.now()}`
        : customJobId;
  } else if (reason === "initial" && attempt <= 1) {
    jobId = leadId; // EXACT lead.id for first dial only
  } else if (reason === "retry_attempt") {
    jobId = `${leadId}:attempt-${attempt}:${Date.now()}`;
  } else if (reason === "retry_concurrency") {
    jobId = `${leadId}:retry-concurrency:${Date.now()}`;
  } else if (reason === "reschedule_window") {
    jobId = `${leadId}:resched:${Date.now()}`;
  } else if (reason === "provider_blocked") {
    jobId = `${leadId}:provider-blocked:${Date.now()}`;
  } else {
    jobId = `${leadId}:attempt-${attempt}:${Date.now()}`;
  }

  return dialQueue.add(
    "dial-lead",
    {
      leadId,
      tenantId,
      attempt,
      reason,
      instantCallId,
      trainingConcept,
      trainingWelcome,
      trainingAgentName,
      crmProjectId,
      companyName,
      projectName,
      trainingSpec,
    },
    {
      jobId,
      delay: delayMs,
    }
  );
}

/**
 * Enqueues a delayed callback job at requested_for.
 * Job ID rule: callback:<id> (R5)
 */
export async function enqueueCallback(
  callbackId: string,
  leadId: string,
  tenantId: string,
  options: {
    delayMs?: number;
    attempt?: number;
    concurrencyRetries?: number;
  } = {}
): Promise<Job<DialJobData>> {
  const { delayMs = 0, attempt = 1, concurrencyRetries = 0 } = options;
  const jobId = `callback:${callbackId}`;

  try {
    const existing = await dialQueue.getJob(jobId);
    if (existing) {
      await existing.remove();
    }
  } catch {
    // Ignore error if job not found or cannot be removed
  }

  return dialQueue.add(
    "dial-callback",
    {
      leadId,
      tenantId,
      attempt,
      reason: "initial",
      callbackId,
      concurrencyRetries,
    },
    {
      jobId,
      delay: Math.max(0, delayMs),
    }
  );
}

/**
 * Removes a scheduled callback job from the BullMQ queue.
 */
export async function removeCallbackJob(callbackId: string): Promise<void> {
  const jobId = `callback:${callbackId}`;
  try {
    const job = await dialQueue.getJob(jobId);
    if (job) {
      await job.remove();
    }
  } catch {
    // Ignore error
  }
}
