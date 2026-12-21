/**
 * End-to-end tests for the Vobiz provider (Prompt 25 R10.3):
 * fake Vobiz (agent/scripts/fake_vobiz.py: Call API, signed callbacks, answer XML, Vobiz stream client),
 * the real stream server with fake STT/LLM/TTS, the in-process API, the test database and processDialJob.
 */
import { describe, it, expect, beforeAll, afterAll, beforeEach } from "vitest";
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
import { dialQueue } from "../dialer/queue";
import { processDialJob } from "../dialer/worker";
import { clearProviderCreditBlock, isProviderCreditBlocked } from "../dialer/providerHealth";
import { setTelephonyProvider } from "../telephony/index";
import { VobizStreamProvider } from "../telephony/vobiz_stream.provider";
import { addDncNumber } from "../services/dncService";
import { createLeadAndEnqueueDial } from "../services/leadService";
import { upsertPhoneNumber } from "../services/phoneNumberService";

const ROOT = path.resolve(__dirname, "../../..");
const PYTHON = fs.existsSync(path.join(ROOT, "agent/.venv/Scripts/python.exe"))
  ? path.join(ROOT, "agent/.venv/Scripts/python.exe")
  : path.join(ROOT, "agent/.venv/bin/python");
const FIXTURES = path.join(ROOT, "agent/tests/fixtures");
const VOBIZ_FROM = "+918071387423";
const UNKNOWN_TO = "+918071300999";
const TOKEN = "e2e_vobiz_auth_token";
const AUTH_ID = "MA_E2EVOBIZ";
const TEST_TIMEOUT = 60_000;

const tenantId = config.defaultTenantId;
let apiServer: Server;
let apiPort = 0;
let streamPort = 0;
let fakePort = 0;
const children: ChildProcess[] = [];
const logDir = fs.mkdtempSync(path.join(os.tmpdir(), "e2e-vobiz-"));
const savedProvider = config.telephonyProvider;

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, "127.0.0.1", () => {
      const port = (srv.address() as net.AddressInfo).port;
      srv.close((err) => (err ? reject(err) : resolve(port)));
    });
  });
}

function startChild(name: string, args: string[], env: NodeJS.ProcessEnv): void {
  const logFile = fs.openSync(path.join(logDir, `${name}.log`), "a");
  children.push(spawn(PYTHON, args, { cwd: ROOT, env, stdio: ["ignore", logFile, logFile] }));
}

async function waitFor<T>(fn: () => Promise<T | null | undefined | false>, timeoutMs = 45_000, label = "condition"): Promise<T> {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const v = await fn().catch(() => null);
    if (v) return v as T;
    if (Date.now() > deadline) throw new Error(`timeout waiting for ${label} (logs in ${logDir})`);
    await new Promise((r) => setTimeout(r, 200));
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

function istToday(hour: number): Date {
  const ist = new Date(Date.now() + 330 * 60_000);
  return new Date(Date.UTC(ist.getUTCFullYear(), ist.getUTCMonth(), ist.getUTCDate(), hour, 0) - 330 * 60_000);
}

let phoneCounter = 0;
function newPhone(allowlist = true): string {
  phoneCounter += 1;
  const phone = `+9197${String((Date.now() % 1_000_000) * 10 + phoneCounter).padStart(8, "0").slice(-8)}`;
  if (allowlist && !config.dialAllowlist.includes(phone)) config.dialAllowlist.push(phone);
  return phone;
}

async function newLead(phone: string, name: string): Promise<string> {
  const res = await createLeadAndEnqueueDial({ tenantId, name, phone, project: "వెన్నెల హైట్స్", source: "website", consentText: "E2E consent" });
  await (await dialQueue.getJob(res.lead.id))?.remove().catch(() => {});
  return res.lead.id;
}

const dial = (leadId: string, at: Date = istToday(12)) =>
  processDialJob({ name: "dial-lead", data: { leadId, tenantId, attempt: 1 } } as any, at);

async function latestCall(leadId: string): Promise<any> {
  return (await query("SELECT * FROM calls WHERE lead_id = $1 ORDER BY created_at DESC LIMIT 1", [leadId])).rows[0];
}

async function eventTypes(callId: string): Promise<string[]> {
  return (await query<{ type: string }>("SELECT type FROM call_events WHERE call_id = $1 ORDER BY created_at", [callId])).rows.map((x) => x.type);
}

async function queuedJobs(leadId: string): Promise<any[]> {
  return (await dialQueue.getJobs(["delayed", "waiting"])).filter((j) => j?.data?.leadId === leadId);
}

const connectCount = async (): Promise<number> => (await fake("/_control/state")).connect_requests.length;

async function settledCall(leadId: string, status: string, label: string, timeoutMs = 45_000): Promise<any> {
  return waitFor(async () => {
    const c = await latestCall(leadId);
    return c?.status === status ? c : null;
  }, timeoutMs, label);
}

describe("E2E: Vobiz outbound and inbound through fake Vobiz", () => {
  beforeAll(async () => {
    await seed();
    await query("UPDATE calls SET status = 'completed' WHERE status IN ('queued', 'ringing', 'answered', 'unknown')");
    await upsertPhoneNumber({ e164: VOBIZ_FROM, tenantId, agentId: DEMO_AGENT.id, label: "VOBIZ_FROM_NUMBER", inboundEnabled: true, outboundEnabled: true });
    await query("DELETE FROM phone_numbers WHERE e164 = $1", [UNKNOWN_TO]);
    await clearProviderCreditBlock();
    config.telephonyRatePerMinute = 0.65;
    config.maxConcurrentCalls = 10;
    config.telephonyProvider = "vobiz_stream";

    apiServer = await new Promise<Server>((resolve) => {
      const s = app.listen(0, "127.0.0.1", () => resolve(s));
    });
    apiPort = (apiServer.address() as net.AddressInfo).port;
    streamPort = await freePort();
    fakePort = await freePort();
    const env = {
      VOBIZ_AUTH_ID: AUTH_ID,
      VOBIZ_AUTH_TOKEN: TOKEN,
      VOBIZ_FROM_NUMBER: VOBIZ_FROM,
      PUBLIC_API_URL: `http://127.0.0.1:${apiPort}`,
      PUBLIC_STREAM_URL: `http://127.0.0.1:${streamPort}`,
      VOBIZ_API_BASE_URL: `http://127.0.0.1:${fakePort}`,
      VOBIZ_API_TIMEOUT_MS: "1500",
    };
    Object.assign(process.env, env);
    const baseEnv = { ...process.env, PYTHONUNBUFFERED: "1" };
    startChild("stream_server", ["-m", "agent.call_stream", "--fake-providers", "--port", String(streamPort)], {
      ...baseEnv,
      STREAM_FAKE_DB: "1",
      API_BASE_URL: `http://127.0.0.1:${apiPort}`,
      INTERNAL_API_TOKEN: config.internalApiToken,
      MAX_CONCURRENT_CALLS: "20",
      GREETING_STABILIZATION_SECONDS: "0.2",
    });
    startChild(
      "fake_vobiz",
      ["agent/scripts/fake_vobiz.py", "serve", "--port", String(fakePort), "--auth-id", AUTH_ID, "--auth-token", TOKEN, "--from-number", VOBIZ_FROM, "--api-url", `http://127.0.0.1:${apiPort}`],
      baseEnv
    );
    await waitFor(async () => (await fetch(`http://127.0.0.1:${streamPort}/healthz`)).ok, 20_000, "stream server");
    await waitFor(async () => (await fetch(`http://127.0.0.1:${fakePort}/healthz`)).ok, 20_000, "fake vobiz");
    setTelephonyProvider(new VobizStreamProvider(env));
  }, TEST_TIMEOUT);

  afterAll(async () => {
    for (const c of children) c.kill("SIGTERM");
    config.telephonyProvider = savedProvider;
    await clearProviderCreditBlock();
    await query("DELETE FROM phone_numbers WHERE e164 = $1", [VOBIZ_FROM]);
    await new Promise<void>((r) => apiServer?.close(() => r()));
    await dialQueue.close();
    await pool.end();
    redis.disconnect();
  });

  beforeEach(async () => {
    await query("UPDATE calls SET status = 'completed' WHERE status IN ('queued', 'ringing', 'answered', 'unknown')");
    await clearProviderCreditBlock();
    config.maxConcurrentCalls = 10;
    await fake("/_control/reset", {});
  });

  it("outbound happy path with a booking: answer XML, 20 ms mu-law frames, checkpoints, billing", async () => {
    await fake("/_control/scenario", {
      stream: { wav: path.join(FIXTURES, "q3_visit_time.wav"), expect_replies: 2, max_seconds: 30, played_via: "both" },
    });
    await setTranscripts(["శనివారం సాయంత్రం నాలుగు గంటలకి వస్తాను"]);
    const leadId = await newLead(newPhone(), "E2E Vobiz Happy");
    await dial(leadId);
    const call = await waitFor(async () => {
      const c = await latestCall(leadId);
      return c?.status === "completed" && (await eventTypes(c.id)).includes("call_telephony_summary") ? c : null;
    }, 50_000, "completed call with billing");

    const ev = await eventTypes(call.id);
    // (no call_ringing: the dialer already set 'ringing', so the Ring callback is an ignored duplicate)
    for (const t of ["vobiz_dial_initiated", "stream_started", "site_visit_booked"]) expect(ev).toContain(t);
    expect(call.outcome).toBe("appointment_booked");
    expect(Number(call.cost_telephony)).toBeGreaterThan(0);

    const state = await fake("/_control/state");
    const answer = state.answers[call.provider_call_id];
    expect(answer.attrs).toMatchObject({ bidirectional: "true", keepCallAlive: "true", contentType: "audio/x-mulaw;rate=8000" });
    expect(answer.status_url).toContain("/vobiz/stream-status?");
    const run = state.runs[call.provider_call_id];
    expect(run.chunk_size_errors).toEqual([]);
    expect(run.protocol_errors).toEqual([]);
    expect(run.agent_chunks).toBeGreaterThan(0);
    expect(run.checkpoints).toBeGreaterThanOrEqual(2);
    expect(run.played_http_matched).toBeGreaterThanOrEqual(1);
    expect(state.connect_requests[0].fields).toEqual(
      ["answer_method", "answer_url", "from", "hangup_method", "hangup_url", "ring_method", "ring_url", "time_limit", "to"]
    );
  }, TEST_TIMEOUT);

  it("11.4: blocked by DNC, calling window, allowlist and concurrency: no API request", async () => {
    const c0 = await connectCount();
    const dncPhone = newPhone();
    const dncLead = await newLead(dncPhone, "DNC Lead");
    await addDncNumber(tenantId, dncPhone, "test DNC");
    await dial(dncLead);
    expect((await latestCall(dncLead)).outcome).toBe("DNC_REGISTERED_AT_DIAL_TIME");

    const windowLead = await newLead(newPhone(), "Window Lead");
    await dial(windowLead, istToday(22)); // 22:00 IST: rescheduled, no call row
    expect(await latestCall(windowLead)).toBeUndefined();
    const jobs = await queuedJobs(windowLead);
    expect(jobs.length).toBeGreaterThanOrEqual(1); // rescheduled for the next window (9.3)
    for (const j of jobs) await j.remove().catch(() => {});

    const allowLead = await newLead(newPhone(false), "Allowlist Lead");
    await dial(allowLead);
    expect((await latestCall(allowLead)).outcome).toBe("DEV_ALLOWLIST_RESTRICTED");

    config.maxConcurrentCalls = 0;
    const concLead = await newLead(newPhone(), "Conc Lead");
    await dial(concLead);
    expect(await latestCall(concLead)).toBeUndefined();
    for (const j of await queuedJobs(concLead)) await j.remove().catch(() => {});
    expect(await connectCount()).toBe(c0);
  });

  for (const mode of ["no-answer", "busy", "failed"] as const) {
    it(`outbound ${mode}: the hangup callback sets ${mode}`, async () => {
      await fake("/_control/scenario", { mode, ring_delay: 0.2, answer_delay: 0.2 });
      const leadId = await newLead(newPhone(), `E2E ${mode}`);
      await dial(leadId);
      const call = await settledCall(leadId, mode, mode, 20_000);
      expect(call.outcome).toBe(mode);
    }, TEST_TIMEOUT);
  }

  it("9.9: insufficient balance (HTTP 402): provider_credit, dialer paused", async () => {
    await fake("/_control/scenario", { mode: "credit" });
    const leadId = await newLead(newPhone(), "E2E Credit");
    await dial(leadId);
    const call = await latestCall(leadId);
    expect([call.status, call.outcome]).toEqual(["failed", "provider_credit"]);
    expect(await isProviderCreditBlocked()).toBe(true);
    const c0 = await connectCount();
    await dial(await newLead(newPhone(), "E2E After Credit"));
    expect(await connectCount()).toBe(c0); // no new call while blocked
  });

  it("hang-up cause 1010 (out of credits) -> provider_credit; 2030 (barred) -> permanent, lead blocked, no retry", async () => {
    await fake("/_control/scenario", { hangup_cause_code: 1010, ring_delay: 0.2, answer_delay: 0.2 });
    const creditLead = await newLead(newPhone(), "E2E 1010");
    await dial(creditLead);
    const c1 = await waitFor(async () => {
      const c = await latestCall(creditLead);
      return c?.outcome === "provider_credit" ? c : null;
    }, 15_000, "1010 provider_credit");
    expect(c1.status).toBe("failed");
    expect(await isProviderCreditBlocked()).toBe(true);
    await clearProviderCreditBlock();

    await fake("/_control/scenario", { hangup_cause_code: 2030, ring_delay: 0.2, answer_delay: 0.2 });
    const barredLead = await newLead(newPhone(), "E2E 2030");
    await dial(barredLead);
    const c2 = await waitFor(async () => {
      const c = await latestCall(barredLead);
      return c?.outcome === "vobiz_destination_not_permitted" ? c : null;
    }, 15_000, "2030 permanent");
    expect(c2.status).toBe("failed");
    expect((await query("SELECT status FROM leads WHERE id = $1", [barredLead])).rows[0].status).toBe("blocked");
    expect(await queuedJobs(barredLead)).toEqual([]); // no retry
  }, TEST_TIMEOUT);

  it("R7.7: API timeout -> 'unknown', then reconciled from the next callback (matched by call_id)", async () => {
    await fake("/_control/scenario", { mode: "timeout", api_delay: 2.5, ring_delay: 3.0, answer_delay: 0.3 });
    const leadId = await newLead(newPhone(), "E2E Timeout");
    await dial(leadId);
    const call = await latestCall(leadId);
    expect(call.status).toBe("unknown");
    expect(await eventTypes(call.id)).toContain("provider_request_timeout");
    const settled = await settledCall(leadId, "no-answer", "reconciled no-answer", 20_000);
    expect(settled.provider_call_id).toBeTruthy(); // attached from the callback's CallUUID
  }, TEST_TIMEOUT);

  it("9.5: duplicate and late callbacks are ignored", async () => {
    await fake("/_control/scenario", { duplicate_callback: true, late_callback: true, stream: { expect_replies: 1, max_seconds: 20 } });
    await setTranscripts(["హలో"]);
    const leadId = await newLead(newPhone(), "E2E Duplicates");
    await dial(leadId);
    const call = await settledCall(leadId, "completed", "completed");
    await waitFor(async () => (await fake("/_control/state")).callbacks.filter((c: any) => c.kind === "ring").length >= 2, 15_000, "late ring");
    await new Promise((r) => setTimeout(r, 500));
    const after = await latestCall(leadId);
    expect(after.status).toBe("completed");
    const summaries = (await eventTypes(call.id)).filter((t) => t === "call_telephony_summary");
    expect(summaries.length).toBe(1);
  }, TEST_TIMEOUT);

  it("9.4 / 11.5: callbacks with an invalid signature are rejected (403) and change nothing", async () => {
    await fake("/_control/scenario", { signing: "invalid", ring_delay: 0.2, answer_delay: 0.2 });
    const leadId = await newLead(newPhone(), "E2E Bad Signature");
    await dial(leadId);
    const state = await waitFor(async () => {
      const s = await fake("/_control/state");
      return s.callbacks.some((c: any) => c.kind === "hangup") ? s : null;
    }, 15_000, "callbacks sent");
    expect(state.callbacks.map((c: any) => c.http_status)).toEqual([403, 403, 403]);
    const call = await latestCall(leadId);
    expect(call.status).toBe("ringing"); // as left by the dialer; no callback changed it
    expect(call.provider_call_id).toBeTruthy(); // from the API response, not from a callback
    const ev = await eventTypes(call.id);
    expect(ev.filter((t) => t.startsWith("telephony_") || t.startsWith("call_"))).toEqual([]);
  }, TEST_TIMEOUT);

  it("9.10: tunnel to the stream server down: the stream never connects, the call ends quickly (answered_no_stream)", async () => {
    const saved = process.env.PUBLIC_STREAM_URL;
    process.env.PUBLIC_STREAM_URL = `http://127.0.0.1:${await freePort()}`; // nothing listens there
    try {
      await fake("/_control/scenario", { stream: { max_seconds: 5 } });
      const leadId = await newLead(newPhone(), "E2E Tunnel Down");
      const t0 = Date.now();
      await dial(leadId);
      const call = await settledCall(leadId, "completed", "completed without stream", 15_000);
      expect(Date.now() - t0).toBeLessThan(10_000);
      expect(call.outcome).toBe("answered_no_stream");
      expect(await eventTypes(call.id)).not.toContain("stream_started");
    } finally {
      process.env.PUBLIC_STREAM_URL = saved;
    }
  }, TEST_TIMEOUT);

  it("9.7: caller hangs up during the greeting: queued audio dropped, finalized once", async () => {
    await fake("/_control/scenario", { stream: { hangup: "during_greeting", max_seconds: 10 } });
    const leadId = await newLead(newPhone(), "E2E Hangup Greeting");
    await dial(leadId);
    const call = await waitFor(async () => {
      const c = await latestCall(leadId);
      return c?.status === "completed" && (await eventTypes(c.id)).includes("session_finalized") ? c : null;
    }, 30_000, "completed after hang-up");
    expect(call.outcome).toBe("caller_hung_up");
    expect((await eventTypes(call.id)).filter((t) => t === "session_finalized").length).toBe(1);
    const health = await (await fetch(`http://127.0.0.1:${streamPort}/healthz`)).json();
    expect(health.active_sessions).toBe(0);
  }, TEST_TIMEOUT);

  it("9.6: playedStream never arrives: playback treated as finished after the timeout, call continues", async () => {
    await fake("/_control/scenario", { stream: { wav: path.join(FIXTURES, "q1_price.wav"), expect_replies: 1, max_seconds: 40, played_via: "none" } });
    await setTranscripts(["హలో"]);
    const leadId = await newLead(newPhone(), "E2E No Played");
    await dial(leadId);
    const call = await settledCall(leadId, "completed", "completed without playedStream", 55_000);
    const run = (await fake("/_control/state")).runs[call.provider_call_id];
    expect(run.checkpoints).toBeGreaterThanOrEqual(1);
    expect(run.played_ws + run.played_http).toBe(0);
    expect(run.replies_after_caller).toBeGreaterThanOrEqual(1); // the agent still answered
  }, TEST_TIMEOUT);

  for (const lostStop of [false, true]) {
    it(`R5: the agent ends the call: stop on the stream${lostStop ? "; stop lost -> API hang-up backup" : ", no API hang-up needed"}`, async () => {
      await fake("/_control/scenario", { stream: { expect_replies: 5, hangup: "never", max_seconds: 40, ignore_stop: lostStop } });
      await setTranscripts(["సరే, ఇంకేమీ లేదు, బై"]);
      const leadId = await newLead(newPhone(), "E2E Agent End");
      await dial(leadId);
      const call = await waitFor(async () => {
        const c = await latestCall(leadId);
        return c?.outcome === "conversation_complete" ? c : null;
      }, 45_000, "agent-ended call");
      const run = await waitFor(async () => {
        const r = (await fake("/_control/state")).runs[call.provider_call_id];
        return r?.done ? r : null;
      }, 10_000, "stream closed");
      expect(run.stops_received).toBe(1);
      expect(run.stop_sent).toBe(false); // the caller did not hang up
      await new Promise((r) => setTimeout(r, 3500)); // VOBIZ_HANGUP_BACKUP_DELAY_MS
      const hangups = (await fake("/_control/state")).hangup_requests;
      expect(hangups.includes(call.provider_call_id)).toBe(lostStop);
    }, TEST_TIMEOUT);
  }

  it("inbound new caller: lead created, stream connected with direction inbound", async () => {
    const caller = newPhone();
    await setTranscripts(["హలో, ప్రాజెక్ట్ వివరాలు కావాలి"]);
    const res = await fake("/_control/inbound", { from: caller, to: VOBIZ_FROM, stream: { expect_replies: 1, max_seconds: 15 } });
    expect(res.action).toBe("stream");
    const lead = await waitFor(async () => (await query("SELECT * FROM leads WHERE phone_e164 = $1", [caller])).rows[0], 15_000, "inbound lead");
    expect(lead.source).toBe("inbound");
    const call = await waitFor(async () => {
      const r = await query("SELECT * FROM calls WHERE provider_call_id = $1 AND direction = 'inbound'", [res.call_uuid]);
      return r.rows[0]?.status === "completed" ? r.rows[0] : null;
    }, 30_000, "inbound call completed");
    expect(await eventTypes(call.id)).toContain("stream_started");
  }, TEST_TIMEOUT);

  it("inbound DNC caller: apology, then the stream closes", async () => {
    const caller = newPhone();
    await addDncNumber(tenantId, caller, "inbound DNC");
    const res = await fake("/_control/inbound", { from: caller, to: VOBIZ_FROM, stream: { max_seconds: 15 } });
    const run = await waitFor(async () => {
      const r = (await fake("/_control/state")).runs[res.call_uuid];
      return r?.done ? r : null;
    }, 20_000, "inbound DNC done");
    expect(run.agent_bytes).toBeGreaterThan(0); // the apology
    expect(run.stops_received).toBe(1); // the server ended the stream
    const call = (await query("SELECT outcome FROM calls WHERE provider_call_id = $1", [res.call_uuid])).rows[0];
    expect(call.outcome).toBe("dnc");
  }, TEST_TIMEOUT);

  it("9.13: inbound to an unknown number: apology in the answer XML and hang-up, no stream", async () => {
    const res = await fake("/_control/inbound", { from: newPhone(), to: UNKNOWN_TO });
    expect(res.action).toBe("hangup");
    expect(res.speak).toBeTruthy();
    expect((await fake("/_control/state")).runs[res.call_uuid]).toBeUndefined();
  });

  it("inbound with full capacity: busy apology, outcome rejected_concurrency", async () => {
    config.maxConcurrentCalls = 0;
    const res = await fake("/_control/inbound", { from: newPhone(), to: VOBIZ_FROM, stream: { max_seconds: 15 } });
    await waitFor(async () => (await fake("/_control/state")).runs[res.call_uuid]?.done, 20_000, "capacity apology done");
    const call = (await query("SELECT outcome FROM calls WHERE provider_call_id = $1", [res.call_uuid])).rows[0];
    expect(call.outcome).toBe("rejected_concurrency");
  }, TEST_TIMEOUT);
});
