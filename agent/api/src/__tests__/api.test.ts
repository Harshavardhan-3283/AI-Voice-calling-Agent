import { describe, it, expect, beforeAll, afterAll } from "vitest";
import request from "supertest";
import app from "../app";
import { query, pool } from "../db/index";
import { seed } from "../db/seed";
import { config } from "../config";
import { redis } from "../db/redis";

describe("API Endpoints Integration Tests", () => {
  const apiKey = config.webhookApiKey;
  const internalToken = config.internalApiToken;
  const telephonySecret = config.telephonyWebhookSecret;
  let testLeadId: string;
  let testCallId: string;

  beforeAll(async () => {
    await seed();
    // Clean test numbers
    await query("DELETE FROM dnc_numbers WHERE phone_e164 IN ($1, $2, $3, $4)", [
      "+919876500001",
      "+919876500002",
      "+919876500003",
      "+919988771122",
    ]);
    await query("DELETE FROM leads WHERE phone_e164 IN ($1, $2, $3, $4)", [
      "+919876500001",
      "+919876500002",
      "+919876500003",
      "+919988771122",
    ]);
  });

  afterAll(async () => {
    await pool.end();
    redis.disconnect();
  });

  describe("GET /health", () => {
    it("returns 200 with ok status for postgres and redis", async () => {
      const res = await request(app).get("/health");
      expect(res.status).toBe(200);
      expect(res.body.status).toBe("ok");
      expect(res.body.services.postgres).toBe("up");
      expect(res.body.services.redis).toBe("up");
    });
  });

  describe("POST /webhooks/leads", () => {
    it("rejects request without valid API key header", async () => {
      const res = await request(app)
        .post("/webhooks/leads")
        .send({ name: "Test Lead", phone: "9876500001" });
      expect(res.status).toBe(401);
      expect(res.body.error).toBe("UNAUTHORIZED");
    });

    it("rejects invalid phone numbers with 400", async () => {
      const res = await request(app)
        .post("/webhooks/leads")
        .set("x-api-key", apiKey)
        .send({ name: "Invalid Phone Lead", phone: "12345" });
      expect(res.status).toBe(400);
      expect(res.body.error).toBe("INVALID_PHONE_NUMBER");
    });

    it("creates lead and enqueues dial job with valid API key", async () => {
      const res = await request(app)
        .post("/webhooks/leads")
        .set("x-api-key", apiKey)
        .send({
          name: "Suresh Varma",
          phone: "9876500001",
          project: "Aparna Cyber Heights",
          source: "magicbricks",
        });

      expect(res.status).toBe(201);
      expect(res.body.success).toBe(true);
      expect(res.body.lead.phone_e164).toBe("+919876500001");
      expect(res.body.jobId).toBeDefined();

      testLeadId = res.body.lead.id;

      // Seed a test call record linked to this lead for subsequent call tests
      const callRes = await query<{ id: string }>(
        `INSERT INTO calls (tenant_id, lead_id, status)
         VALUES ($1, $2, 'queued') RETURNING id`,
        [config.defaultTenantId, testLeadId]
      );
      testCallId = callRes.rows[0].id;
    });

    it("rejects duplicate lead submission within 24 hours", async () => {
      const res = await request(app)
        .post("/webhooks/leads")
        .set("x-api-key", apiKey)
        .send({
          name: "Suresh Varma Duplicate",
          phone: "9876500001",
        });

      expect(res.status).toBe(409);
      expect(res.body.error).toBe("DUPLICATE_LEAD_24H");
    });
  });

  describe("POST /leads/upload", () => {
    it("rejects CSV upload without API key header", async () => {
      const res = await request(app)
        .post("/leads/upload")
        .set("Content-Type", "text/csv")
        .send("name,phone,project\nTest,9876500002,Aparna");
      expect(res.status).toBe(401);
    });

    it("processes a raw CSV string of leads with consent_source", async () => {
      const csvData = `name,phone,project,consent_source
Anitha Reddy,9876500002,Aparna Cyber Heights,housing_ad
Kiran Rao,9876500003,Aparna Cyber Heights,`;

      const res = await request(app)
        .post("/leads/upload")
        .set("x-api-key", apiKey)
        .set("Content-Type", "text/csv")
        .send(csvData);

      expect(res.status).toBe(200);
      expect(res.body.success).toBe(true);
      expect(res.body.summary.created).toBe(2);
      expect(res.body.summary.errors.length).toBe(0);

      // Verify that row with missing consent_source falls back to tenant_claimed_csv
      const consentRes = await query<{ source: string }>(
        "SELECT source FROM consent_logs WHERE lead_id = $1",
        [res.body.summary.leads[1].id]
      );
      expect(consentRes.rows[0].source).toBe("tenant_claimed_csv");
    });
  });

  describe("GET /calls and GET /calls/:id", () => {
    it("requires an API key (call records contain phone numbers and transcripts)", async () => {
      expect((await request(app).get("/calls")).status).toBe(401);
      expect((await request(app).get(`/calls/${testCallId}`)).status).toBe(401);
    });

    it("lists queued calls with lead details", async () => {
      const res = await request(app).get("/calls").set("x-api-key", apiKey);
      expect(res.status).toBe(200);
      expect(res.body.success).toBe(true);
      expect(Array.isArray(res.body.calls)).toBe(true);
      expect(res.body.total).toBeGreaterThanOrEqual(1);
    });

    it("fetches single call details by ID", async () => {
      expect(testLeadId).toBeDefined();
      const res = await request(app).get(`/calls/${testCallId}`).set("x-api-key", apiKey);
      expect(res.status).toBe(200);
      expect(res.body.success).toBe(true);
      expect(res.body.call.id).toBe(testCallId);
      expect(res.body.call.lead_name).toBe("Suresh Varma");
      expect(Array.isArray(res.body.call.events)).toBe(true);
    });
  });

  describe("Internal Call Endpoints & Auth", () => {
    it("rejects internal event logging without INTERNAL_API_TOKEN", async () => {
      const res = await request(app)
        .post(`/internal/calls/${testCallId}/events`)
        .send({ type: "turn_latency", payload: { latency_ms: 500 } });

      expect(res.status).toBe(401);
      expect(res.body.error).toBe("UNAUTHORIZED");
    });

    it("logs a call event when valid INTERNAL_API_TOKEN is provided", async () => {
      const res = await request(app)
        .post(`/internal/calls/${testCallId}/events`)
        .set("x-internal-token", internalToken)
        .send({
          type: "turn_latency",
          payload: {
            turn_index: 1,
            user_speech_ended_ms: 1200,
            first_audio_byte_ms: 1980,
            latency_ms: 780,
          },
        });

      expect(res.status).toBe(201);
      expect(res.body.success).toBe(true);
      expect(res.body.event.type).toBe("turn_latency");
    });

    it("rejects internal outcome update without INTERNAL_API_TOKEN", async () => {
      const res = await request(app)
        .post(`/internal/calls/${testCallId}/outcome`)
        .send({ status: "completed", outcome: "interested" });

      expect(res.status).toBe(401);
    });

    it("updates call outcome with valid INTERNAL_API_TOKEN", async () => {
      const res = await request(app)
        .post(`/internal/calls/${testCallId}/outcome`)
        .set("x-internal-token", internalToken)
        .send({
          status: "completed",
          outcome: "site_visit_booked",
          duration_seconds: 145,
          transcript: [
            { role: "agent", text: "Namaskaram andi! Nenu Maya ni..." },
            { role: "user", text: "Ha cheppandi, 3 BHK pricing entha?" },
          ],
          cost_stt: 0.012,
          cost_llm: 0.025,
          cost_tts: 0.018,
          cost_telephony: 0.05,
        });

      expect(res.status).toBe(200);
      expect(res.body.success).toBe(true);
      expect(res.body.call.outcome).toBe("site_visit_booked");
      expect(res.body.call.duration_seconds).toBe(145);
    });

    it("updates and retrieves lead profile via /internal/calls/:id/profile and /internal/leads/:id/profile", async () => {
      const profileData = {
        profile: {
          bhk: 3,
          budget_max_lakhs: 140,
          timeline_months: 2,
          loan_needed: "yes",
          visit_intent: "yes",
          history: [
            { turn: 1, field: "bhk", value: 3, caller_words: "3 BHK" },
          ],
        },
        score: "HOT",
        score_reasons: ["site visit booked"],
        last_summary: "Lead Suresh Varma is scored as HOT. Looking for 3 BHK. Maximum budget is 140 Lakhs.",
      };

      const postRes = await request(app)
        .post(`/internal/calls/${testCallId}/profile`)
        .set("x-internal-token", internalToken)
        .send(profileData);

      expect(postRes.status).toBe(200);
      expect(postRes.body.success).toBe(true);
      expect(postRes.body.lead.score).toBe("HOT");
      expect(postRes.body.lead.profile.bhk).toBe(3);

      const getLeadRes = await request(app)
        .get(`/internal/leads/${testLeadId}/profile`)
        .set("x-internal-token", internalToken);

      expect(getLeadRes.status).toBe(200);
      expect(getLeadRes.body.success).toBe(true);
      expect(getLeadRes.body.lead.score).toBe("HOT");
      expect(getLeadRes.body.lead.profile.budget_max_lakhs).toBe(140);
      expect(getLeadRes.body.lead.last_summary).toContain("Looking for 3 BHK.");

      const getCallProfileRes = await request(app)
        .get(`/internal/calls/${testCallId}/profile`)
        .set("x-internal-token", internalToken);

      expect(getCallProfileRes.status).toBe(200);
      expect(getCallProfileRes.body.lead.score).toBe("HOT");
    });

    it("fetches call context with valid INTERNAL_API_TOKEN", async () => {
      const res = await request(app)
        .get(`/internal/calls/${testCallId}/context`)
        .set("x-internal-token", internalToken);

      expect(res.status).toBe(200);
      expect(res.body.call_id).toBe(testCallId);
      expect(res.body.lead_name).toBeDefined();
      expect(res.body.project).toBeDefined();
      expect(res.body.company_name).toBeDefined();
      expect(res.body.agent_name).toBeDefined();
      expect(res.body.system_prompt).toBeDefined();
      expect(res.body.lead_source).toBeDefined();
      expect(res.body.greeting_templates).toBeDefined();
      expect(res.body.greeting_templates.website).toBeDefined();
      expect(res.body.project_facts).toMatch(/వెన్నెల హైట్స్|Vennela Heights/);
    });

    it("rejects context fetch without token", async () => {
      const res = await request(app).get(`/internal/calls/${testCallId}/context`);
      expect(res.status).toBe(401);
    });

    it("records a tool action and updates lead status", async () => {
      const res = await request(app)
        .post(`/internal/calls/${testCallId}/actions`)
        .set("x-internal-token", internalToken)
        .send({
          action: "site_visit_booked",
          payload: { date: "Saturday", time_slot: "11:00 AM" },
        });

      expect(res.status).toBe(200);
      expect(res.body.success).toBe(true);
      expect(res.body.action).toBe("site_visit_booked");

      // Verify event was written
      const eventsRes = await query<{ type: string }>(
        "SELECT type FROM call_events WHERE call_id = $1 AND type = 'site_visit_booked'",
        [testCallId]
      );
      expect(eventsRes.rows.length).toBeGreaterThanOrEqual(1);

      // Verify lead status updated to converted
      const leadRes = await query<{ status: string }>(
        "SELECT status FROM leads WHERE id = $1",
        [testLeadId]
      );
      expect(leadRes.rows[0].status).toBe("converted");
    });

    it("dnc_requested action updates lead and registers phone in dnc_numbers immediately", async () => {
      const res = await request(app)
        .post(`/internal/calls/${testCallId}/actions`)
        .set("x-internal-token", internalToken)
        .send({
          action: "dnc_requested",
          payload: { reason: "Caller explicitly requested DNC during conversation" },
        });

      expect(res.status).toBe(200);

      // Verify lead status is dnc
      const leadRes = await query<{ status: string }>(
        "SELECT status FROM leads WHERE id = $1",
        [testLeadId]
      );
      expect(leadRes.rows[0].status).toBe("dnc");

      // Verify number is added to dnc_numbers
      const dncRes = await query<{ phone_e164: string }>(
        "SELECT phone_e164 FROM dnc_numbers WHERE phone_e164 = '+919876500001'",
        []
      );
      expect(dncRes.rows.length).toBeGreaterThanOrEqual(1);
    });

    it("creates a test call for browser testing via POST /internal/test-calls", async () => {
      const res = await request(app)
        .post("/internal/test-calls")
        .set("x-internal-token", internalToken)
        .send({
          name: "Playground Test User",
          phone: "+919999999999",
          project_interest: "Vennela Heights",
        });

      expect(res.status).toBe(201);
      expect(res.body.call_id).toBeDefined();
      expect(res.body.room_name).toContain(res.body.call_id);

      // Verify call exists in DB
      const callCheck = await query<{ id: string }>(
        "SELECT id FROM calls WHERE id = $1",
        [res.body.call_id]
      );
      expect(callCheck.rows.length).toBe(1);
    }, 15_000);

    it("creates a test call using lead_name via POST /internal/test-calls", async () => {
      const res = await request(app)
        .post("/internal/test-calls")
        .set("x-internal-token", internalToken)
        .send({
          lead_name: "Suresh Reddy",
          phone: "+919999988888",
          project: "Vennela Heights",
        });

      expect(res.status).toBe(201);
      expect(res.body.call_id).toBeDefined();

      const leadCheck = await query<{ name: string; name_telugu: string }>(
        "SELECT name, name_telugu FROM leads WHERE id = (SELECT lead_id FROM calls WHERE id = $1)",
        [res.body.call_id]
      );
      expect(leadCheck.rows.length).toBe(1);
      expect(leadCheck.rows[0].name).toBe("Suresh Reddy");
      expect(leadCheck.rows[0].name_telugu).toBeDefined();
    });
  });

  describe("POST /dnc and GET /dnc Auth & Behavior", () => {
    it("rejects DNC access without API key", async () => {
      const res = await request(app).post("/dnc").send({ phone: "9988771122" });
      expect(res.status).toBe(401);

      const getRes = await request(app).get("/dnc");
      expect(getRes.status).toBe(401);
    });

    it("adds a number to DNC list with API key", async () => {
      const res = await request(app)
        .post("/dnc")
        .set("x-api-key", apiKey)
        .send({
          phone: "9988771122",
          reason: "Customer opted out via support portal",
        });

      expect(res.status).toBe(201);
      expect(res.body.dnc.phone_e164).toBe("+919988771122");
    });

    it("lists DNC numbers with API key", async () => {
      const res = await request(app).get("/dnc").set("x-api-key", apiKey);
      expect(res.status).toBe(200);
      expect(res.body.success).toBe(true);
      expect(res.body.count).toBeGreaterThanOrEqual(1);
    });
  });

  describe("POST /webhooks/telephony/status", () => {
    it("rejects telephony callback without secret header", async () => {
      const res = await request(app)
        .post("/webhooks/telephony/status")
        .send({ provider_call_id: "prov_123", status: "ringing" });
      expect(res.status).toBe(401);
    });

    it("updates call status idempotently", async () => {
      const providerCallId = `test_prov_${Date.now()}`;
      await query("UPDATE calls SET status = 'queued', provider_call_id = $1 WHERE id = $2", [
        providerCallId,
        testCallId,
      ]);

      // First callback: ringing
      const res1 = await request(app)
        .post("/webhooks/telephony/status")
        .set("x-telephony-secret", telephonySecret)
        .send({ provider_call_id: providerCallId, status: "ringing" });

      expect(res1.status).toBe(200);
      expect(res1.body.status).toBe("ringing");

      // Duplicate callback: ringing (should be ignored gracefully)
      const resDuplicate = await request(app)
        .post("/webhooks/telephony/status")
        .set("x-telephony-secret", telephonySecret)
        .send({ provider_call_id: providerCallId, status: "ringing" });

      expect(resDuplicate.status).toBe(200);
      expect(resDuplicate.body.message).toContain("ignored");

      // Status transition: answered
      const res2 = await request(app)
        .post("/webhooks/telephony/status")
        .set("x-telephony-secret", telephonySecret)
        .send({ provider_call_id: providerCallId, status: "answered" });

      expect(res2.status).toBe(200);
      expect(res2.body.status).toBe("answered");
    });
  });
});
