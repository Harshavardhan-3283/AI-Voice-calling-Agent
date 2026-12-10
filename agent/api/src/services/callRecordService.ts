import fs from "fs";
import path from "path";
import { config } from "../config";
import { query } from "../db/index";

/**
 * Live transcript turns, call recordings and the CRM call detail (GET /service/calls/:id).
 * Recording paths are stored relative to RECORDINGS_DIR and never leave this module as absolute paths.
 */

export interface TranscriptTurnInput {
  seq: number;
  speaker: "agent" | "customer";
  text: string;
  started_ms?: number | null;
  ended_ms?: number | null;
  interrupted?: boolean;
}

export interface RecordingInput {
  path: string | null;
  format: string | null;
  duration_ms: number | null;
  size_bytes: number | null;
  channels: number | null;
  notice_played: boolean;
}

/** Statuses after which the call cannot change any more. */
export const FINAL_STATUSES = ["completed", "failed", "busy", "no-answer", "canceled", "blocked"];
/** A completed, answered call is final once the voice session flushed its transcript (or after this delay). */
const FINALIZE_GRACE_MS = 30_000;

export async function saveTranscriptTurns(callId: string, turns: TranscriptTurnInput[]): Promise<number> {
  let inserted = 0;
  for (const t of turns) {
    const res = await query(
      `INSERT INTO call_transcript_turns (call_id, seq, speaker, text, started_ms, ended_ms, interrupted)
       VALUES ($1, $2, $3, $4, $5, $6, $7)
       ON CONFLICT (call_id, seq) DO NOTHING`,
      [callId, t.seq, t.speaker, t.text, t.started_ms ?? null, t.ended_ms ?? null, Boolean(t.interrupted)]
    );
    inserted += res.rowCount || 0;
  }
  return inserted;
}

/** Deletes recording files for CRM calls, then the call rows can cascade their metadata. */
export async function deleteRecordingsForCrmCalls(tenantId: string, crmCallIds: string[]): Promise<number> {
  if (!crmCallIds.length) return 0;
  const res = await query<{ path: string | null }>(
    `SELECT r.path FROM call_recordings r
     JOIN calls c ON c.id = r.call_id
     WHERE c.tenant_id = $1 AND c.crm_call_id = ANY($2::text[])`,
    [tenantId, crmCallIds]
  );
  let removed = 0;
  for (const row of res.rows) {
    const full = resolveRecordingPath(row.path);
    if (!full) continue;
    try {
      fs.unlinkSync(full);
      removed += 1;
    } catch (err) {
      const code = (err as NodeJS.ErrnoException).code;
      if (code !== "ENOENT") throw err;
    }
  }
  await query(
    `UPDATE callbacks SET status = 'cancelled', reason = 'project_deleted'
     WHERE call_id IN (
       SELECT id FROM calls WHERE tenant_id = $1 AND crm_call_id = ANY($2::text[])
     ) AND status = 'scheduled'`,
    [tenantId, crmCallIds]
  );
  return removed;
}

/** Resolves a stored relative path inside RECORDINGS_DIR; null when it would escape the folder. */
export function resolveRecordingPath(relative: string | null | undefined): string | null {
  if (!relative) return null;
  const root = path.resolve(config.recordingsDir);
  const full = path.resolve(root, relative);
  if (full !== root && full.startsWith(root + path.sep)) return full;
  return null;
}

export async function saveCallRecording(callId: string, rec: RecordingInput): Promise<void> {
  const safePath = rec.path && resolveRecordingPath(rec.path) ? rec.path : null;
  await query(
    `INSERT INTO call_recordings (call_id, path, format, duration_ms, size_bytes, channels, notice_played)
     VALUES ($1, $2, $3, $4, $5, $6, $7)
     ON CONFLICT (call_id) DO UPDATE SET path = EXCLUDED.path, format = EXCLUDED.format,
       duration_ms = EXCLUDED.duration_ms, size_bytes = EXCLUDED.size_bytes, channels = EXCLUDED.channels,
       notice_played = EXCLUDED.notice_played`,
    [callId, safePath, rec.format, rec.duration_ms, rec.size_bytes, rec.channels, rec.notice_played]
  );
}

export interface PlayableRecording {
  fullPath: string;
  size: number;
  contentType: string;
}

/** The recording file of a call of this tenant, or null (none, deleted, or missing). */
export async function getPlayableRecording(tenantId: string, callId: string): Promise<PlayableRecording | null> {
  const res = await query<{ path: string | null; format: string | null }>(
    `SELECT r.path, r.format FROM call_recordings r JOIN calls c ON c.id = r.call_id
     WHERE r.call_id = $1 AND c.tenant_id = $2 AND r.deleted_at IS NULL`,
    [callId, tenantId]
  );
  const row = res.rows[0];
  const fullPath = resolveRecordingPath(row?.path);
  if (!row || !fullPath) return null;
  try {
    const st = await fs.promises.stat(fullPath);
    if (!st.isFile()) return null;
    return { fullPath, size: st.size, contentType: row.format === "mp3" ? "audio/mpeg" : "audio/wav" };
  } catch {
    return null;
  }
}

/** Parses a single 'bytes=' range. Returns null for no/unsupported header, 'invalid' when unsatisfiable. */
export function parseRange(header: string | undefined, size: number): { start: number; end: number } | "invalid" | null {
  if (!header) return null;
  const m = /^bytes=(\d*)-(\d*)$/.exec(header.trim());
  if (!m || (m[1] === "" && m[2] === "")) return null;
  let start: number;
  let end: number;
  if (m[1] === "") {
    const suffix = parseInt(m[2], 10);
    if (suffix === 0) return "invalid";
    start = Math.max(0, size - suffix);
    end = size - 1;
  } else {
    start = parseInt(m[1], 10);
    end = m[2] === "" ? size - 1 : Math.min(parseInt(m[2], 10), size - 1);
  }
  if (start >= size || start > end) return "invalid";
  return { start, end };
}

/** Deletes recording files older than RECORDING_RETENTION_DAYS and marks their rows deleted. */
export async function cleanupExpiredRecordings(now: Date = new Date()): Promise<{ files: number; rows: number }> {
  const cutoffMs = now.getTime() - config.recordingRetentionDays * 24 * 60 * 60 * 1000;
  let files = 0;
  const dir = config.recordingsDir;
  let entries: string[] = [];
  try {
    entries = await fs.promises.readdir(dir);
  } catch {
    entries = [];
  }
  for (const name of entries) {
    const full = path.join(dir, name);
    try {
      const st = await fs.promises.stat(full);
      if (st.isFile() && st.mtimeMs < cutoffMs) {
        await fs.promises.unlink(full);
        files += 1;
      }
    } catch {
      // already gone
    }
  }
  const res = await query(
    "UPDATE call_recordings SET deleted_at = NOW() WHERE deleted_at IS NULL AND created_at < $1",
    [new Date(cutoffMs).toISOString()]
  );
  return { files, rows: res.rowCount || 0 };
}

let retentionTimer: NodeJS.Timeout | null = null;

/** Runs the retention cleanup now and every 24 hours (API start). */
export function startRecordingRetention(): void {
  const run = () =>
    cleanupExpiredRecordings()
      .then((r) => {
        if (r.files || r.rows) console.log(`[Recordings] retention cleanup: ${r.files} files, ${r.rows} rows`);
      })
      .catch((err) => console.warn(`[Recordings] retention cleanup failed: ${err?.message || err}`));
  void run();
  if (!retentionTimer) {
    retentionTimer = setInterval(run, 24 * 60 * 60 * 1000);
    retentionTimer.unref();
  }
}

function num(v: unknown): number {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
}

/** Call detail for the CRM: status, timing, outcome, costs, lead score/summary, booking, turns, recording. */
export async function getServiceCallDetail(tenantId: string, callId: string, afterSeq = 0): Promise<any | null> {
  const callRes = await query<any>(
    `SELECT c.id, c.crm_call_id, c.status, c.direction, c.source, c.outcome, c.duration_seconds,
            c.created_at, c.started_at, c.answered_at, c.ended_at,
            c.cost_stt, c.cost_llm, c.cost_tts, c.cost_telephony,
            l.crm_lead_id, l.score, l.score_reasons, l.last_summary, l.profile
     FROM calls c JOIN leads l ON l.id = c.lead_id
     WHERE c.id = $1 AND c.tenant_id = $2`,
    [callId, tenantId]
  );
  const c = callRes.rows[0];
  if (!c) return null;

  const [turnsRes, eventsRes, recRes] = await Promise.all([
    query<any>(
      `SELECT seq, speaker, text, started_ms, ended_ms, interrupted FROM call_transcript_turns
       WHERE call_id = $1 AND seq > $2 ORDER BY seq ASC`,
      [callId, afterSeq]
    ),
    query<{ type: string; payload_json: any; created_at: string }>(
      `SELECT type, payload_json, created_at FROM call_events
       WHERE call_id = $1 AND type IN ('site_visit_booked', 'site_visit_updated', 'callback_requested',
                                       'dnc_requested', 'session_finalized', 'recording_notice_played',
                                       'whatsapp_requested')
       ORDER BY created_at ASC`,
      [callId]
    ),
    query<any>(
      `SELECT format, duration_ms, size_bytes, channels, notice_played, created_at, deleted_at, path
       FROM call_recordings WHERE call_id = $1`,
      [callId]
    ),
  ]);

  const events = eventsRes.rows;
  const lastOf = (...types: string[]) => [...events].reverse().find((e) => types.includes(e.type));
  const booking = lastOf("site_visit_booked", "site_visit_updated");
  const callback = lastOf("callback_requested");
  const sessionFinalized = events.some((e) => e.type === "session_finalized");
  const whatsappRequests: string[] = Array.from(
    new Set(
      events
        .filter((e) => e.type === "whatsapp_requested" && e.payload_json?.item)
        .map((e) => String(e.payload_json.item).toLowerCase().trim())
        .map((item) =>
          item === "address" || item === "directions" || item === "map" || item === "maps"
            ? "location"
            : item === "enquiry" || item === "inquiry" || item === "info" || item === "information"
              ? "details"
              : item
        )
        .filter((item) =>
          [
            "brochure",
            "location",
            "location_pin",
            "details",
            "packages",
            "package_details",
            "syllabus",
            "quotation",
            "kyc_link",
            "order_confirmation",
          ].includes(item)
        )
    )
  );

  const endedMs = c.ended_at ? new Date(c.ended_at).getTime() : 0;
  const isFinalStatus = FINAL_STATUSES.includes(c.status);
  const final =
    isFinalStatus &&
    (c.status !== "completed" || !c.answered_at || sessionFinalized || (endedMs > 0 && Date.now() - endedMs > FINALIZE_GRACE_MS));

  const rec = recRes.rows[0];
  const recordingAvailable = Boolean(rec && !rec.deleted_at && resolveRecordingPath(rec.path));
  const costs = {
    stt: num(c.cost_stt),
    llm: num(c.cost_llm),
    tts: num(c.cost_tts),
    telephony: c.cost_telephony === null ? null : num(c.cost_telephony),
  };
  const turns = turnsRes.rows.map((t) => ({
    seq: t.seq,
    speaker: t.speaker,
    text: t.text,
    started_ms: t.started_ms,
    ended_ms: t.ended_ms,
    interrupted: t.interrupted,
  }));

  return {
    voice_call_id: c.id,
    crm_call_id: c.crm_call_id,
    crm_lead_id: c.crm_lead_id,
    status: c.status,
    final,
    direction: c.direction,
    source: c.source,
    outcome: c.outcome,
    duration_seconds: c.duration_seconds ?? 0,
    created_at: c.created_at,
    started_at: c.started_at,
    answered_at: c.answered_at,
    ended_at: c.ended_at,
    cost: {
      currency: "INR",
      ...costs,
      total: Number((costs.stt + costs.llm + costs.tts + (costs.telephony ?? 0)).toFixed(4)),
    },
    lead: {
      score: c.score,
      score_reasons: c.score_reasons || [],
      summary: c.last_summary,
      profile: c.profile || {},
    },
    booking: booking ? { ...(booking.payload_json || {}), booked_at: booking.created_at } : null,
    callback: callback ? { ...(callback.payload_json || {}), requested_at: callback.created_at } : null,
    whatsapp_requests: whatsappRequests,
    dnc_requested: events.some((e) => e.type === "dnc_requested") || (c.outcome || "").toLowerCase().includes("dnc"),
    transcript: {
      after_seq: afterSeq,
      last_seq: turns.length ? turns[turns.length - 1].seq : afterSeq,
      turns,
    },
    recording: rec
      ? {
          available: recordingAvailable,
          format: rec.format,
          duration_ms: rec.duration_ms,
          size_bytes: rec.size_bytes === null ? null : Number(rec.size_bytes),
          channels: rec.channels,
          notice_played: rec.notice_played,
          created_at: rec.created_at,
          deleted: Boolean(rec.deleted_at),
        }
      : null,
  };
}
