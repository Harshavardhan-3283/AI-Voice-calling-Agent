import { describe, it, expect, beforeAll, afterAll } from "vitest";
import request from "supertest";
import app from "../app";
import { query, pool } from "../db/index";
import { config } from "../config";
import { isNumberDnc, addDncNumber } from "../services/dncService";
import { enqueueCrmEvent, deliverPendingCrmEvents } from "../services/crmOutboxService";

const SERVICE_KEY = "test-service-key-leads-dnc";
const CRM_ORG_ID = `crm_org_leads_${Date.now()}`;
let tenantId: string;

describe("Service API: Leads intake, DNC sync and Outbox (Prompt 28)", () => {
  beforeAll(async () => {
    config.voiceServiceKey = SERVICE_KEY;

    // Create test tenant
    const tRes = await query<{ id: string }>(
      `INSERT INTO tenants (name) VALUES ('Prompt 28 Test Tenant') RETURNING id`
    );
    tenantId = tRes.rows[0].id;

    // Link CRM org
    await query(
      `INSERT INTO crm_links (crm_org_id, tenant_id) VALUES ($1, $2) ON CONFLICT DO NOTHING`,
      [CRM_ORG_ID, tenantId]
    );

    // Create a mock active business profile for tenant
    const bpRes = await query<{ id: string }>(
      `
      INSERT INTO business_profile_versions (
        tenant_id, crm_org_id, version, company_name_en, company_name_te, agent_name
      ) VALUES ($1, $2, 1, 'Test Builder', 'టెస్ట్ బిల్డర్', 'మాయ')
      RETURNING id
      `,
      [tenantId, CRM_ORG_ID]
    );
    await query(
      `UPDATE tenants SET active_profile_version_id = $1 WHERE id = $2`,
      [bpRes.rows[0].id, tenantId]
    );
  });

  afterAll(async () => {
    await query(`DELETE FROM crm_events_outbox WHERE crm_org_id = $1`, [CRM_ORG_ID]);
    await query(`DELETE FROM crm_links WHERE crm_org_id = $1`, [CRM_ORG_ID]);
    await query(`DELETE FROM tenants WHERE id = $1`, [tenantId]);
  });

  it("POST /service/leads: rejects unauthenticated requests", async () => {
    const res = await request(app)
      .post("/service/leads")
      .send({ phone: "+919876543210" });
    expect(res.status).toBe(403);
  });

  it("POST /service/dnc: adds and removes numbers on DNC list", async () => {
    const testPhone = "+919876599999";

    // 1. Add to DNC
    const addRes = await request(app)
      .post("/service/dnc")
      .set("X-Service-Key", SERVICE_KEY)
      .set("X-Crm-Org-Id", CRM_ORG_ID)
      .send({ phone: testPhone, action: "add", reason: "Customer requested DNC" });

    expect(addRes.status).toBe(200);
    expect(addRes.body.action).toBe("add");
    expect(await isNumberDnc(tenantId, testPhone)).toBe(true);

    // 2. Remove from DNC
    const remRes = await request(app)
      .post("/service/dnc")
      .set("X-Service-Key", SERVICE_KEY)
      .set("X-Crm-Org-Id", CRM_ORG_ID)
      .send({ phone: testPhone, action: "remove", reason: "Consent given back" });

    expect(remRes.status).toBe(200);
    expect(remRes.body.action).toBe("remove");
    expect(await isNumberDnc(tenantId, testPhone)).toBe(false);
  });

  it("POST /service/leads: skips calling if phone is on DNC list", async () => {
    const dncPhone = "+919876588888";
    await addDncNumber(tenantId, dncPhone, "Blocked in test");

    const res = await request(app)
      .post("/service/leads")
      .set("X-Service-Key", SERVICE_KEY)
      .set("X-Crm-Org-Id", CRM_ORG_ID)
      .send({
        phone: dncPhone,
        name: "DNC Lead",
        crm_lead_id: "lead_dnc_test",
        consent: {
          consent_text: "I agree",
          consent_hash: "hash123",
          timestamp: new Date().toISOString(),
        },
      });

    expect(res.status).toBe(200);
    expect(res.body.status).toBe("skipped");
    expect(res.body.reason).toBe("dnc");
  });

  it("POST /service/leads: records consent in consent_logs table", async () => {
    const leadPhone = "+919876577777";
    const consentHash = "sha256_mock_hash_for_consent";

    await request(app)
      .post("/service/leads")
      .set("X-Service-Key", SERVICE_KEY)
      .set("X-Crm-Org-Id", CRM_ORG_ID)
      .send({
        phone: leadPhone,
        name: "Consent Lead",
        crm_lead_id: "lead_consent_test",
        consent: {
          consent_text: "Consent for test",
          consent_hash: consentHash,
          timestamp: new Date().toISOString(),
          ip_hash: "ip_hash_abc",
        },
      });

    const logs = await query<{ source: string; consent_text: string }>(
      `SELECT source, consent_text FROM consent_logs WHERE tenant_id = $1 ORDER BY created_at DESC LIMIT 1`,
      [tenantId]
    );

    expect(logs.rows.length).toBe(1);
    expect(logs.rows[0].source).toBe("crm_website");
    expect(logs.rows[0].consent_text).toBe("Consent for test");
  });

  it("crmOutboxService: enqueues and records CRM webhook event", async () => {
    const eventId = await enqueueCrmEvent(
      tenantId,
      CRM_ORG_ID,
      "call.completed",
      { crm_lead_id: "lead_123", outcome: "APPOINTMENT_BOOKED" }
    );

    expect(eventId).toBeDefined();

    const outboxRows = await query<{ status: string; event_type: string }>(
      `SELECT status, event_type FROM crm_events_outbox WHERE id = $1`,
      [eventId]
    );

    expect(outboxRows.rows.length).toBe(1);
    expect(outboxRows.rows[0].status).toBe("pending");
    expect(outboxRows.rows[0].event_type).toBe("call.completed");
  });
});
