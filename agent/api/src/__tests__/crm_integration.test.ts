import { describe, it, expect, beforeAll, afterAll } from "vitest";
import request from "supertest";
import app from "../app";
import { query, pool } from "../db/index";
import { redis } from "../db/redis";
import { seed } from "../db/seed";
import { config } from "../config";
import { dialQueue } from "../dialer/queue";
import { getCallContext } from "../services/callService";
import { addDncNumber } from "../services/dncService";
import { createApiKey, revokeApiKey } from "../services/apiKeyService";
import { VENNELA_HEIGHTS_PROJECT_FACTS } from "../prompts/real_estate_prompt";

const CRM_TOKEN = "crm-test-token-0123456789";
const REF_A = `org_crm_test_a_${Date.now()}`;
const REF_B = `org_crm_test_b_${Date.now()}`;
const FACTS_A = "ప్రాజెక్ట్: సూర్య రెసిడెన్సీ, కొండాపూర్. 2BHK ధర 85 లక్షల నుంచి. RERA నంబర్ P02400001234.";
let phoneSeq = 0;
const phone = () => `+9196${String(Date.now() % 100000000).padStart(8, "0").slice(0, 6)}${String(++phoneSeq).padStart(2, "0")}`;

async function removeJobs(leadIds: string[]) {
  const jobs = await dialQueue.getJobs(["delayed", "waiting"]);
  for (const j of jobs) if (leadIds.includes(j.data.leadId)) await j.remove().catch(() => {});
}

describe("CRM integration API and per-client configuration", () => {
  const createdLeads: string[] = [];
  let tenantA = "";
  let tenantB = "";

  beforeAll(async () => {
    await seed();
    config.crmApiToken = CRM_TOKEN;
  });

  afterAll(async () => {
    await removeJobs(createdLeads);
    await query("DELETE FROM tenants WHERE external_ref IN ($1, $2)", [REF_A, REF_B]);
    await dialQueue.close();
    await pool.end();
    redis.disconnect();
  });

  const crm = (r: request.Test) => r.set("Authorization", `Bearer ${CRM_TOKEN}`);

  it("refuses without the CRM token, and returns 503 when the integration is not configured", async () => {
    expect((await request(app).get(`/crm/v1/tenants/${REF_A}`)).status).toBe(401);
    expect((await request(app).get(`/crm/v1/tenants/${REF_A}`).set("Authorization", "Bearer wrong")).status).toBe(401);
    config.crmApiToken = "";
    expect((await crm(request(app).get(`/crm/v1/tenants/${REF_A}`))).status).toBe(503);
    config.crmApiToken = CRM_TOKEN;
  });

  it("onboards a CRM organization with its own agent settings (A1) and updates them idempotently", async () => {
    const body = {
      name: "Surya Builders",
      agent: { agent_name: "ప్రియ", company_name: "సూర్య బిల్డర్స్", project_name: "సూర్య రెసిడెన్సీ", voice: "priya", project_facts: FACTS_A },
    };
    const r1 = await crm(request(app).put(`/crm/v1/tenants/${REF_A}`).send(body));
    expect(r1.status).toBe(200);
    tenantA = r1.body.tenant_id;
    expect(r1.body.agent.project_facts).toBe(FACTS_A);
    expect(r1.body.agent.voice).toBe("priya");

    const r2 = await crm(
      request(app).put(`/crm/v1/tenants/${REF_A}`).send({ ...body, agent: { ...body.agent, project_name: "సూర్య హైట్స్" } })
    );
    expect(r2.body.tenant_id).toBe(tenantA);
    expect(r2.body.agent.project_name).toBe("సూర్య హైట్స్");
    const agents = await query("SELECT COUNT(*)::int AS n FROM agents WHERE tenant_id = $1", [tenantA]);
    expect(agents.rows[0].n).toBe(1);

    const r3 = await crm(
      request(app).put(`/crm/v1/tenants/${REF_B}`).send({ name: "B", agent: { company_name: "B Homes", project_name: "B Towers" } })
    );
    tenantB = r3.body.tenant_id;
    expect(r3.body.agent.agent_name).toBe("మాయ");
  });

  it("rejects unknown voices and names with template braces", async () => {
    const bad1 = await crm(
      request(app).put(`/crm/v1/tenants/${REF_A}`).send({ name: "x", agent: { company_name: "c", project_name: "p", voice: "te-IN-Standard-A" } })
    );
    expect(bad1.status).toBe(400);
    const bad2 = await crm(
      request(app).put(`/crm/v1/tenants/${REF_A}`).send({ name: "x", agent: { company_name: "{lead_name}", project_name: "p" } })
    );
    expect(bad2.status).toBe(400);
  });

  it("a call for the client uses that client's project facts, never the demo project's", async () => {
    const agent = (await query("SELECT id FROM agents WHERE tenant_id = $1", [tenantA])).rows[0];
    const lead = (
      await query("INSERT INTO leads (tenant_id, name, phone_e164) VALUES ($1, 'Ctx', $2) RETURNING id", [tenantA, phone()])
    ).rows[0];
    const call = (
      await query("INSERT INTO calls (tenant_id, lead_id, agent_id, status) VALUES ($1, $2, $3, 'completed') RETURNING id", [
        tenantA,
        lead.id,
        agent.id,
      ])
    ).rows[0];
    const ctx = await getCallContext(call.id);
    expect(ctx.project_facts).toBe(FACTS_A);
    expect(ctx.project).toBe("సూర్య హైట్స్");
    expect(ctx.company_name).toBe("సూర్య బిల్డర్స్");
    expect(ctx.project_facts).not.toBe(VENNELA_HEIGHTS_PROJECT_FACTS);
  });

  it("dials a CRM lead (C6): 404 before onboarding, 202 queued, idempotent repeat, 403 for DNC", async () => {
    const notOnboarded = await crm(
      request(app).post("/crm/v1/dial").send({
        organization_ref: "org_unknown_xyz",
        crm_lead_id: "lead_1",
        name: "N",
        phone: phone(),
        consent_text: "Website form consent",
      })
    );
    expect(notOnboarded.status).toBe(404);

    const p = phone();
    const dial = {
      organization_ref: REF_A,
      crm_lead_id: `crm_lead_${Date.now()}`,
      name: "Ravi",
      phone: p,
      consent_text: "Website form consent (checkbox) for a call about Surya Residency",
    };
    const r1 = await crm(request(app).post("/crm/v1/dial").send(dial));
    expect(r1.status).toBe(202);
    createdLeads.push(r1.body.lead_id);
    const lead = (await query("SELECT tenant_id, external_ref, status FROM leads WHERE id = $1", [r1.body.lead_id])).rows[0];
    expect(lead).toEqual({ tenant_id: tenantA, external_ref: dial.crm_lead_id, status: "pending" });
    const consent = await query("SELECT source FROM consent_logs WHERE lead_id = $1", [r1.body.lead_id]);
    expect(consent.rows[0].source).toBe("crm");
    expect(await dialQueue.getJob(r1.body.lead_id)).toBeTruthy();

    const r2 = await crm(request(app).post("/crm/v1/dial").send(dial));
    expect(r2.status).toBe(200);
    expect(r2.body).toMatchObject({ status: "already_queued", duplicate: true, lead_id: r1.body.lead_id });

    const dncPhone = phone();
    await addDncNumber(tenantA, dncPhone, "test");
    const r3 = await crm(
      request(app).post("/crm/v1/dial").send({ ...dial, crm_lead_id: `${dial.crm_lead_id}_dnc`, phone: dncPhone })
    );
    expect(r3.status).toBe(403);
    expect(r3.body.error).toBe("DNC_BLOCKED");
  });

  it("per-client API keys (A2): the key fixes the tenant; other tenants and revoked keys are refused", async () => {
    const keyA = await createApiKey(tenantA, "website");
    const stored = await query("SELECT key_hash FROM api_keys WHERE id = $1", [keyA.id]);
    expect(stored.rows[0].key_hash).not.toContain(keyA.key); // only the hash is stored

    const lead = await request(app)
      .post("/webhooks/leads")
      .set("x-api-key", keyA.key)
      .send({ name: "Web Lead", phone: phone(), source: "website", consent_text: "form consent" });
    expect(lead.status).toBe(201);
    createdLeads.push(lead.body.lead.id);
    expect(lead.body.lead.tenant_id).toBe(tenantA);

    const spoof = await request(app)
      .post("/webhooks/leads")
      .set("x-api-key", keyA.key)
      .set("x-tenant-id", tenantB)
      .send({ name: "Spoof", phone: phone(), consent_text: "x" });
    expect(spoof.status).toBe(403);

    const calls = await request(app).get("/calls").set("x-api-key", keyA.key);
    expect(calls.status).toBe(200);
    for (const c of calls.body.calls) expect(c.tenant_id).toBe(tenantA);

    await revokeApiKey(keyA.key_prefix);
    const revoked = await request(app).get("/calls").set("x-api-key", keyA.key);
    expect(revoked.status).toBe(401);
  });
});
