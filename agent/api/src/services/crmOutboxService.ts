import crypto from "crypto";
import { query } from "../db/index";

export interface CrmOutboxRecord {
  id: string;
  crm_org_id: string;
  tenant_id: string;
  event_type: string;
  payload: any;
  status: "pending" | "delivered" | "dead";
  attempts: number;
  max_attempts: number;
  next_attempt_at: string;
  delivered_at?: string;
  dead_at?: string;
  last_error?: string;
  created_at: string;
}

const BACKOFF_SECONDS = [5, 30, 120, 600, 3600];

/**
 * Enqueue an outbound CRM event into the outbox table.
 */
export async function enqueueCrmEvent(
  tenantId: string,
  crmOrgId: string,
  eventType: string,
  payload: any
): Promise<string> {
  const res = await query<{ id: string }>(
    `
    INSERT INTO crm_events_outbox (tenant_id, crm_org_id, event_type, payload)
    VALUES ($1, $2, $3, $4)
    RETURNING id
    `,
    [tenantId, crmOrgId, eventType, JSON.stringify(payload)]
  );
  return res.rows[0].id;
}

/**
 * Delivers pending CRM events with HMAC signature and exponential backoff.
 */
export async function deliverPendingCrmEvents(limit: number = 20): Promise<{ delivered: number; failed: number }> {
  const pending = await query<CrmOutboxRecord>(
    `
    SELECT id, crm_org_id, tenant_id, event_type, payload, attempts, max_attempts
    FROM crm_events_outbox
    WHERE status = 'pending' AND next_attempt_at <= NOW() AND attempts < max_attempts
    ORDER BY created_at ASC
    LIMIT $1
    `,
    [limit]
  );

  let deliveredCount = 0;
  let failedCount = 0;

  const crmBaseUrl = process.env.CRM_BACKEND_URL || "http://127.0.0.1:8000";
  const secret = (process.env.VOICE_WEBHOOK_SECRET || process.env.VOICE_SERVICE_KEY || "").trim();

  if (!secret && pending.rows.length > 0) {
    console.error("[CRM Outbox] Missing VOICE_WEBHOOK_SECRET / VOICE_SERVICE_KEY; cannot deliver signed webhooks.");
  }

  for (const row of pending.rows) {
    if (!secret) {
      await _handleDeliveryFailure(row, "VOICE_WEBHOOK_SECRET or VOICE_SERVICE_KEY is not configured");
      failedCount++;
      continue;
    }
    const eventBody = {
      type: row.event_type,
      payload: row.payload,
    };
    const rawBody = JSON.stringify(eventBody);
    const timestamp = Math.floor(Date.now() / 1000);
    const signature = crypto
      .createHmac("sha256", secret)
      .update(`${timestamp}.${rawBody}`)
      .digest("hex");

    try {
      const response = await fetch(`${crmBaseUrl}/api/v1/voice/events`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Voice-Event-Id": row.id,
          "X-Voice-Timestamp": String(timestamp),
          "X-Voice-Signature": signature,
        },
        body: rawBody,
      });

      if (response.ok) {
        await query(
          `UPDATE crm_events_outbox SET status = 'delivered', delivered_at = NOW() WHERE id = $1`,
          [row.id]
        );
        deliveredCount++;
      } else {
        const errorText = await response.text();
        await _handleDeliveryFailure(row, `HTTP ${response.status}: ${errorText.slice(0, 300)}`);
        failedCount++;
      }
    } catch (err: any) {
      await _handleDeliveryFailure(row, err?.message || "Network delivery error");
      failedCount++;
    }
  }

  return { delivered: deliveredCount, failed: failedCount };
}

async function _handleDeliveryFailure(row: CrmOutboxRecord, errorMsg: string): Promise<void> {
  const newAttempts = row.attempts + 1;
  const isDead = newAttempts >= row.max_attempts;

  if (isDead) {
    await query(
      `
      UPDATE crm_events_outbox
      SET status = 'dead', dead_at = NOW(), attempts = $2, last_error = $3
      WHERE id = $1
      `,
      [row.id, newAttempts, errorMsg]
    );
    console.warn(`[crm-outbox] Event ${row.id} marked DEAD after ${newAttempts} attempts: ${errorMsg}`);
  } else {
    const delaySec = BACKOFF_SECONDS[row.attempts] || 3600;
    await query(
      `
      UPDATE crm_events_outbox
      SET attempts = $2,
          next_attempt_at = NOW() + ($3 || ' seconds')::interval,
          last_error = $4
      WHERE id = $1
      `,
      [row.id, newAttempts, delaySec, errorMsg]
    );
  }
}
