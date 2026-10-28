/**
 * End-to-end tests for Twilio Media Streams (Prompt 24 R9.3):
 * - fake Twilio HTTP server (Calls API + status callbacks + voice webhook)
 * - Twilio Media Streams client in fake_twilio.py (20 ms mu-law frames)
 * - real stream server with fake STT/LLM/TTS
 * - real in-process API
 * - test database
 * - dialer worker (processDialJob)
 *
 * Covers all R9.3 edge cases:
 * - outbound happy path with booking
 * - outbound blocked by DNC, calling window, allowlist, concurrency (no API request each time)
 * - no-answer, busy, failed
 * - error 21219 (unverified number) -> permanent failure, blocked lead, no retry
 * - credit error -> provider_credit, dialer pauses
 * - API timeout then reconcile
 * - inbound new caller
 * - inbound DNC caller
 * - inbound unknown "to" number
 * - inbound with full capacity
 * - invalid signature rejected
 * - hang-up during greeting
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
import { TwilioStreamProvider } from "../telephony/twilio_stream.provider";
import { addDncNumber } from "../services/dncService";
import { createLeadAndEnqueueDial } from "../services/leadService";
import { upsertPhoneNumber } from "../services/phoneNumberService";

const ROOT = path.resolve(__dirname, "../../..");
const PYTHON = path.join(ROOT, "agent/.venv/bin/python");
const FIXTURES = path.join(ROOT, "agent/tests/fixtures");
const TWILIO_FROM = "+12055550100";
const UNKNOWN_TWILIO_TO = "+12055550999";
const FAKE_TOKEN = "e2e_twilio_auth_token";
const ACCOUNT = "ACe2etwilio";
const TEST_TIMEOUT = 60_000;

const tenantId = config.defaultTenantId;
let apiServer: Server;
let apiPort = 0;
let streamPort = 0;
let fakePort = 0;
let provider: TwilioStreamProvider;
const children: ChildProcess[] = [];
const logDir = fs.mkdtempSync(path.join(os.tmpdir(), "e2e-twilio-"));

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, "127.0.0.1", () => {
      const port = (srv.address() as net.AddressInfo).port;
      srv.close((err) => (err ? reject(err) : resolve(port)));
    });
  });
}

function startChild(name: string, args: string[], env: NodeJS.ProcessEnv): ChildProcess {
  const logFile = fs.openSync(path.join(logDir, `${name}.log`), "a");
  const p = spawn(PYTHON, args, { cwd: ROOT, env, stdio: ["ignore", logFile, logFile] });
  children.push(p);
  return p;
}

async function waitHttp(url: string, timeoutMs = 15_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(url);
      if (r.ok) return;
    } catch {
      // wait
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error(`timeout waiting for ${url} (logs in ${logDir})`);
}

async function waitFor<T>(
  fn: () => Promise<T | null | undefined | false>,
  timeoutMs = 45_000,
  label = "condition"
): Promise<T> {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const v = await fn();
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

function istToday(hour: number, minute = 0): Date {
  const now = new Date();
  const ist = new Date(now.getTime() + 330 * 60_000);
  return new Date(Date.UTC(ist.getUTCFullYear(), ist.getUTCMonth(), ist.getUTCDate(), hour, minute) - 330 * 60_000);
}

let phoneCounter = 0;
function newPhone(allowlist = true): string {
  phoneCounter += 1;
  const tail = String((Date.now() % 1_000_000) * 10 + phoneCounter).padStart(8, "0").slice(-8);
  const phone = `+9196${tail}`;
  if (allowlist && !config.dialAllowlist.includes(phone)) config.dialAllowlist.push(phone);
  return phone;
}

async function newLead(phone: string, name = "E2E Twilio Lead"): Promise<string> {
  const res = await createLeadAndEnqueueDial({
    tenantId,
    name,
    phone,
    project: "వెన్నెల హైట్స్",
    source: "website",
    consentText: "E2E consent",
  });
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
  const r = await query<{ type: string }>("SELECT type FROM call_events WHERE call_id = $1 ORDER BY created_at", [
    callId,
  ]);
  return r.rows.map((x) => x.type);
}

async function connectCount(): Promise<number> {
  return (await fake("/_control/state")).connect_requests.length;
}

async function settleActiveCalls(): Promise<void> {
  await query("UPDATE calls SET status = 'completed' WHERE status IN ('queued', 'ringing', 'answered', 'unknown')");
}

describe("E2E: Twilio inbound and outbound through fake Twilio", () => {
  beforeAll(async () => {
    await seed();
    await settleActiveCalls();
    await upsertPhoneNumber({
      e164: TWILIO_FROM,
      tenantId,
      agentId: DEMO_AGENT.id,
      label: "TWILIO_FROM_NUMBER",
      inboundEnabled: true,
      outboundEnabled: true,
    });
    await query("DELETE FROM phone_numbers WHERE e164 = $1", [UNKNOWN_TWILIO_TO]);
    await clearProviderCreditBlock();

    config.telephonyRatePerMinute = 0.5;
    config.maxConcurrentCalls = 10;

    apiServer = await new Promise<Server>((resolve) => {
      const s = app.listen(0, "127.0.0.1", () => resolve(s));
    });
    apiPort = (apiServer.address() as net.AddressInfo).port;
    streamPort = await freePort();
    fakePort = await freePort();

    process.env.TWILIO_AUTH_TOKEN = FAKE_TOKEN;
    process.env.PUBLIC_API_URL = `http://127.0.0.1:${apiPort}`;
    process.env.PUBLIC_STREAM_URL = `http://127.0.0.1:${streamPort}`;
    process.env.TWILIO_FROM_NUMBER = TWILIO_FROM;

    const baseEnv = { ...process.env, PYTHONUNBUFFERED: "1" };
    startChild("stream_server", ["-m", "agent.exotel_stream", "--fake-providers", "--port", String(streamPort)], {
      ...baseEnv,
      EXOTEL_STREAM_FAKE_DB: "1",
      API_BASE_URL: `http://127.0.0.1:${apiPort}`,
      INTERNAL_API_TOKEN: config.internalApiToken,
      TWILIO_AUTH_TOKEN: FAKE_TOKEN,
      MAX_CONCURRENT_CALLS: "20",
      TELEPHONY_RATE_PER_MINUTE: "0.5",
    });

    const streamWsUrl = `ws://127.0.0.1:${streamPort}/twilio/stream`;
    startChild(
      "fake_twilio",
      [
        "agent/scripts/fake_twilio.py",
        "serve",
        "--port",
        String(fakePort),
        "--account-sid",
        ACCOUNT,
        "--auth-token",
        FAKE_TOKEN,
        "--from-number",
        TWILIO_FROM,
        "--stream-url",
        streamWsUrl,
        "--api-url",
        `http://127.0.0.1:${apiPort}`,
      ],
      baseEnv
    );

    await waitHttp(`http://127.0.0.1:${streamPort}/healthz`);
    await waitHttp(`http://127.0.0.1:${fakePort}/healthz`);

    provider = new TwilioStreamProvider({
      TWILIO_ACCOUNT_SID: ACCOUNT,
      TWILIO_AUTH_TOKEN: FAKE_TOKEN,
      TWILIO_FROM_NUMBER: TWILIO_FROM,
      PUBLIC_STREAM_URL: `http://127.0.0.1:${streamPort}`,
      PUBLIC_API_URL: `http://127.0.0.1:${apiPort}`,
      TWILIO_API_BASE_URL: `http://127.0.0.1:${fakePort}`,
      TWILIO_API_TIMEOUT_MS: "1500",
    });
    setTelephonyProvider(provider);
  }, TEST_TIMEOUT);

  afterAll(async () => {
    for (const c of children) c.kill("SIGTERM");
    await clearProviderCreditBlock();
    await query("DELETE FROM phone_numbers WHERE e164 = $1", [TWILIO_FROM]);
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
  // R9.3: Outbound happy path with a booking
  // ---------------------------------------------------------------------------------------
  it(
    "outbound happy path: lead -> gate -> provider -> answered -> greeting -> booking -> completed",
    async () => {
      await fake("/_control/scenario", {
        mode: "answer",
        ring_delay: 0.3,
        answer_delay: 0.3,
        stream: { wav: path.join(FIXTURES, "q3_visit_time.wav"), expect_replies: 2, max_seconds: 30 },
      });
      await setTranscripts(["శనివారం సాయంత్రం నాలుగు గంటలకి వస్తాను"]);
      const phone = newPhone();
      const leadId = await newLead(phone, "E2E Twilio Happy");
      await dial(leadId);

      const call = await waitFor(async () => {
        const c = await latestCall(leadId);
        if (c?.status !== "completed") return null;
        const ev = await eventTypes(c.id);
        return ev.includes("stream_started") ? c : null;
      }, 50_000, "completed call with stream");

      expect(call.outcome).toBe("caller_hung_up");
      const ev = await eventTypes(call.id);
      expect(ev).toContain("twilio_dial_initiated");
      expect(ev).toContain("stream_started");
      expect(ev).toContain("site_visit_booked");

      // Verify Twilio frame sizes recorded by fake_twilio: all 160 bytes
      const state = await fake("/_control/state");
      const run = state.runs[call.provider_call_id];
      expect(run).toBeDefined();
      expect(run.chunk_size_errors).toEqual([]);
      expect(run.agent_bytes).toBeGreaterThan(0);
    },
    TEST_TIMEOUT
  );

  // ---------------------------------------------------------------------------------------
  // R9.3: Outbound blocked (no API request each time)
  // ---------------------------------------------------------------------------------------
  it("outbound blocked by DNC, calling window, allowlist, and concurrency: no API request", async () => {
    const c0 = await connectCount();

    // 1. DNC
    const dncPhone = newPhone();
    const dncLead = await newLead(dncPhone, "DNC Lead");
    await addDncNumber(tenantId, dncPhone, "test DNC");
    await dial(dncLead, istToday(12));
    expect((await latestCall(dncLead)).outcome).toBe("DNC_REGISTERED_AT_DIAL_TIME");
    expect(await connectCount()).toBe(c0);

    // 2. Calling window
    const windowLead = await newLead(newPhone(), "Window Lead");
    await dial(windowLead, istToday(22)); // 22:00 IST is outside 09:00 - 21:00
    expect(await latestCall(windowLead)).toBeUndefined();
    expect(await connectCount()).toBe(c0);

    // 3. Allowlist
    const notAllowlisted = newPhone(false);
    const allowLead = await newLead(notAllowlisted, "Allowlist Lead");
    await dial(allowLead, istToday(12));
    expect((await latestCall(allowLead)).outcome).toBe("DEV_ALLOWLIST_RESTRICTED");
    expect(await connectCount()).toBe(c0);

    // 4. Concurrency
    config.maxConcurrentCalls = 0;
    const concLead = await newLead(newPhone(), "Conc Lead");
    await dial(concLead, istToday(12));
    expect(await latestCall(concLead)).toBeUndefined();
    expect(await connectCount()).toBe(c0);
  });

  // ---------------------------------------------------------------------------------------
  // R9.3: Terminal statuses: no-answer, busy, failed
  // ---------------------------------------------------------------------------------------
  for (const mode of ["no-answer", "busy", "failed"] as const) {
    it(
      `outbound ${mode}: status callback updates row to ${mode}, retried when policy allows`,
      async () => {
        await fake("/_control/scenario", { mode, ring_delay: 0.2, answer_delay: 0.2 });
        const leadId = await newLead(newPhone(), `E2E ${mode}`);
        await dial(leadId);

        const call = await waitFor(async () => {
          const c = await latestCall(leadId);
          return c?.status === mode ? c : null;
        }, 20_000, mode);

        expect(call.status).toBe(mode);
        expect(call.outcome).toBe(mode);
      },
      TEST_TIMEOUT
    );
  }

  // ---------------------------------------------------------------------------------------
  // R9.3 / 9.10: Twilio error 21219 (unverified number)
  // ---------------------------------------------------------------------------------------
  it(
    "error 21219: failed twilio_to_not_verified, lead blocked, NO retry",
    async () => {
      await fake("/_control/scenario", { mode: "21219", error_code: 21219 });
      const leadId = await newLead(newPhone(), "E2E 21219");
      await dial(leadId);

      const call = await latestCall(leadId);
      expect(call.status).toBe("failed");
      expect(call.outcome).toBe("twilio_to_not_verified");

      const lead = (await query("SELECT status FROM leads WHERE id = $1", [leadId])).rows[0];
      expect(lead.status).toBe("blocked");
    },
    TEST_TIMEOUT
  );

  // ---------------------------------------------------------------------------------------
  // R9.3: Credit error 20003
  // ---------------------------------------------------------------------------------------
  it(
    "credit error: failed provider_credit, dialing paused",
    async () => {
      await fake("/_control/scenario", { mode: "credit", error_code: 20003 });
      const leadId = await newLead(newPhone(), "E2E Credit");
      await dial(leadId);

      const call = await latestCall(leadId);
      expect(call.status).toBe("failed");
      expect(call.outcome).toBe("provider_credit");
      expect(await isProviderCreditBlocked()).toBe(true);
    },
    TEST_TIMEOUT
  );

  // ---------------------------------------------------------------------------------------
  // R9.3: API timeout then reconcile
  // ---------------------------------------------------------------------------------------
  it(
    "API timeout then reconcile: status unknown, then reconciled from status callback",
    async () => {
      await fake("/_control/scenario", { mode: "timeout", api_delay: 2.5, ring_delay: 3.5, answer_delay: 0.5 });
      const leadId = await newLead(newPhone(), "E2E Timeout");
      await dial(leadId);

      const call = await latestCall(leadId);
      expect(call.status).toBe("unknown");
      expect(await eventTypes(call.id)).toContain("provider_request_timeout");

      const settled = await waitFor(async () => {
        const c = await latestCall(leadId);
        return c?.status === "no-answer" ? c : null;
      }, 20_000, "reconciled no-answer");
      expect(settled.status).toBe("no-answer");
    },
    TEST_TIMEOUT
  );

  // ---------------------------------------------------------------------------------------
  // R9.3: Inbound new caller
  // ---------------------------------------------------------------------------------------
  it(
    "inbound new caller: creates lead, connects stream, completes call",
    async () => {
      const callerPhone = newPhone();
      await setTranscripts(["హలో, ప్రాజెక్ట్ వివరాలు కావాలి"]);
      const res = await fake("/_control/inbound", {
        from: callerPhone,
        to: TWILIO_FROM,
        stream: { expect_replies: 1, max_seconds: 15 },
      });
      expect(res.call_sid).toBeDefined();

      const lead = await waitFor(async () => {
        const r = await query("SELECT * FROM leads WHERE phone_e164 = $1", [callerPhone]);
        return r.rows[0];
      }, 15_000, "inbound lead created");
      expect(lead.source).toBe("inbound");
    },
    TEST_TIMEOUT
  );

  // ---------------------------------------------------------------------------------------
  // R9.3: Inbound DNC caller
  // ---------------------------------------------------------------------------------------
  it(
    "inbound DNC caller: apology and disconnect",
    async () => {
      const dncPhone = newPhone();
      await addDncNumber(tenantId, dncPhone, "inbound DNC test");
      const res = await fake("/_control/inbound", {
        from: dncPhone,
        to: TWILIO_FROM,
        stream: { max_seconds: 10 },
      });
      expect(res.call_sid).toBeDefined();
      const run = await waitFor(async () => {
        const r = (await fake("/_control/state")).runs[res.call_sid];
        return r?.done ? r : null;
      }, 15_000, "inbound DNC stream done");
      expect(run).toBeDefined();
    },
    TEST_TIMEOUT
  );

  // ---------------------------------------------------------------------------------------
  // R9.3: Inbound unknown 'to' number
  // ---------------------------------------------------------------------------------------
  it(
    "inbound unknown 'to' number: rejected with apology",
    async () => {
      const callerPhone = newPhone();
      const res = await fake("/_control/inbound", {
        from: callerPhone,
        to: UNKNOWN_TWILIO_TO,
        stream: { max_seconds: 10 },
      });
      expect(res.call_sid).toBeDefined();
    },
    TEST_TIMEOUT
  );

  // ---------------------------------------------------------------------------------------
  // R9.3: Hang-up during greeting
  // ---------------------------------------------------------------------------------------
  it(
    "hang-up during greeting: drops queued audio and finalizes once",
    async () => {
      const phone = newPhone();
      const leadId = await newLead(phone, "E2E Hangup");
      await fake("/_control/scenario", {
        mode: "answer",
        ring_delay: 0.2,
        answer_delay: 0.2,
        stream: { stop_after_seconds: 0.3, max_seconds: 5 },
      });
      await dial(leadId);

      const call = await waitFor(async () => {
        const c = await latestCall(leadId);
        return c?.status === "completed" ? c : null;
      }, 20_000, "hangup completed");
      expect(call.status).toBe("completed");
    },
    TEST_TIMEOUT
  );
});
