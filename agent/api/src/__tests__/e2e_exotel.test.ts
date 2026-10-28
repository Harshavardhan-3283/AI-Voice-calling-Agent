/**
 * End-to-end tests (Prompt 21 R8): fake Exotel (REST + status callbacks + Voicebot stream),
 * the real stream server with fake STT/LLM/TTS, the real API (in-process) and the test database.
 *
 * Processes:
 *   - API: app.listen(0) in this process (NODE_ENV=test -> voice_agent_test database)
 *   - stream server: agent/.venv/bin/python -m agent.exotel_stream --fake-providers
 *                    (EXOTEL_STREAM_FAKE_DB=1: real ApiClient against this API)
 *   - fake Exotel:   agent/.venv/bin/python agent/scripts/fake_exotel.py serve
 * The dialer runs in-process through processDialJob (same code as the BullMQ worker).
 */
import { describe, it, expect, beforeAll, afterAll, beforeEach, vi } from "vitest";
import { spawn, ChildProcess } from "child_process";
import fs from "fs";
import net from "net";
import os from "os";
import path from "path";
import type { Server } from "http";
import app from "../app";
import { query, pool } from "../db/index";
import { redis } from "../db/redis";
import { seed } from "../db/seed";
import { config } from "../config";
import { DEMO_AGENT } from "../prompts/real_estate_prompt";
import { dialQueue, removeCallbackJob } from "../dialer/queue";
import { processDialJob } from "../dialer/worker";
import { reconcileOutboundCalls } from "../dialer/sweeper";
import { clearProviderCreditBlock, isProviderCreditBlocked } from "../dialer/providerHealth";
import { setTelephonyProvider } from "../telephony/index";
import { ExotelStreamProvider } from "../telephony/exotel_stream.provider";
import { addDncNumber } from "../services/dncService";
import { createLeadAndEnqueueDial } from "../services/leadService";
import { upsertPhoneNumber } from "../services/phoneNumberService";

const ROOT = path.resolve(__dirname, "../../..");
const PYTHON = path.join(ROOT, "agent/.venv/bin/python");
const FIXTURES = path.join(ROOT, "agent/tests/fixtures");
const EXOPHONE = "+918047491899";
const UNKNOWN_EXOPHONE = "+918047490000";
const STREAM_USER = "e2e_stream_user";
const STREAM_PASS = "e2e_stream_pass";
const FAKE_KEY = "e2e_fake_key";
const FAKE_TOKEN = "e2e_fake_token";
const ACCOUNT = "ACe2e";
const TEST_TIMEOUT = 60_000;

const tenantId = config.defaultTenantId;
let apiServer: Server;
let apiPort = 0;
let streamPort = 0;
let fakePort = 0;
let provider: ExotelStreamProvider;
const children: ChildProcess[] = [];
const logDir = fs.mkdtempSync(path.join(os.tmpdir(), "e2e-exotel-"));

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, "127.0.0.1", () => {
      const port = (srv.address() as net.AddressInfo).port;
      srv.close(() => resolve(port));
    });
    srv.on("error", reject);
  });
}

function startChild(name: string, args: string[], env: NodeJS.ProcessEnv): ChildProcess {
  const out = fs.openSync(path.join(logDir, `${name}.log`), "w");
  const child = spawn(PYTHON, args, { cwd: ROOT, env, stdio: ["ignore", out, out] });
  children.push(child);
  return child;
}

async function waitHttp(url: string, timeoutMs = 45_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(url);
      if (r.ok) return;
    } catch {
      // not up yet
    }
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`timeout waiting for ${url} (logs in ${logDir})`);
}

async function waitFor<T>(fn: () => Promise<T | null | undefined | false>, timeoutMs = 45_000, label = "condition"): Promise<T> {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const v = await fn();
    if (v) return v as T;
    if (Date.now() > deadline) throw new Error(`timeout waiting for ${label} (logs in ${logDir})`);
    await new Promise((r) => setTimeout(r, 250));
  }
}

async function fake(pathname: string, body?: any): Promise<any> {
  const r = await fetch(`http://127.0.0.1:${fakePort}${pathname}`, {
    method: body === undefined ? "GET" : "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return r.json();
}

async function setTranscripts(lines: string[]): Promise<void> {
  await fetch(`http://127.0.0.1:${streamPort}/_fake/stt-script`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ transcripts: lines }),
  });
}

/** A Date today at the given Asia/Kolkata wall-clock time. */
function istToday(hour: number, minute = 0): Date {
  const now = new Date();
  const ist = new Date(now.getTime() + 330 * 60_000);
  return new Date(Date.UTC(ist.getUTCFullYear(), ist.getUTCMonth(), ist.getUTCDate(), hour, minute) - 330 * 60_000);
}

let phoneCounter = 0;
function newPhone(allowlist = true): string {
  phoneCounter += 1;
  const tail = String((Date.now() % 1_000_000) * 10 + phoneCounter).padStart(8, "0").slice(-8);
  const phone = `+9197${tail}`;
  if (allowlist && !config.dialAllowlist.includes(phone)) config.dialAllowlist.push(phone);
  return phone;
}

async function newLead(phone: string, name = "E2E Lead"): Promise<string> {
  const res = await createLeadAndEnqueueDial({
    tenantId,
    name,
    phone,
    project: "వెన్నెల హైట్స్",
    source: "website",
    consentText: "E2E consent",
  });
  // The in-process dialer runs the job below; drop the queued BullMQ job.
  const job = await dialQueue.getJob(res.lead.id);
  await job?.remove().catch(() => {});
  return res.lead.id;
}

async function dial(leadId: string, at: Date = istToday(12)): Promise<void> {
  await processDialJob({ name: "dial-lead", data: { leadId, tenantId, attempt: 1 } } as any, at);
}

async function latestCall(leadId: string): Promise<any> {
  const r = await query("SELECT * FROM calls WHERE lead_id = $1 ORDER BY created_at DESC LIMIT 1", [leadId]);
  return r.rows[0];
}

async function eventTypes(callId: string): Promise<string[]> {
  const r = await query<{ type: string }>("SELECT type FROM call_events WHERE call_id = $1 ORDER BY created_at", [callId]);
  return r.rows.map((x) => x.type);
}

async function connectCount(): Promise<number> {
  return (await fake("/_control/state")).connect_requests.length;
}

async function removeJobsFor(leadIds: string[]): Promise<void> {
  const jobs = await dialQueue.getJobs(["delayed", "waiting"]);
  for (const j of jobs) if (leadIds.includes(j.data.leadId)) await j.remove().catch(() => {});
}

async function settleActiveCalls(): Promise<void> {
  await query("UPDATE calls SET status = 'completed' WHERE status IN ('queued', 'ringing', 'answered', 'unknown')");
}

describe("E2E: Exotel inbound and outbound through fake Exotel", () => {
  beforeAll(async () => {
    await seed();
    await settleActiveCalls();
    await upsertPhoneNumber({ e164: EXOPHONE, tenantId, agentId: DEMO_AGENT.id, label: "e2e" });
    await query("DELETE FROM phone_numbers WHERE e164 = $1", [UNKNOWN_EXOPHONE]);
    await clearProviderCreditBlock();

    config.telephonyRatePerMinute = 0.5;
    config.maxConcurrentCalls = 10;

    apiServer = await new Promise<Server>((resolve) => {
      const s = app.listen(0, "127.0.0.1", () => resolve(s));
    });
    apiPort = (apiServer.address() as net.AddressInfo).port;
    streamPort = await freePort();
    fakePort = await freePort();

    const baseEnv = { ...process.env, PYTHONUNBUFFERED: "1" };
    startChild("stream_server", ["-m", "agent.exotel_stream", "--fake-providers", "--port", String(streamPort)], {
      ...baseEnv,
      EXOTEL_STREAM_FAKE_DB: "1",
      API_BASE_URL: `http://127.0.0.1:${apiPort}`,
      INTERNAL_API_TOKEN: config.internalApiToken,
      EXOTEL_STREAM_USERNAME: STREAM_USER,
      EXOTEL_STREAM_PASSWORD: STREAM_PASS,
      MAX_CONCURRENT_CALLS: "20",
      EXOTEL_LINK_WAIT_SECONDS: "3",
      TELEPHONY_RATE_PER_MINUTE: "0.5",
    });
    const streamUrl = `ws://${STREAM_USER}:${STREAM_PASS}@127.0.0.1:${streamPort}/exotel/stream`;
    startChild(
      "fake_exotel",
      [
        "agent/scripts/fake_exotel.py",
        "serve",
        "--port",
        String(fakePort),
        "--api-key",
        FAKE_KEY,
        "--api-token",
        FAKE_TOKEN,
        "--account-sid",
        ACCOUNT,
        "--outbound-stream-url",
        `${streamUrl}?direction=outbound`,
        "--inbound-stream-url",
        streamUrl,
      ],
      baseEnv
    );
    await waitHttp(`http://127.0.0.1:${streamPort}/healthz`);
    await waitHttp(`http://127.0.0.1:${fakePort}/healthz`);

    provider = new ExotelStreamProvider(`http://127.0.0.1:${fakePort}/v1/Accounts/${ACCOUNT}`, {
      EXOTEL_CALLER_ID: EXOPHONE,
      EXOTEL_FLOW_URL: `http://my.exotel.com/${ACCOUNT}/exoml/start_voice/1`,
      EXOTEL_API_KEY: FAKE_KEY,
      EXOTEL_API_TOKEN: FAKE_TOKEN,
      EXOTEL_ACCOUNT_SID: ACCOUNT,
      PUBLIC_API_URL: `http://127.0.0.1:${apiPort}`,
      TELEPHONY_WEBHOOK_SECRET: config.telephonyWebhookSecret,
      EXOTEL_API_TIMEOUT_MS: "1500",
    });
    setTelephonyProvider(provider);
  }, TEST_TIMEOUT);

  afterAll(async () => {
    for (const c of children) c.kill("SIGTERM");
    await clearProviderCreditBlock();
    await query("DELETE FROM phone_numbers WHERE e164 = $1", [EXOPHONE]);
    await new Promise<void>((r) => apiServer?.close(() => r()));
    await dialQueue.close();
    await pool.end();
    redis.disconnect();
  });

  beforeEach(async () => {
    await settleActiveCalls();
    await clearProviderCreditBlock();
    config.maxConcurrentCalls = 10;
    await fake("/_control/reset", {});
  });

  // ---------------------------------------------------------------------------------------
  // R8.1 outbound happy path
  // ---------------------------------------------------------------------------------------
  it(
    "R8.1 outbound: lead -> gate -> provider -> answered -> greeting -> booking -> completed (rows checked)",
    async () => {
      await fake("/_control/scenario", {
        mode: "answer",
        ring_delay: 0.5,
        answer_delay: 0.5,
        stream: { wav: path.join(FIXTURES, "q3_visit_time.wav"), expect_replies: 2, max_seconds: 30 },
      });
      await setTranscripts(["శనివారం సాయంత్రం నాలుగు గంటలకి వస్తాను"]);
      const phone = newPhone();
      const leadId = await newLead(phone, "E2E Happy");
      await dial(leadId);

      const call = await waitFor(async () => {
        const c = await latestCall(leadId);
        if (c?.status !== "completed") return null;
        const ev = await eventTypes(c.id);
        return ev.includes("call_telephony_summary") ? c : null;
      }, 50_000, "completed call with billing");

      const state = await fake("/_control/state");
      expect(state.connect_requests).toHaveLength(1);
      const req = state.connect_requests[0];
      expect(req.custom_field).toBe(call.id);
      expect(req.from_last4).toBe(`***${phone.slice(-4)}`);
      expect(req.caller_id_last4).toBe("***1899");
      expect(req.has_to).toBe(false);
      expect(req.status_callback_content_type).toBe("application/json");

      const run = state.runs[req.call_sid];
      expect(run.done).toBe(true);
      expect(run.greeting_bytes).toBeGreaterThan(0);
      expect(run.chunk_size_errors).toEqual([]);
      expect(run.replies_after_caller).toBeGreaterThanOrEqual(2);
      expect(state.callbacks.map((c: any) => c.status)).toEqual(["ringing", "in-progress", "completed"]);
      expect(state.callbacks.every((c: any) => c.http_status === 200)).toBe(true);

      expect(call.direction).toBe("outbound");
      expect(call.provider_call_id).toBe(req.call_sid);
      expect(call.answered_at).not.toBeNull();
      expect(call.ended_at).not.toBeNull();
      expect(call.outcome).toBe("caller_hung_up");
      expect(Number(call.duration_seconds)).toBeGreaterThan(0);
      expect(Number(call.cost_telephony)).toBe(0.5); // one 60 s pulse at 0.5/min
      expect(Array.isArray(call.transcript_json)).toBe(true);
      expect(call.transcript_json.length).toBeGreaterThan(1);

      const events = await eventTypes(call.id);
      for (const t of [
        "dial_initiated",
        "exotel_stream_dial_initiated",
        "call_answered",
        "stream_started",
        "site_visit_booked",
        "call_telephony_summary",
      ]) {
        expect(events).toContain(t);
      }
      expect(events.filter((t) => t === "site_visit_booked")).toHaveLength(1);

      const lead = (await query("SELECT * FROM leads WHERE id = $1", [leadId])).rows[0];
      expect(lead.attempts).toBe(1);
      expect(lead.score).not.toBeNull();
      expect(lead.last_summary).toBeTruthy();
    },
    TEST_TIMEOUT
  );

  // ---------------------------------------------------------------------------------------
  // R8.2 outbound blocked before any provider request
  // ---------------------------------------------------------------------------------------
  it(
    "R8.2 outbound blocked by DNC, calling window, allowlist and concurrency: no provider request",
    async () => {
      // DNC added after intake -> blocked at dial time
      const dncPhone = newPhone();
      const dncLead = await newLead(dncPhone, "E2E DNC");
      await addDncNumber(tenantId, dncPhone, "e2e");
      await dial(dncLead);
      expect((await latestCall(dncLead)).outcome).toBe("DNC_REGISTERED_AT_DIAL_TIME");

      // Outside 09:00-21:00 Asia/Kolkata -> rescheduled
      const nightLead = await newLead(newPhone(), "E2E Night");
      await dial(nightLead, istToday(23));
      const night = (await query("SELECT next_attempt_at, attempts FROM leads WHERE id = $1", [nightLead])).rows[0];
      expect(night.next_attempt_at).not.toBeNull();
      expect(night.attempts).toBe(0);
      expect(await latestCall(nightLead)).toBeUndefined();

      // Not on DIAL_ALLOWLIST (non-production) -> blocked
      const outsider = newPhone(false);
      const outsiderLead = await newLead(outsider, "E2E Outsider");
      await dial(outsiderLead);
      expect((await latestCall(outsiderLead)).outcome).toBe("DEV_ALLOWLIST_RESTRICTED");

      // Concurrency full -> retried later
      config.maxConcurrentCalls = 1;
      const busyLead = await newLead(newPhone(), "E2E Busy");
      await query(
        "INSERT INTO calls (tenant_id, lead_id, status, direction) VALUES ($1, $2, 'answered', 'outbound')",
        [tenantId, busyLead]
      );
      const before = (await query("SELECT COUNT(*)::int AS n FROM calls WHERE lead_id = $1", [busyLead])).rows[0].n;
      await dial(busyLead);
      const after = (await query("SELECT COUNT(*)::int AS n FROM calls WHERE lead_id = $1", [busyLead])).rows[0].n;
      expect(after).toBe(before);

      expect(await connectCount()).toBe(0);
      await removeJobsFor([dncLead, nightLead, outsiderLead, busyLead]);
    },
    TEST_TIMEOUT
  );

  // ---------------------------------------------------------------------------------------
  // R8.3 outbound no-answer, busy, failed, credit error, timeout reconciliation
  // ---------------------------------------------------------------------------------------
  for (const mode of ["no-answer", "busy", "failed"] as const) {
    it(
      `R8.3 outbound ${mode}: status from callback, lead retried, no stream`,
      async () => {
        await fake("/_control/scenario", { mode, ring_delay: 0.3, answer_delay: 0.3, duplicate_callback: true, late_callback: true });
        const leadId = await newLead(newPhone(), `E2E ${mode}`);
        await dial(leadId);
        const call = await waitFor(async () => {
          const c = await latestCall(leadId);
          return c?.status === mode ? c : null;
        }, 20_000, mode);
        // duplicate + late (out-of-order) callbacks arrive after the terminal one (9.2)
        await waitFor(async () => (await fake("/_control/state")).callbacks.length >= 5, 10_000, "late callbacks");
        const after = await latestCall(leadId);
        expect(after.status).toBe(mode);
        expect(after.outcome).toBe(mode);
        const lead = (await query("SELECT status, next_attempt_at FROM leads WHERE id = $1", [leadId])).rows[0];
        expect(lead.status).toBe("pending");
        expect(lead.next_attempt_at).not.toBeNull();
        expect(await eventTypes(call.id)).not.toContain("stream_started");
        const state = await fake("/_control/state");
        expect(Object.keys(state.runs)).toHaveLength(0);
        expect(state.callbacks.every((c: any) => c.http_status === 200)).toBe(true);
        // retry job enqueued by the webhook: remove it
        const jobs = await dialQueue.getJobs(["delayed"]);
        for (const j of jobs) if (j.data.leadId === leadId) await j.remove().catch(() => {});
      },
      TEST_TIMEOUT
    );
  }

  it(
    "R8.3 / 9.4 credit error: failed provider_credit, dialing stops, ERROR logged once per 30 min",
    async () => {
      await fake("/_control/scenario", { mode: "credit" });
      const errSpy = vi.spyOn(console, "error");
      const leadId = await newLead(newPhone(), "E2E Credit");
      await dial(leadId);
      const call = await latestCall(leadId);
      expect(call.status).toBe("failed");
      expect(call.outcome).toBe("provider_credit");
      expect(await isProviderCreditBlocked()).toBe(true);
      const lead = (await query("SELECT status, attempts FROM leads WHERE id = $1", [leadId])).rows[0];
      expect(lead.status).toBe("pending");
      expect(lead.attempts).toBe(0);

      // Next lead: no provider request while blocked
      const lead2 = await newLead(newPhone(), "E2E Credit 2");
      await dial(lead2);
      await dial(lead2);
      expect(await connectCount()).toBe(1);
      expect(await latestCall(lead2)).toBeUndefined();
      const creditErrors = errSpy.mock.calls.filter((args) => String(args[0]).includes("ERROR provider_credit"));
      expect(creditErrors).toHaveLength(1);
      errSpy.mockRestore();

      const jobs = await dialQueue.getJobs(["delayed"]);
      for (const j of jobs) if ([leadId, lead2].includes(j.data.leadId)) await j.remove().catch(() => {});
    },
    TEST_TIMEOUT
  );

  it(
    "R8.3 / 9.3 API timeout: status 'unknown', then reconciled from the next callback (CustomField)",
    async () => {
      await fake("/_control/scenario", { mode: "timeout", api_delay: 3, ring_delay: 2.5, answer_delay: 1 });
      const leadId = await newLead(newPhone(), "E2E Timeout");
      await dial(leadId);
      const call = await latestCall(leadId);
      expect(call.status).toBe("unknown");
      expect(call.provider_call_id).toBeNull();
      expect(await eventTypes(call.id)).toContain("provider_request_timeout");

      const settled = await waitFor(async () => {
        const c = await latestCall(leadId);
        return c?.status === "no-answer" ? c : null;
      }, 20_000, "reconciled no-answer");
      const req = (await fake("/_control/state")).connect_requests[0];
      expect(settled.provider_call_id).toBe(req.call_sid);
      const jobs = await dialQueue.getJobs(["delayed"]);
      for (const j of jobs) if (j.data.leadId === leadId) await j.remove().catch(() => {});
    },
    TEST_TIMEOUT
  );

  it(
    "R6.5 / R6.8 reconciler: Call Details when no callback; failed no_start_no_callback when nothing is known",
    async () => {
      await fake("/_control/scenario", { mode: "no-answer", ring_delay: 0.2, answer_delay: 0.2, suppress_callbacks: true });
      const leadId = await newLead(newPhone(), "E2E Reconcile");
      await dial(leadId);
      const call = await latestCall(leadId);
      expect(call.status).toBe("ringing");
      await new Promise((r) => setTimeout(r, 800)); // fake marks the call no-answer
      const res = await reconcileOutboundCalls({ provider, noStartTimeoutSeconds: 0 });
      expect(res.reconciledFromProvider).toContain(call.id);
      expect((await latestCall(leadId)).status).toBe("no-answer");

      // A timed-out request with no Call Sid and no callback
      const orphanLead = await newLead(newPhone(), "E2E Orphan");
      const orphan = (
        await query(
          `INSERT INTO calls (tenant_id, lead_id, status, direction, started_at)
           VALUES ($1, $2, 'unknown', 'outbound', NOW() - INTERVAL '2 minutes') RETURNING id`,
          [tenantId, orphanLead]
        )
      ).rows[0];
      await query(`INSERT INTO call_events (call_id, type, payload_json) VALUES ($1, 'provider_request_timeout', '{}')`, [
        orphan.id,
      ]);
      const res2 = await reconcileOutboundCalls({ provider, noStartTimeoutSeconds: 90 });
      expect(res2.failedNoStart).toContain(orphan.id);
      const o = (await query("SELECT status, outcome FROM calls WHERE id = $1", [orphan.id])).rows[0];
      expect(o).toEqual({ status: "failed", outcome: "no_start_no_callback" });
      const jobs = await dialQueue.getJobs(["delayed"]);
      for (const j of jobs) if (j.data.leadId === leadId) await j.remove().catch(() => {});
    },
    TEST_TIMEOUT
  );

  it(
    "9.1 a status callback that arrives before the API response updates the row created first",
    async () => {
      await fake("/_control/scenario", { mode: "no-answer", early_callback: true, api_delay: 0.8, ring_delay: 0.5, answer_delay: 0.3 });
      const leadId = await newLead(newPhone(), "E2E Early");
      await dial(leadId);
      const call = await latestCall(leadId);
      const events = await eventTypes(call.id);
      expect(events.indexOf("call_ringing")).toBeGreaterThanOrEqual(0);
      expect(events.indexOf("call_ringing")).toBeLessThan(events.indexOf("exotel_stream_dial_initiated"));
      expect(call.status).toBe("ringing");
      await waitFor(async () => (await latestCall(leadId))?.status === "no-answer", 10_000, "no-answer");
      const jobs = await dialQueue.getJobs(["delayed"]);
      for (const j of jobs) if (j.data.leadId === leadId) await j.remove().catch(() => {});
    },
    TEST_TIMEOUT
  );

  // ---------------------------------------------------------------------------------------
  // R8.4 inbound
  // ---------------------------------------------------------------------------------------
  async function inbound(from: string, to: string, stream: Record<string, any> = {}): Promise<{ run: any; callSid: string }> {
    const { run_id } = await fake("/_control/inbound", {
      from,
      to,
      stream: { wav: path.join(FIXTURES, "q1_price.wav"), expect_replies: 1, max_seconds: 30, ...stream },
    });
    const run = await waitFor(async () => {
      const r = (await fake("/_control/state")).runs[run_id];
      return r?.done ? r : null;
    }, 45_000, "inbound run");
    return { run, callSid: run_id };
  }

  async function callBySid(callSid: string): Promise<any> {
    return waitFor(async () => {
      const r = await query("SELECT * FROM calls WHERE provider_call_id = $1", [callSid]);
      const c = r.rows[0];
      return c && c.status === "completed" ? c : null;
    }, 15_000, "inbound call row completed");
  }

  it(
    "R8.4 inbound new caller: lead (source inbound), consent, greeting, conversation, finalized",
    async () => {
      await setTranscripts(["టూ బీహెచ్కే ధర ఎంత అండి"]);
      const from = newPhone(false);
      const { run, callSid } = await inbound(from.replace("+91", "0"), EXOPHONE);
      expect(run.close_code).toBe(1000);
      expect(run.greeting_bytes).toBeGreaterThan(0);
      expect(run.replies_after_caller).toBeGreaterThanOrEqual(1);
      expect(run.chunk_size_errors).toEqual([]);

      const call = await callBySid(callSid);
      expect(call.direction).toBe("inbound");
      expect(call.agent_id).toBe(DEMO_AGENT.id);
      expect(call.outcome).toBe("caller_hung_up");
      expect(call.transcript_json.length).toBeGreaterThan(1);
      const lead = (await query("SELECT * FROM leads WHERE id = $1", [call.lead_id])).rows[0];
      expect(lead.phone_e164).toBe(from);
      expect(lead.source).toBe("inbound");
      const consent = await query("SELECT source FROM consent_logs WHERE lead_id = $1", [call.lead_id]);
      expect(consent.rows.map((r) => r.source)).toContain("inbound_call");
      expect(await eventTypes(call.id)).toContain("stream_started");
    },
    TEST_TIMEOUT
  );

  it(
    "R8.4 inbound known lead: existing lead reused, no new lead",
    async () => {
      const phone = newPhone();
      const leadId = await newLead(phone, "E2E Known");
      const before = (await query("SELECT COUNT(*)::int AS n FROM leads WHERE phone_e164 = $1", [phone])).rows[0].n;
      const { callSid } = await inbound(phone, EXOPHONE);
      const call = await callBySid(callSid);
      expect(call.lead_id).toBe(leadId);
      const after = (await query("SELECT COUNT(*)::int AS n FROM leads WHERE phone_e164 = $1", [phone])).rows[0].n;
      expect(after).toBe(before);
    },
    TEST_TIMEOUT
  );

  it(
    "R8.4 / 9.6 inbound DNC caller: apology, close, no greeting, outcome dnc",
    async () => {
      const phone = newPhone(false);
      await addDncNumber(tenantId, phone, "e2e inbound dnc");
      const { run, callSid } = await inbound(phone, EXOPHONE);
      expect(run.close_code).toBe(1000);
      expect(run.marks_received).toBe(1); // apology only, no greeting
      expect(run.replies_after_caller).toBe(0);
      const call = await callBySid(callSid);
      expect(call.outcome).toBe("dnc");
      expect(await eventTypes(call.id)).toContain("inbound_rejected");
      expect(call.transcript_json).toBeNull();
    },
    TEST_TIMEOUT
  );

  it(
    "R8.4 / 9.5 inbound unknown 'to' number: apology, close, WARN, no call row",
    async () => {
      const warnSpy = vi.spyOn(console, "warn");
      const { run, callSid } = await inbound(newPhone(false), UNKNOWN_EXOPHONE);
      expect(run.close_code).toBe(1000);
      expect(run.agent_bytes).toBeGreaterThanOrEqual(3200);
      expect(run.marks_received).toBe(1);
      const rows = await query("SELECT id FROM calls WHERE provider_call_id = $1", [callSid]);
      expect(rows.rows).toHaveLength(0);
      const warned = warnSpy.mock.calls.map((a) => String(a[0])).find((m) => m.includes("unknown or inbound-disabled number"));
      expect(warned).toContain("***0000");
      expect(warned).not.toContain(UNKNOWN_EXOPHONE);
      warnSpy.mockRestore();
    },
    TEST_TIMEOUT
  );

  it(
    "R8.4 / 9.10 inbound when concurrency is full: apology and close, outcome rejected_concurrency",
    async () => {
      config.maxConcurrentCalls = 1;
      const filler = await newLead(newPhone(), "E2E Filler");
      await query("INSERT INTO calls (tenant_id, lead_id, status, direction) VALUES ($1, $2, 'answered', 'outbound')", [
        tenantId,
        filler,
      ]);
      const { run, callSid } = await inbound(newPhone(false), EXOPHONE);
      expect(run.close_code).toBe(1000);
      expect(run.marks_received).toBe(1);
      const call = await callBySid(callSid);
      expect(call.outcome).toBe("rejected_concurrency");
    },
    TEST_TIMEOUT
  );

  it(
    "9.7 caller hangs up during the greeting: finalized once, no error",
    async () => {
      const { run, callSid } = await inbound(newPhone(false), EXOPHONE, { hangup: "during_greeting" });
      expect(run.stop_sent).toBe(true);
      expect(run.error).toBeNull();
      const call = await callBySid(callSid);
      expect(call.outcome).toBe("caller_hung_up");
      const health = await (await fetch(`http://127.0.0.1:${streamPort}/healthz`)).json();
      expect(health.active_sessions).toBe(0);
    },
    TEST_TIMEOUT
  );

  it(
    "barge-in: caller speaks during the agent reply -> clear event",
    async () => {
      await setTranscripts(["టూ బీహెచ్కే ధర ఎంత అండి", "సైట్ విజిట్ కి ఎలా రావాలి"]);
      const { run } = await inbound(newPhone(false), EXOPHONE, {
        barge_in: true,
        wav: path.join(FIXTURES, "q1_price.wav"),
        barge_wav: path.join(FIXTURES, "q2_directions.wav"),
        expect_replies: 2,
      });
      expect(run.clears_received).toBeGreaterThanOrEqual(1);
    },
    TEST_TIMEOUT
  );

  // ---------------------------------------------------------------------------------------
  // R8.5 callback requested during a call is placed later through the provider
  // ---------------------------------------------------------------------------------------
  it(
    "R8.5 callback scheduled during a call is placed later through the same provider",
    async () => {
      await fake("/_control/scenario", {
        mode: "answer",
        ring_delay: 0.3,
        answer_delay: 0.3,
        stream: { wav: path.join(FIXTURES, "q1_price.wav"), expect_replies: 2, max_seconds: 30 },
      });
      await setTranscripts(["రేపు పదకొండు గంటలకి కాల్ చేయండి"]);
      const leadId = await newLead(newPhone(), "E2E Callback");
      await dial(leadId);
      const first = await waitFor(async () => {
        const c = await latestCall(leadId);
        return c?.status === "completed" ? c : null;
      }, 45_000, "first call completed");

      const cb = await waitFor(async () => {
        const r = await query("SELECT * FROM callbacks WHERE lead_id = $1 AND status = 'scheduled'", [leadId]);
        return r.rows[0];
      }, 10_000, "callback scheduled");
      expect(cb.call_id).toBe(first.id);

      await fake("/_control/scenario", { mode: "no-answer", ring_delay: 0.2, answer_delay: 0.2 });
      await processDialJob(
        { name: "dial-callback", data: { leadId, tenantId, callbackId: cb.id, attempt: 1 } } as any,
        new Date(cb.requested_for)
      );
      const state = await fake("/_control/state");
      expect(state.connect_requests).toHaveLength(2);
      const cbRow = (await query("SELECT * FROM callbacks WHERE id = $1", [cb.id])).rows[0];
      expect(cbRow.status).toBe("dialing");
      expect(cbRow.call_id).not.toBe(first.id);
      expect(state.connect_requests[1].custom_field).toBe(cbRow.call_id);
      await waitFor(async () => {
        const c = (await query("SELECT status FROM calls WHERE id = $1", [cbRow.call_id])).rows[0];
        return c?.status === "no-answer";
      }, 10_000, "callback call no-answer");
      await removeCallbackJob(cb.id);
    },
    TEST_TIMEOUT
  );
});
