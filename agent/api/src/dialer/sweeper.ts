import { query, withTransaction } from "../db/index";
import { TelephonyProvider } from "../telephony/provider.interface";
import { processTelephonyStatus } from "../services/telephonyStatusService";

export interface SweeperThresholds {
  queuedOrRingingSeconds?: number; // default: 120 (2 minutes)
  answeredSeconds?: number; // default: 900 (15 minutes)
  scheduledSeconds?: number; // default: 86400 (24 hours; preserves overnight schedules)
}

export interface SweptCall {
  id: string;
  lead_id: string;
  previous_status: string;
  created_at: string;
  answered_at: string | null;
}

export interface SweeperResult {
  sweptCount: number;
  sweptCalls: SweptCall[];
}

/**
 * Sweeps stuck/stale calls:
 * - 'queued' or 'ringing' for > 2 minutes (120s)
 * - 'answered' for > 15 minutes (900s)
 *
 * Marks them as status = 'failed' with outcome = 'stale', logs to call_events,
 * and sets associated lead status back to 'pending' (or 'exhausted' if attempts >= 3).
 */
export async function sweepStuckCalls(
  thresholds: SweeperThresholds = {}
): Promise<SweeperResult> {
  const queuedRingingSec = thresholds.queuedOrRingingSeconds ?? 120;
  const answeredSec = thresholds.answeredSeconds ?? 900;
  const scheduledSec = thresholds.scheduledSeconds ?? 86400;

  // Find stuck calls
  const stuckRes = await query<SweptCall>(
    `
    SELECT id, lead_id, status AS previous_status, created_at, answered_at
    FROM calls
    WHERE
      (status IN ('queued', 'ringing', 'unknown') AND created_at < NOW() - ($1 || ' seconds')::INTERVAL)
      OR
      (status = 'answered' AND COALESCE(answered_at, created_at) < NOW() - ($2 || ' seconds')::INTERVAL)
      OR
      (status = 'scheduled' AND created_at < NOW() - ($3 || ' seconds')::INTERVAL)
    ORDER BY created_at ASC
    `,
    [queuedRingingSec, answeredSec, scheduledSec]
  );

  const sweptCalls: SweptCall[] = [];

  for (const call of stuckRes.rows) {
    await withTransaction(async (client) => {
      // 1. Mark call as failed with outcome 'stale'
      await client.query(
        `
        UPDATE calls
        SET status = 'failed', outcome = 'stale', ended_at = NOW()
        WHERE id = $1
        `,
        [call.id]
      );

      // 2. Log event to call_events
      await client.query(
        `
        INSERT INTO call_events (call_id, type, payload_json)
        VALUES ($1, 'call_stale_swept', $2)
        `,
        [
          call.id,
          JSON.stringify({
            previous_status: call.previous_status,
            reason: "stale",
            threshold_seconds:
              call.previous_status === "answered"
                ? answeredSec
                : call.previous_status === "scheduled"
                  ? scheduledSec
                  : queuedRingingSec,
            created_at: call.created_at,
            answered_at: call.answered_at,
          }),
        ]
      );

      // 3. Reset associated lead status from 'calling' to 'pending' or 'exhausted'
      await client.query(
        `
        UPDATE leads
        SET status = CASE WHEN attempts >= 3 THEN 'exhausted' ELSE 'pending' END
        WHERE id = $1 AND status = 'calling'
        `,
        [call.lead_id]
      );
    });

    sweptCalls.push(call);
  }

  if (sweptCalls.length > 0) {
    console.log(`[Sweeper] Swept ${sweptCalls.length} stuck call(s) marked as failed/stale.`);
  }

  return {
    sweptCount: sweptCalls.length,
    sweptCalls,
  };
}

export const DEFAULT_NO_START_TIMEOUT_SECONDS = 90;

export interface ReconcileResult {
  reconciledFromProvider: string[];
  failedNoStart: string[];
}

/**
 * Reconciles outbound stream calls whose stream never started (R6.5, R6.8):
 * - selects outbound calls placed through the provider (or whose API request timed out) that are
 *   still queued/ringing/unknown/answered with no 'stream_started' event after
 *   STREAM_NO_START_TIMEOUT_SECONDS (default 90);
 * - a terminal status that already arrived by callback is never touched (not selected);
 * - if the provider Call Sid is known, reads Call Details (read-only) and applies a terminal status;
 * - if nothing is known, marks the call failed with outcome 'no_start_no_callback'.
 */
export async function reconcileOutboundCalls(
  opts: { provider?: TelephonyProvider | null; noStartTimeoutSeconds?: number } = {}
): Promise<ReconcileResult> {
  const timeoutSec =
    opts.noStartTimeoutSeconds ??
    parseInt(process.env.STREAM_NO_START_TIMEOUT_SECONDS || String(DEFAULT_NO_START_TIMEOUT_SECONDS), 10);

  const res = await query<{ id: string; lead_id: string; provider_call_id: string | null; status: string }>(
    `
    SELECT c.id, c.lead_id, c.provider_call_id, c.status
    FROM calls c
    WHERE c.direction = 'outbound'
      AND c.status IN ('queued', 'ringing', 'unknown', 'answered')
      AND COALESCE(c.started_at, c.created_at) < NOW() - ($1 || ' seconds')::INTERVAL
      AND EXISTS (
        SELECT 1 FROM call_events e
        WHERE e.call_id = c.id AND e.type IN ('vobiz_dial_initiated', 'provider_request_timeout')
      )
      AND NOT EXISTS (
        SELECT 1 FROM call_events e WHERE e.call_id = c.id AND e.type = 'stream_started'
      )
    ORDER BY c.created_at ASC
    `,
    [timeoutSec]
  );

  const result: ReconcileResult = { reconciledFromProvider: [], failedNoStart: [] };

  for (const call of res.rows) {
    if (call.provider_call_id && opts.provider?.getCallDetails) {
      const details = await opts.provider.getCallDetails(call.provider_call_id);
      if (details) {
        const status = details.status.toLowerCase();
        if (status === "in-progress" || status === "queued" || status === "ringing") {
          continue; // still live; the terminal callback or a later sweep will settle it
        }
        const applied = await processTelephonyStatus({
          CallSid: call.provider_call_id,
          CustomField: call.id,
          Status: status,
          ConversationDuration: details.durationSeconds,
        });
        if (applied.httpStatus === 200) {
          await query(
            `INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'call_reconciled', $2)`,
            [call.id, JSON.stringify({ source: "call_details", status })]
          );
          result.reconciledFromProvider.push(call.id);
          continue;
        }
      }
    }

    await withTransaction(async (client) => {
      const upd = await client.query(
        `UPDATE calls SET status = 'failed', outcome = 'no_start_no_callback', ended_at = NOW()
         WHERE id = $1 AND status IN ('queued', 'ringing', 'unknown', 'answered')`,
        [call.id]
      );
      if (upd.rowCount === 0) return;
      await client.query(
        `INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'call_reconciled', $2)`,
        [
          call.id,
          JSON.stringify({ source: "no_start_timeout", previous_status: call.status, timeout_seconds: timeoutSec }),
        ]
      );
      await client.query(
        `UPDATE leads SET status = CASE WHEN attempts >= 3 THEN 'exhausted' ELSE 'pending' END
         WHERE id = $1 AND status = 'calling'`,
        [call.lead_id]
      );
    });
    result.failedNoStart.push(call.id);
  }

  if (result.reconciledFromProvider.length || result.failedNoStart.length) {
    console.log(
      `[Reconciler] from provider: ${result.reconciledFromProvider.length}, no_start_no_callback: ${result.failedNoStart.length}`
    );
  }
  return result;
}
