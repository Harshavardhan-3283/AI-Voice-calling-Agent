/**
 * CRM service API (/service) - Prompt 26 R2, R3, R4:
 * authentication, validation, every blocked reason (no provider request), idempotency on crm_call_id,
 * the 120 s duplicate window, tenant isolation, live transcript turns, recording Range responses,
 * retention cleanup, no automatic redial for instant calls, and the service key never echoed.
 */
import { describe, it, expect, beforeAll, afterAll, beforeEach, vi } from "vitest";
import request from "supertest";
import fs from "fs";
import os from "os";
import path from "path";
import app from "../app";
import { query, pool } from "../db/index";
import { redis } from "../db/redis";
import { seed } from "../db/seed";
import { config } from "../config";
import { dialQueue } from "../dialer/queue";
import { setTelephonyProvider } from "../telephony/index";
import { StartOutboundCallParams, TelephonyProvider } from "../telephony/provider.interface";
import { addDncNumber } from "../services/dncService";
import { upsertTenantByRef } from "../services/tenantService";
import { linkCrmOrganization } from "../db/crmLinks";
import { cleanupExpiredRecordings } from "../services/callRecordService";
import { processTelephonyStatus } from "../services/telephonyStatusService";
import { normalizeInstantCallPhone, placeInstantCall } from "../services/instantCallService";

const KEY = "svc-test-key-9f8e7d6c5b4a3210";
const ORG_A = `crm_org_a_${Date.now()}`;
const ORG_B = `crm_org_b_${Date.now()}`;
const REF_B = `tenant_b_${Date.now()}`;

class RecordingProvider implements TelephonyProvider {
  public readonly name = "recording_fake";
  public calls: StartOutboundCallParams[] = [];
  async startOutboundCall(params: StartOutboundCallParams) {
    this.calls.push(params);
    return { providerCallId: `fake_${params.callId}` };
  }
  async hangup(): Promise<void> {}
}

const provider = new RecordingProvider();
let seq = 0;
function newPhone(allowlist = true): string {
  seq += 1;
  const phone = `+9197${String((Date.now() % 1_000_000) * 100 + seq).padStart(8, "0").slice(-8)}`;
  if (allowlist && !config.dialAllowlist.includes(phone)) config.dialAllowlist.push(phone);
  return phone;
}

function body(phone: string, extra: Record<string, any> = {}) {
  seq += 1;
  return {
    crm_call_id: `crm_call_${Date.now()}_${seq}`,
    crm_lead_id: `crm_lead_${Date.now()}_${seq}`,
    name: "రవి కుమార్",
    phone,
    project_name: "వెన్నెల హైట్స్",
    source: "Manual Dialer",
    consent: { given: true, text: "I confirm this person agreed to receive a call.", captured_by: "user_1" },
    ...extra,
  };
}

const svc = (r: request.Test, org = ORG_A) => r.set("X-Service-Key", KEY).set("X-Crm-Org-Id", org);
const settle = () =>
  query("UPDATE calls SET status = 'completed' WHERE status IN ('queued', 'ringing', 'answered', 'unknown')");

let tmpRecordings = "";
let tenantB = "";

describe("CRM service API /service", () => {
  beforeAll(async () => {
    await seed();
    await settle();
    config.voiceServiceKey = KEY;
    config.maxConcurrentCalls = 50;
    tmpRecordings = fs.mkdtempSync(path.join(os.tmpdir(), "recordings-test-"));
    config.recordingsDir = tmpRecordings;
    const b = await upsertTenantByRef(REF_B, "Tenant B", { company_name: "B Homes", project_name: "B Towers" });
    tenantB = b.tenant_id;
    await linkCrmOrganization(ORG_A, config.defaultTenantId);
    await linkCrmOrganization(ORG_B, tenantB);
    setTelephonyProvider(provider);
  });

  beforeEach(() => {
    config.callWindowStart = "00:00";
    config.callWindowEnd = "23:59";
  });

  afterAll(async () => {
    await query("DELETE FROM crm_links WHERE crm_org_id IN ($1, $2)", [ORG_A, ORG_B]);
    await query("DELETE FROM tenants WHERE external_ref = $1", [REF_B]);
    await settle();
    config.callWindowStart = "09:00";
    config.callWindowEnd = "21:00";
    fs.rmSync(tmpRecordings, { recursive: true, force: true });
    await dialQueue.close();
    await pool.end();
    redis.disconnect();
  });

  // ---------------------------------------------------------------- authentication
  it("refuses a bad key, an unknown organization and browsers with 403; 503 when not configured", async () => {
    const phone = newPhone();
    expect((await request(app).post("/service/instant-calls").send(body(phone))).status).toBe(403);
    const wrong = await request(app)
      .post("/service/instant-calls")
      .set("X-Service-Key", "wrong")
      .set("X-Crm-Org-Id", ORG_A)
      .send(body(phone));
    expect(wrong.status).toBe(403);
    expect((await svc(request(app).post("/service/instant-calls"), "crm_org_unknown").send(body(phone))).status).toBe(403);
    expect((await request(app).post("/service/instant-calls").set("X-Service-Key", KEY).send(body(phone))).status).toBe(403);
    const browser = await svc(request(app).post("/service/instant-calls")).set("Origin", "http://localhost:3000").send(body(phone));
    expect(browser.status).toBe(403);
    expect(browser.headers["access-control-allow-origin"]).toBeUndefined();
    config.voiceServiceKey = "";
    expect((await svc(request(app).get("/service/calls/00000000-0000-0000-0000-000000000000"))).status).toBe(503);
    config.voiceServiceKey = KEY;
    expect(provider.calls.length).toBe(0);
  });

  // ---------------------------------------------------------------- validation
  it("validates the Indian mobile number and requires consent", () => {
    expect(normalizeInstantCallPhone("9876543210")).toBe("+919876543210");
    expect(normalizeInstantCallPhone("+91 98765-43210")).toBe("+919876543210");
    for (const bad of ["5876543210", "987654321", "+1 2025550100", "09876543210", "919876543210x", ""]) {
      expect(normalizeInstantCallPhone(bad)).toBeNull();
    }
  });

  it("returns 422 no_consent and invalid_number, 400 for a malformed body, with no provider request", async () => {
    const before = provider.calls.length;
    const noConsent = await svc(request(app).post("/service/instant-calls")).send(
      body(newPhone(), { consent: { given: false, text: "x", captured_by: "u" } })
    );
    expect(noConsent.status).toBe(422);
    expect(noConsent.body).toEqual({ reason: "no_consent" });
    const badNumber = await svc(request(app).post("/service/instant-calls")).send(body("12345"));
    expect(badNumber.status).toBe(422);
    expect(badNumber.body).toEqual({ reason: "invalid_number" });
    const malformed = await svc(request(app).post("/service/instant-calls")).send({ phone: "9876543210" });
    expect(malformed.status).toBe(400);
    expect(provider.calls.length).toBe(before);
  });

  // ---------------------------------------------------------------- happy path + idempotency + duplicate
  it("places one call (202), logs consent, and is idempotent on crm_call_id", async () => {
    const phone = newPhone();
    const b = body(phone);
    const before = provider.calls.length;
    const t0 = Date.now();
    const r1 = await svc(request(app).post("/service/instant-calls")).send(b);
    expect(r1.status).toBe(202);
    expect(r1.body.status).toBe("queued");
    const callId = r1.body.voice_call_id;
    await vi.waitFor(() => expect(provider.calls.length).toBe(before + 1), { timeout: 2000 });
    expect(Date.now() - t0).toBeLessThan(2000); // click -> provider request at most 2 s
    expect(provider.calls[provider.calls.length - 1].callId).toBe(callId);

    const row = await query("SELECT source, crm_call_id, tenant_id FROM calls WHERE id = $1", [callId]);
    expect(row.rows[0]).toMatchObject({ source: "crm_instant", crm_call_id: b.crm_call_id, tenant_id: config.defaultTenantId });
    const lead = await query(
      "SELECT l.crm_lead_id, cl.source FROM calls c JOIN leads l ON l.id = c.lead_id JOIN consent_logs cl ON cl.lead_id = l.id WHERE c.id = $1",
      [callId]
    );
    expect(lead.rows[0]).toEqual({ crm_lead_id: b.crm_lead_id, source: "crm_instant" });

    const r2 = await svc(request(app).post("/service/instant-calls")).send(b);
    expect(r2.status).toBe(202);
    expect(r2.body.voice_call_id).toBe(callId);
    const sameCall = await query("SELECT COUNT(*)::int AS n FROM calls WHERE crm_call_id = $1", [b.crm_call_id]);
    expect(sameCall.rows[0].n).toBe(1);
    await new Promise((r) => setTimeout(r, 50));
    expect(provider.calls.length).toBe(before + 1);
  });

  it("places another Quick, Enquiry, or Bulk call to the same number right away", async () => {
    const phone = newPhone();
    for (const call_type of ["manual_entry", "form_submission", "bulk_call"] as const) {
      const first = await svc(request(app).post("/service/instant-calls")).send(
        body(phone, { call_type, source: call_type })
      );
      expect(first.status).toBe(202);
      const again = await svc(request(app).post("/service/instant-calls")).send(
        body(phone, { call_type, source: call_type })
      );
      expect(again.status).toBe(202);
      expect(again.body.voice_call_id).not.toBe(first.body.voice_call_id);
    }
  });

  it("returns the existing callback with reason 'duplicate' for the same phone within 120 s", async () => {
    const phone = newPhone();
    const first = await svc(request(app).post("/service/instant-calls")).send(
      body(phone, { call_type: "callback", source: "callback" })
    );
    expect(first.status).toBe(202);
    const before = provider.calls.length;
    const dup = await svc(request(app).post("/service/instant-calls")).send(
      body(phone, { call_type: "callback", source: "callback" })
    );
    expect(dup.status).toBe(409);
    expect(dup.body).toMatchObject({ reason: "duplicate", voice_call_id: first.body.voice_call_id });
    expect(provider.calls.length).toBe(before);

    await query("UPDATE calls SET created_at = NOW() - INTERVAL '121 seconds', status = 'completed' WHERE id = $1", [
      first.body.voice_call_id,
    ]);
    const later = await svc(request(app).post("/service/instant-calls")).send(
      body(phone, { call_type: "callback", source: "callback" })
    );
    expect(later.status).toBe(202);
    expect(later.body.voice_call_id).not.toBe(first.body.voice_call_id);
  });

  it("places two calls for different phones within 5 s (9.15)", async () => {
    const [a, b] = await Promise.all([
      svc(request(app).post("/service/instant-calls")).send(body(newPhone())),
      svc(request(app).post("/service/instant-calls")).send(body(newPhone())),
    ]);
    expect([a.status, b.status]).toEqual([202, 202]);
    expect(a.body.voice_call_id).not.toBe(b.body.voice_call_id);
  });

  // ---------------------------------------------------------------- blocked reasons
  it("blocks DNC, not allowlisted, outside hours and full concurrency with no provider request", async () => {
    const before = provider.calls.length;

    const dncPhone = newPhone();
    await addDncNumber(config.defaultTenantId, dncPhone, "test");
    const dncBody = body(dncPhone);
    const dnc = await svc(request(app).post("/service/instant-calls")).send(dncBody);
    expect(dnc.status).toBe(422);
    expect(dnc.body.reason).toBe("dnc");

    const notAllowed = await svc(request(app).post("/service/instant-calls")).send(body(newPhone(false)));
    expect(notAllowed.status).toBe(422);
    expect(notAllowed.body.reason).toBe("not_allowlisted");

    // a window that does not contain the current time
    const nowIst = new Date(Date.now() + 330 * 60_000);
    const h = nowIst.getUTCHours();
    config.callWindowStart = `${String((h + 2) % 24).padStart(2, "0")}:00`;
    config.callWindowEnd = `${String((h + 3) % 24).padStart(2, "0")}:00`;
    const hours = await svc(request(app).post("/service/instant-calls")).send(body(newPhone()));
    expect(hours.status).toBe(422);
    expect(hours.body.reason).toBe("outside_calling_hours");
    config.callWindowStart = "00:00";
    config.callWindowEnd = "23:59";

    const active = await query<{ n: number }>(
      "SELECT COUNT(*)::int AS n FROM calls WHERE tenant_id = $1 AND status IN ('queued', 'ringing', 'answered', 'unknown')",
      [config.defaultTenantId]
    );
    const cap = config.maxConcurrentCalls;
    config.maxConcurrentCalls = active.rows[0].n;
    const full = await svc(request(app).post("/service/instant-calls")).send(body(newPhone()));
    config.maxConcurrentCalls = cap;
    expect(full.status).toBe(422);
    expect(full.body.reason).toBe("concurrency_full");

    await new Promise((r) => setTimeout(r, 50));
    expect(provider.calls.length).toBe(before);

    // a repeat of a blocked crm_call_id returns the same reason (idempotent)
    const again = await svc(request(app).post("/service/instant-calls")).send(dncBody);
    expect(again.status).toBe(422);
    expect(again.body).toMatchObject({ reason: "dnc", voice_call_id: dnc.body.voice_call_id });
    const blockedRow = await query("SELECT status, outcome FROM calls WHERE id = $1", [dnc.body.voice_call_id]);
    expect(blockedRow.rows[0]).toEqual({ status: "blocked", outcome: "blocked_dnc" });
  });

  // ---------------------------------------------------------------- detail, turns, tenant isolation
  it("returns the call detail with incremental turns, booking and recording metadata; 404 for another tenant", async () => {
    const r = await svc(request(app).post("/service/instant-calls")).send(body(newPhone()));
    const callId = r.body.voice_call_id;
    const internal = (p: string) => request(app).post(p).set("x-internal-token", config.internalApiToken);

    const turns = [
      { seq: 1, speaker: "agent", text: "నమస్తే అండి, నేను మాయ, ఏఐ అసిస్టెంట్ని.", started_ms: 200, ended_ms: 3900 },
      { seq: 2, speaker: "customer", text: "హా చెప్పండి", started_ms: 4500, ended_ms: 5200 },
      { seq: 3, speaker: "agent", text: "శనివారం సైట్ విజిట్", started_ms: 6000, ended_ms: 7000, interrupted: true },
    ];
    expect((await internal(`/internal/calls/${callId}/turns`).send({ turns })).status).toBe(201);
    const replay = await internal(`/internal/calls/${callId}/turns`).send({ turns: [turns[0]] });
    expect(replay.body.inserted).toBe(0); // idempotent on (call_id, seq)
    await internal(`/internal/calls/${callId}/actions`).send({
      action: "site_visit_booked",
      payload: { date: "2026-10-24", time_slot: "11:00 AM", datetime: "2026-10-24T11:00:00+05:30" },
    });

    const d = await svc(request(app).get(`/service/calls/${callId}`));
    expect(d.status).toBe(200);
    expect(d.body.transcript.turns.map((t: any) => t.speaker)).toEqual(["agent", "customer", "agent"]);
    expect(d.body.transcript.turns[0].text).toBe(turns[0].text); // Telugu UTF-8 round trip
    expect(d.body.transcript.turns[2].interrupted).toBe(true);
    expect(d.body.booking).toMatchObject({ date: "2026-10-24", time_slot: "11:00 AM" });
    expect(d.body.final).toBe(false);
    expect(d.body.recording).toBeNull();
    expect(d.body.cost.currency).toBe("INR");

    const inc = await svc(request(app).get(`/service/calls/${callId}?after_seq=2`));
    expect(inc.body.transcript.turns.map((t: any) => t.seq)).toEqual([3]);
    expect(inc.body.transcript.last_seq).toBe(3);

    expect((await svc(request(app).get(`/service/calls/${callId}`), ORG_B)).status).toBe(404);
    expect((await svc(request(app).get(`/service/calls/${callId}/recording`), ORG_B)).status).toBe(404);
    expect((await svc(request(app).get("/service/calls/not-a-uuid"))).status).toBe(404);

    // final once the session reported completion
    await query("UPDATE calls SET status = 'completed', answered_at = NOW(), ended_at = NOW() WHERE id = $1", [callId]);
    expect((await svc(request(app).get(`/service/calls/${callId}`))).body.final).toBe(false);
    await internal(`/internal/calls/${callId}/events`).send({ type: "session_finalized", payload: {} });
    expect((await svc(request(app).get(`/service/calls/${callId}`))).body.final).toBe(true);
  });

  it("records whatsapp_requested actions and exposes unique items in call detail without modifying lead status", async () => {
    const r = await svc(request(app).post("/service/instant-calls")).send(body(newPhone()));
    const callId = r.body.voice_call_id;
    const internal = (p: string) => request(app).post(p).set("x-internal-token", config.internalApiToken);

    // Initially whatsapp_requests is empty
    let d = await svc(request(app).get(`/service/calls/${callId}`));
    expect(d.body.whatsapp_requests).toEqual([]);

    // Record brochure request
    const act1 = await internal(`/internal/calls/${callId}/actions`).send({
      action: "whatsapp_requested",
      payload: { item: "brochure" },
    });
    expect(act1.status).toBe(200);

    // Duplicate brochure request
    const act2 = await internal(`/internal/calls/${callId}/actions`).send({
      action: "whatsapp_requested",
      payload: { item: "brochure" },
    });
    expect(act2.status).toBe(200);

    // Location request
    const act3 = await internal(`/internal/calls/${callId}/actions`).send({
      action: "whatsapp_requested",
      payload: { item: "location" },
    });
    expect(act3.status).toBe(200);

    // Details request
    const act4 = await internal(`/internal/calls/${callId}/actions`).send({
      action: "whatsapp_requested",
      payload: { item: "details" },
    });
    expect(act4.status).toBe(200);

    d = await svc(request(app).get(`/service/calls/${callId}`));
    expect(d.body.whatsapp_requests).toEqual(["brochure", "location", "details"]);

    // Verify lead status is not modified by whatsapp_requested (remains 'calling')
    const leadRow = await query<{ status: string }>(
      "SELECT l.status FROM leads l JOIN calls c ON c.lead_id = l.id WHERE c.id = $1",
      [callId]
    );
    expect(leadRow.rows[0].status).toBe("calling");
  });

  it("answers the detail of a 200-turn call within 300 ms at p95", async () => {
    const r = await svc(request(app).post("/service/instant-calls")).send(body(newPhone()));
    const callId = r.body.voice_call_id;
    const turns = Array.from({ length: 200 }, (_, i) => ({
      seq: i + 1,
      speaker: i % 2 ? "customer" : "agent",
      text: "ఈ ప్రాజెక్ట్ లో 2BHK ధర ఎంత అండి? ".repeat(3),
      started_ms: i * 3000,
      ended_ms: i * 3000 + 2500,
    }));
    await request(app).post(`/internal/calls/${callId}/turns`).set("x-internal-token", config.internalApiToken).send({ turns });
    const times: number[] = [];
    for (let i = 0; i < 40; i++) {
      const t0 = performance.now();
      const d = await svc(request(app).get(`/service/calls/${callId}`));
      times.push(performance.now() - t0);
      expect(d.body.transcript.turns.length).toBe(200);
    }
    times.sort((a, b) => a - b);
    const p95 = times[Math.floor(times.length * 0.95) - 1];
    console.log(`[perf] /service/calls/:id with 200 turns p95=${p95.toFixed(1)} ms`);
    expect(p95).toBeLessThan(300);
  });

  // ---------------------------------------------------------------- recording
  it("streams the recording with Range support; 404 when missing, not noticed or another tenant", async () => {
    const r = await svc(request(app).post("/service/instant-calls")).send(body(newPhone()));
    const callId = r.body.voice_call_id;
    const bytes = Buffer.alloc(1000);
    for (let i = 0; i < bytes.length; i++) bytes[i] = i % 256;
    fs.writeFileSync(path.join(tmpRecordings, `${callId}.wav`), bytes);
    const save = (payload: any) =>
      request(app).post(`/internal/calls/${callId}/recording`).set("x-internal-token", config.internalApiToken).send(payload);
    await save({ path: `${callId}.wav`, format: "wav", duration_ms: 31, size_bytes: 1000, channels: 2, notice_played: true });

    const full = await svc(request(app).get(`/service/calls/${callId}/recording`)).buffer(true).parse(binaryParser);
    expect(full.status).toBe(200);
    expect(full.headers["content-type"]).toBe("audio/wav");
    expect(full.headers["accept-ranges"]).toBe("bytes");
    expect(Buffer.compare(full.body, bytes)).toBe(0);

    const part = await svc(request(app).get(`/service/calls/${callId}/recording`))
      .set("Range", "bytes=100-199")
      .buffer(true)
      .parse(binaryParser);
    expect(part.status).toBe(206);
    expect(part.headers["content-range"]).toBe("bytes 100-199/1000");
    expect(Buffer.compare(part.body, bytes.subarray(100, 200))).toBe(0);

    const tail = await svc(request(app).get(`/service/calls/${callId}/recording`)).set("Range", "bytes=-10").buffer(true).parse(binaryParser);
    expect(tail.status).toBe(206);
    expect(Buffer.compare(tail.body, bytes.subarray(990))).toBe(0);
    const open = await svc(request(app).get(`/service/calls/${callId}/recording`)).set("Range", "bytes=900-").buffer(true).parse(binaryParser);
    expect(open.headers["content-range"]).toBe("bytes 900-999/1000");
    expect((await svc(request(app).get(`/service/calls/${callId}/recording`)).set("Range", "bytes=5000-")).status).toBe(416);

    const d = await svc(request(app).get(`/service/calls/${callId}`));
    expect(d.body.recording).toMatchObject({ available: true, format: "wav", channels: 2, notice_played: true });
    expect(JSON.stringify(d.body)).not.toContain(tmpRecordings); // no server path leaves the API

    expect((await svc(request(app).get(`/service/calls/${callId}/recording`), ORG_B)).status).toBe(404);

    fs.unlinkSync(path.join(tmpRecordings, `${callId}.wav`));
    const missing = await svc(request(app).get(`/service/calls/${callId}/recording`));
    expect(missing.status).toBe(404);
    expect(missing.body.error).toBe("RECORDING_NOT_FOUND");

    await save({ path: null, format: null, duration_ms: null, size_bytes: null, channels: null, notice_played: false });
    expect((await svc(request(app).get(`/service/calls/${callId}/recording`))).status).toBe(404);
    expect((await svc(request(app).get(`/service/calls/${callId}`))).body.recording.available).toBe(false);

    await save({ path: "../../etc/passwd", format: "wav", duration_ms: 1, size_bytes: 1, channels: 2, notice_played: true });
    const stored = await query("SELECT path FROM call_recordings WHERE call_id = $1", [callId]);
    expect(stored.rows[0].path).toBeNull(); // a path outside RECORDINGS_DIR is never stored
  });

  it("deletes recordings older than RECORDING_RETENTION_DAYS", async () => {
    const r = await svc(request(app).post("/service/instant-calls")).send(body(newPhone()));
    const callId = r.body.voice_call_id;
    const oldFile = path.join(tmpRecordings, `${callId}.wav`);
    const newFile = path.join(tmpRecordings, "recent.wav");
    fs.writeFileSync(oldFile, "x");
    fs.writeFileSync(newFile, "y");
    const old = new Date(Date.now() - (config.recordingRetentionDays + 1) * 86_400_000);
    fs.utimesSync(oldFile, old, old);
    await request(app)
      .post(`/internal/calls/${callId}/recording`)
      .set("x-internal-token", config.internalApiToken)
      .send({ path: `${callId}.wav`, format: "wav", duration_ms: 1, size_bytes: 1, channels: 2, notice_played: true });
    await query("UPDATE call_recordings SET created_at = $1 WHERE call_id = $2", [old.toISOString(), callId]);

    const res = await cleanupExpiredRecordings();
    expect(res.files).toBeGreaterThanOrEqual(1);
    expect(fs.existsSync(oldFile)).toBe(false);
    expect(fs.existsSync(newFile)).toBe(true);
    const row = await query("SELECT deleted_at FROM call_recordings WHERE call_id = $1", [callId]);
    expect(row.rows[0].deleted_at).not.toBeNull();
    expect((await svc(request(app).get(`/service/calls/${callId}/recording`))).status).toBe(404);
  });

  // ---------------------------------------------------------------- no redial, provider refusal
  it("does not redial an unanswered instant call", async () => {
    const r = await svc(request(app).post("/service/instant-calls")).send(body(newPhone()));
    const callId = r.body.voice_call_id;
    await vi.waitFor(async () => {
      const c = await query("SELECT provider_call_id FROM calls WHERE id = $1", [callId]);
      expect(c.rows[0].provider_call_id).toBeTruthy();
    });
    await processTelephonyStatus({ CallSid: `fake_${callId}`, CallStatus: "no-answer", CustomField: callId });
    const c = await query("SELECT c.status, l.id AS lead_id, l.status AS lead_status FROM calls c JOIN leads l ON l.id = c.lead_id WHERE c.id = $1", [callId]);
    expect(c.rows[0].status).toBe("no-answer");
    expect(c.rows[0].lead_status).toBe("completed");
    const jobs = await dialQueue.getJobs(["delayed", "waiting"]);
    expect(jobs.some((j) => j.data.leadId === c.rows[0].lead_id)).toBe(false);
    const d = await svc(request(app).get(`/service/calls/${callId}`));
    expect(d.body).toMatchObject({ status: "no-answer", final: true });
  });

  it("never echoes or logs the service key", async () => {
    const spies = [vi.spyOn(console, "log"), vi.spyOn(console, "warn"), vi.spyOn(console, "error")];
    const r1 = await svc(request(app).post("/service/instant-calls")).send(body(newPhone()));
    const r2 = await svc(request(app).get(`/service/calls/${r1.body.voice_call_id}`));
    const r3 = await request(app).post("/service/instant-calls").set("X-Service-Key", "bad").set("X-Crm-Org-Id", ORG_A).send({});
    await new Promise((r) => setTimeout(r, 50));
    for (const res of [r1, r2, r3]) expect(JSON.stringify(res.body) + JSON.stringify(res.headers)).not.toContain(KEY);
    for (const s of spies) {
      for (const call of s.mock.calls) expect(call.map(String).join(" ")).not.toContain(KEY);
      s.mockRestore();
    }
  });

  it("places the call directly through the service function (used by the route)", async () => {
    const res = await placeInstantCall(config.defaultTenantId, body(newPhone()) as any);
    expect(res.httpStatus).toBe(202);
    await res.dispatch;
    const c = await query("SELECT status FROM calls WHERE id = $1", [res.body.voice_call_id]);
    expect(c.rows[0].status).toBe("ringing");
  });
});

function binaryParser(res: any, cb: (err: Error | null, body: Buffer) => void) {
  const chunks: Buffer[] = [];
  res.on("data", (c: Buffer) => chunks.push(c));
  res.on("end", () => cb(null, Buffer.concat(chunks)));
}
