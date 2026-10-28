import { describe, it, expect, beforeAll, afterAll } from "vitest";
import request from "supertest";
import app from "../app";
import { query, pool } from "../db/index";
import { config } from "../config";
import { getCallContext } from "../services/callService";

const KEY = "svc-test-training-concept-key";
const ORG_ID = `crm_org_edu_${Date.now()}`;

describe("CRM Training Room Dynamic Concept Sync", () => {
  let prevKey: string;
  let testTenantId: string;
  let testLeadId: string;
  let testCallId: string;

  beforeAll(async () => {
    prevKey = config.voiceServiceKey;
    (config as any).voiceServiceKey = KEY;

    // Create a fresh tenant and CRM link
    const tRes = await query<{ id: string }>(
      "INSERT INTO tenants (name, external_ref) VALUES ($1, $2) RETURNING id",
      ["Demo College", ORG_ID]
    );
    testTenantId = tRes.rows[0].id;
    await query("INSERT INTO crm_links (crm_org_id, tenant_id) VALUES ($1, $2)", [ORG_ID, testTenantId]);

    // Create a test lead
    const lRes = await query<{ id: string }>(
      `INSERT INTO leads (tenant_id, name, phone_e164, source, status)
       VALUES ($1, 'విజయ్ కుమార్', '+919876543210', 'website', 'pending') RETURNING id`,
      [testTenantId]
    );
    testLeadId = lRes.rows[0].id;

    // Create an initial call
    const cRes = await query<{ id: string }>(
      `INSERT INTO calls (tenant_id, lead_id, status, source)
       VALUES ($1, $2, 'queued', 'crm_instant') RETURNING id`,
      [testTenantId, testLeadId]
    );
    testCallId = cRes.rows[0].id;
  });

  afterAll(async () => {
    (config as any).voiceServiceKey = prevKey;
    await query("DELETE FROM calls WHERE id = $1", [testCallId]);
    await query("DELETE FROM leads WHERE id = $1", [testLeadId]);
    await query("DELETE FROM agents WHERE tenant_id = $1", [testTenantId]);
    await query("DELETE FROM crm_links WHERE crm_org_id = $1", [ORG_ID]);
    await query("DELETE FROM tenants WHERE id = $1", [testTenantId]);
  });

  it("synchronizes custom business concept from Training Room via POST /service/training-concept", async () => {
    const conceptText = `మేము శ్రీ చైతన్య ఐఐటీ అకాడమీ. ఇంటర్మీడియట్ విద్యార్థుల కోసం జేఈఈ మరియు నీట్ కోచింగ్ అందిస్తున్నాము.
ప్రతి ఆదివారం ఉచిత డెమో క్లాసులు మరియు స్కాలర్‌షిప్ పరీక్షలు ఉంటాయి. హాస్టల్ సదుపాయం కూడా కలదు.`;

    const res = await request(app)
      .post("/service/training-concept")
      .set("X-Service-Key", KEY)
      .set("X-Crm-Org-Id", ORG_ID)
      .send({
        company_name: "శ్రీ చైతన్య ఐఐటీ అకాడమీ",
        business_type: "జేఈఈ & నీట్ కోచింగ్",
        agent_name: "మాయ",
        concept: conceptText,
      });

    expect(res.status).toBe(200);
    expect(res.body.success).toBe(true);
    expect(res.body.company_name).toBe("శ్రీ చైతన్య ఐఐటీ అకాడమీ");

    // Verify DB update
    const agentRes = await query<any>("SELECT * FROM agents WHERE tenant_id = $1", [testTenantId]);
    expect(agentRes.rows.length).toBe(1);
    const agent = agentRes.rows[0];

    expect(agent.company_name).toBe("శ్రీ చైతన్య ఐఐటీ అకాడమీ");
    expect(agent.project_name).toBe("జేఈఈ & నీట్ కోచింగ్");
    expect(agent.project_facts).toBe(conceptText);
    expect(agent.system_prompt).toContain("శ్రీ చైతన్య ఐఐటీ అకాడమీ");
    expect(agent.system_prompt).toContain("STRICT TELUGU SCRIPT ONLY");
  });

  it("getCallContext dynamically returns the Training Room concept instead of hardcoded Vennela Heights", async () => {
    const ctx = await getCallContext(testCallId);

    expect(ctx).not.toBeNull();
    if (!ctx) return;

    expect(ctx.company_name).toBe("శ్రీ చైతన్య ఐఐటీ అకాడమీ");
    expect(ctx.project).toBe("జేఈఈ & నీట్ కోచింగ్");
    expect(ctx.project_facts).toContain("జేఈఈ మరియు నీట్ కోచింగ్ అందిస్తున్నాము");
    expect(ctx.project_facts).not.toContain("వెన్నెల హైట్స్");
    expect(ctx.greeting_templates.default).toContain("శ్రీ చైతన్య ఐఐటీ అకాడమీ");
  });

  it("dynamically adapts when client switches to a Healthcare domain", async () => {
    const dentalConcept = `మేము స్మైల్ కేర్ డెంటల్ క్లినిక్. మా వద్ద అనుభవజ్ఞులైన దంత వైద్యులు ఉన్నారు.
ఈ వారం ఉచిత దంత పరీక్ష మరియు క్లీనింగ్ అందిస్తున్నాము. అపాయింట్‌మెంట్ ఉదయం 10 నుండి సాయంత్రం 7 వరకు అందుబాటులో ఉన్నాయి.`;

    const res = await request(app)
      .post("/service/training-concept")
      .set("X-Service-Key", KEY)
      .set("X-Crm-Org-Id", ORG_ID)
      .send({
        company_name: "స్మైల్ కేర్ డెంటల్",
        business_type: "దంత వైద్య సేవలు",
        agent_name: "మాయ",
        concept: dentalConcept,
      });

    expect(res.status).toBe(200);

    const ctx = await getCallContext(testCallId);
    expect(ctx).not.toBeNull();
    if (!ctx) return;

    expect(ctx.company_name).toBe("స్మైల్ కేర్ డెంటల్");
    expect(ctx.project).toBe("దంత వైద్య సేవలు");
    expect(ctx.project_facts).toContain("స్మైల్ కేర్ డెంటల్ క్లినిక్");
    expect(ctx.project_facts).toContain("ఉచిత దంత పరీక్ష");
    expect(ctx.greeting_templates.default).toContain("స్మైల్ కేర్ డెంటల్");
  });
});
