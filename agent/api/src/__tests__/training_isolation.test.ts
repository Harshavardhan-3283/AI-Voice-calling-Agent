import { describe, it, expect, vi, beforeEach } from "vitest";
import { buildDynamicBusinessSystemPrompt } from "../prompts/dynamic_business_prompt";
import { buildProfileSystemPrompt } from "../prompts/real_estate_prompt";

const dbMocks = vi.hoisted(() => ({
  query: vi.fn(),
  withTransaction: vi.fn(),
}));

vi.mock("../db/index", () => ({
  query: dbMocks.query,
  withTransaction: dbMocks.withTransaction,
  pool: { end: vi.fn() },
}));

vi.mock("../dialer/queue", () => ({
  DIAL_QUEUE_NAME: "dial-lead",
  dialQueue: { add: vi.fn(), getJob: vi.fn(), close: vi.fn() },
  enqueueDialLead: vi.fn(),
  enqueueCallback: vi.fn(),
  removeCallbackJob: vi.fn(),
}));

vi.mock("../services/dncService", () => ({
  isNumberDnc: vi.fn().mockResolvedValue(false),
  addDncNumber: vi.fn(),
}));

vi.mock("../services/telephonyStatusService", () => ({
  talkSeconds: vi.fn().mockReturnValue(0),
}));

vi.mock("../services/transliterationService", () => ({
  transliterateToTelugu: vi.fn().mockResolvedValue(null),
}));

vi.mock("../services/businessProfileService", async (orig) => {
  const actual = await orig<typeof import("../services/businessProfileService")>();
  return {
    ...actual,
    seedDemoBusinessProfile: vi.fn(),
  };
});

vi.mock("../dialer/dispatch", async (orig) => {
  const actual = await orig<typeof import("../dialer/dispatch")>();
  return {
    ...actual,
    findPrimaryAgent: vi.fn().mockResolvedValue({
      id: "agent-shared-1",
      name: "SharedAgent",
      voice: "kavitha_te_conversation",
      system_prompt: "shared",
      project_name: "SharedProject",
      company_name: "SharedCompany",
    }),
    getDialBlockReason: vi.fn().mockResolvedValue(null),
    resolveProviderOrNull: vi.fn().mockReturnValue({
      name: "fake",
      startOutboundCall: vi.fn().mockResolvedValue({ providerCallId: "prov-1" }),
      hangup: vi.fn(),
    }),
    dispatchOutboundCall: vi.fn().mockResolvedValue("placed"),
  };
});

import { saveTrainingConcept } from "../services/trainingConceptService";
import { placeInstantCall } from "../services/instantCallService";
import { getCallContext } from "../services/callService";
import { evaluateDialGate } from "../dialer/gate";
import { processCallbackJob } from "../dialer/worker";
import { startStreamCall } from "../services/streamStartService";
import { config } from "../config";
import * as phoneNumberService from "../services/phoneNumberService";

describe("Training Room Multi-Project Isolation & Prompt Cleanliness", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    config.isProduction = true;
    config.callWindowStart = "00:00";
    config.callWindowEnd = "23:59";
  });

  it("dynamic_business_prompt and buildProfileSystemPrompt contain zero leaked demo examples or hardcoded prices", () => {
    const prompt = buildDynamicBusinessSystemPrompt({
      companyName: "Sunrise Dental Clinic",
      agentName: "Priya",
      concept: "Company Name: Sunrise Dental Clinic\nConsultation Fee: Rs 500",
      languageMode: "en-IN",
      callType: "form_submission",
      appointmentBookingEnabled: false,
      callbackSchedulingEnabled: true,
    });

    for (const leaked of [
      "95 Lakhs",
      "1.5 Lakhs",
      "1.3 Crore",
      "2 BHK",
      "3 BHK",
      "Kota Gagan",
      "kotagagan87",
      "Vennela Heights",
      "Arunya Developers",
      "Demo Builders",
      "బడ్జెట్ mismatch",
    ]) {
      expect(prompt).not.toContain(leaked);
    }
    expect(prompt).toContain("ISOLATION & ANTI-HALLUCINATION MANDATE");
    expect(prompt).toContain("DISABLED");

    const profilePrompt = buildProfileSystemPrompt({
      companyNameTe: "సన్‌రైజ్ డెంటల్",
      projectNameTe: "హైదరాబాద్ బ్రాంచ్",
      agentName: "ప్రియ",
      callGoal: "callback",
    });
    expect(profilePrompt).not.toContain("Vennela Heights");
    expect(profilePrompt).not.toContain("Demo Builders");
    expect(profilePrompt).not.toContain("95 lakhs");
    expect(profilePrompt).not.toContain("Sai Gagan");
  });

  it("saveTrainingConcept isolates non-default projects in project_training_profiles without overwriting shared agents row", async () => {
    dbMocks.query.mockResolvedValue({ rows: [], rowCount: 1 });

    const res = await saveTrainingConcept("tenant-1", "org-1", {
      crm_project_id: "proj-dental-2",
      is_default: false,
      company_name: "Sunrise Dental",
      project_name: "Dental Implants",
      agent_name: "Dr Helper",
      concept: "Company Name: Sunrise Dental\nImplant Fee: Rs 25000",
      language_mode: "en-IN",
      training_spec: { appointment_booking_enabled: false, callback_scheduling_enabled: true },
    });

    expect(res.crm_project_id).toBe("proj-dental-2");
    expect(res.agent_id).toBeNull();
    const sqls = dbMocks.query.mock.calls.map((c) => String(c[0]));
    expect(sqls.some((s) => s.includes("INSERT INTO project_training_profiles"))).toBe(true);
    expect(sqls.some((s) => s.includes("UPDATE agents"))).toBe(false);
    expect(sqls.some((s) => s.includes("INSERT INTO profile_projects"))).toBe(false);
  });

  it("placeInstantCall never mutates shared agents table and saves per-call project snapshot", async () => {
    const txQueries: Array<{ sql: string; params: any[] }> = [];
    dbMocks.query.mockImplementation(async (sql: string) => {
      if (sql.includes("SELECT id, tenant_id, status, outcome FROM calls WHERE crm_call_id")) {
        return { rows: [], rowCount: 0 };
      }
      return { rows: [], rowCount: 0 };
    });
    dbMocks.withTransaction.mockImplementation(async (fn: any) => {
      const client = {
        query: vi.fn(async (sql: string, params: any[] = []) => {
          txQueries.push({ sql, params });
          if (sql.includes("SELECT id, tenant_id, status, outcome FROM calls WHERE crm_call_id")) {
            return { rows: [], rowCount: 0 };
          }
          if (sql.includes("SELECT id FROM leads")) {
            return { rows: [], rowCount: 0 };
          }
          if (sql.includes("INSERT INTO leads")) {
            return { rows: [{ id: "lead-uuid-1" }], rowCount: 1 };
          }
          if (sql.includes("INSERT INTO calls")) {
            return { rows: [{ id: "call-uuid-1" }], rowCount: 1 };
          }
          return { rows: [], rowCount: 1 };
        }),
      };
      return fn(client);
    });

    const out = await placeInstantCall("tenant-1", {
      crm_call_id: "crm-call-1",
      crm_lead_id: "crm-lead-1",
      crm_project_id: "proj-academy-9",
      name: "Kiran",
      phone: "+919876543210",
      company_name: "Apex Academy",
      project_name: "JEE Batch",
      concept: "Company Name: Apex Academy\nCourse Fee: Rs 45000",
      training_spec: { appointment_booking_enabled: false },
      consent: { given: true, text: "Agreed", captured_by: "crm" },
    });

    expect(out.httpStatus).toBe(202);
    const directSqls = dbMocks.query.mock.calls.map((c) => String(c[0]));
    expect(directSqls.some((s) => s.includes("UPDATE agents"))).toBe(false);
    const insertCall = txQueries.find((q) => q.sql.includes("INSERT INTO calls"));
    expect(insertCall).toBeTruthy();
    expect(insertCall!.params).toContain("proj-academy-9");
    expect(insertCall!.params).toContain("Apex Academy");
    expect(insertCall!.params).toContain("JEE Batch");
  });

  it("evaluateDialGate blocks a project without Training Room even when tenant has another default profile", async () => {
    dbMocks.query.mockResolvedValue({ rows: [], rowCount: 0 });
    const gate = await evaluateDialGate(
      "tenant-1",
      {
        id: "lead-1",
        tenant_id: "tenant-1",
        name: "Lead",
        phone_e164: "+919876543210",
        attempts: 0,
        status: "pending",
      },
      new Date(),
      { hasTrainingConcept: false, crmProjectId: "untrained-project-2" }
    );
    expect(gate.allowed).toBe(false);
    expect(gate.reason).toBe("no_business_profile");
  });

  it("getCallContext fails closed (null) when project has no training and never falls back to demo defaults or shared agents row", async () => {
    dbMocks.query.mockImplementation(async (sql: string) => {
      if (sql.includes("FROM calls c")) {
        return {
          rows: [
            {
              call_id: "call-1",
              tenant_id: "tenant-non-demo",
              status: "queued",
              direction: "outbound",
              call_type: "form_submission",
              source: "crm_instant",
              provider_call_id: "prov-1",
              profile_version_id: null,
              profile_project_id: null,
              facts_hash: null,
              lead_id: "lead-1",
              lead_name: "Ravi",
              name_telugu: null,
              phone: "+919876543210",
              crm_project_id: "proj-untrained",
              call_crm_project_id: "proj-untrained",
              lead_source: "website",
              agent_name: "Maya",
              voice: "kavitha_te_conversation",
              language_mode: "en-IN",
              system_prompt: null,
              greeting_templates: null,
              agent_id: "agent-1",
              project_facts: "SECRET OTHER PROJECT FACTS FOR DEFAULT PROJECT",
              agent_company_name: "Other Project Co",
              agent_project_name: "Other Project",
              project_interest: null,
              training_concept: null,
              training_welcome: null,
              training_agent_name: null,
              call_company_name: null,
              call_project_name: null,
              call_training_spec_json: null,
            },
          ],
          rowCount: 1,
        };
      }
      return { rows: [], rowCount: 0 };
    });

    const ctx = await getCallContext("call-1");
    expect(ctx).toBeNull();
  });

  it("processCallbackJob copies originating call training snapshot onto callback call row", async () => {
    const cbInsertParams: any[][] = [];
    dbMocks.query.mockImplementation(async (sql: string) => {
      if (sql.includes("FROM callbacks WHERE id")) {
        return {
          rows: [
            {
              id: "cb-1",
              lead_id: "lead-1",
              call_id: "origin-call-1",
              requested_for: new Date(Date.now() - 1000).toISOString(),
              status: "scheduled",
              attempts: 0,
            },
          ],
          rowCount: 1,
        };
      }
      if (sql.includes("FROM leads WHERE id")) {
        return {
          rows: [
            {
              id: "lead-1",
              tenant_id: "tenant-1",
              name: "Lead",
              phone_e164: "+919876543210",
              status: "callback_requested",
              attempts: 1,
              created_at: new Date().toISOString(),
            },
          ],
          rowCount: 1,
        };
      }
      if (sql.includes("FROM calls WHERE id = $1")) {
        return {
          rows: [
            {
              training_concept: "Company Name: Apex Dental\nFee: Rs 500",
              training_welcome: "Hello from Apex Dental",
              training_agent_name: "Priya",
              crm_project_id: "proj-dental-1",
              company_name: "Apex Dental",
              project_name: "Dental Checkup",
              training_spec_json: { appointment_booking_enabled: true },
              language_mode: "en-IN",
              profile_version_id: null,
              profile_project_id: null,
              facts_hash: "hash-1",
              from_number: "+918071000001",
            },
          ],
          rowCount: 1,
        };
      }
      return { rows: [], rowCount: 0 };
    });

    dbMocks.withTransaction.mockImplementation(async (fn: any) => {
      const client = {
        query: vi.fn(async (sql: string, params: any[] = []) => {
          if (sql.includes("INSERT INTO calls")) {
            cbInsertParams.push(params);
            return { rows: [{ id: "cb-call-1" }], rowCount: 1 };
          }
          return { rows: [], rowCount: 1 };
        }),
      };
      return fn(client);
    });

    await processCallbackJob(
      { data: { callbackId: "cb-1", leadId: "lead-1", tenantId: "tenant-1" } } as any,
      new Date()
    );

    expect(cbInsertParams.length).toBe(1);
    expect(cbInsertParams[0]).toContain("Company Name: Apex Dental\nFee: Rs 500");
    expect(cbInsertParams[0]).toContain("proj-dental-1");
    expect(cbInsertParams[0]).toContain("Apex Dental");
    expect(cbInsertParams[0]).toContain("Dental Checkup");
  });

  it("startStreamCall binds inbound calls to dialed DID crm_project_id without reusing another project", async () => {
    vi.spyOn(phoneNumberService, "findInboundNumber").mockResolvedValue({
      id: "pn-2",
      e164: "+918071000002",
      tenant_id: "tenant-1",
      agent_id: "agent-1",
      label: "Dental Branch 2",
      inbound_enabled: true,
      outbound_enabled: true,
    });

    const callInsertParams: any[][] = [];
    dbMocks.query.mockImplementation(async (sql: string, params: any[] = []) => {
      if (sql.includes("SELECT project_name FROM agents")) {
        return { rows: [{ project_name: "Wrong Default Project" }], rowCount: 1 };
      }
      if (sql.includes("SELECT id FROM leads")) {
        return { rows: [{ id: "existing-lead-1" }], rowCount: 1 };
      }
      if (sql.includes("SELECT id FROM calls WHERE provider_call_id")) {
        return { rows: [], rowCount: 0 };
      }
      if (sql.includes("FROM phone_numbers WHERE id")) {
        return {
          rows: [
            {
              crm_project_id: "proj-dental-2",
              training_concept: null,
              training_welcome: null,
              training_agent_name: null,
              training_spec_json: null,
            },
          ],
          rowCount: 1,
        };
      }
      if (sql.includes("FROM project_training_profiles")) {
        return {
          rows: [
            {
              company_name: "Sunrise Dental",
              project_name: "Dental Branch 2",
              agent_name: "Ananya",
              concept: "Company Name: Sunrise Dental\nProject Name: Dental Branch 2\nConsultation: Rs 300",
              welcome_message: "Welcome to Dental Branch 2",
              training_spec_json: { appointment_booking_enabled: true },
            },
          ],
          rowCount: 1,
        };
      }
      if (sql.includes("INSERT INTO calls")) {
        callInsertParams.push(params);
        return { rows: [{ id: "inbound-call-1" }], rowCount: 1 };
      }
      if (sql.includes("SELECT COUNT(*) AS count FROM calls")) {
        return { rows: [{ count: "0" }], rowCount: 1 };
      }
      if (sql.includes("FROM calls c")) {
        return {
          rows: [
            {
              call_id: "inbound-call-1",
              tenant_id: "tenant-1",
              status: "answered",
              direction: "inbound",
              call_type: "inbound",
              source: "telephony",
              provider_call_id: "sid-in-1",
              profile_version_id: null,
              profile_project_id: null,
              facts_hash: null,
              lead_id: "existing-lead-1",
              lead_name: "Inbound Caller",
              name_telugu: null,
              phone: "+919876543210",
              crm_project_id: "proj-dental-2",
              call_crm_project_id: "proj-dental-2",
              lead_source: "inbound",
              agent_name: "Shared",
              voice: "kavitha_te_conversation",
              language_mode: "en-IN",
              system_prompt: null,
              greeting_templates: null,
              agent_id: "agent-1",
              project_facts: "DEFAULT FACTS",
              agent_company_name: "Default Co",
              agent_project_name: "Default Proj",
              project_interest: "Wrong Default Project",
              training_concept:
                "Company Name: Sunrise Dental\nProject Name: Dental Branch 2\nConsultation: Rs 300",
              training_welcome: "Welcome to Dental Branch 2",
              training_agent_name: "Ananya",
              call_company_name: "Sunrise Dental",
              call_project_name: "Dental Branch 2",
              call_training_spec_json: { appointment_booking_enabled: true },
            },
          ],
          rowCount: 1,
        };
      }
      return { rows: [], rowCount: 1 };
    });

    const streamRes = await startStreamCall({
      call_sid: "sid-in-1",
      from: "+919876543210",
      to: "+918071000002",
    });

    expect(streamRes.action).toBe("accept");
    expect(streamRes.context?.company_name).toBe("Sunrise Dental");
    expect(streamRes.context?.project).toBe("Dental Branch 2");
    expect(streamRes.context?.project_facts).toContain("Consultation: Rs 300");
    expect(callInsertParams[0]).toContain("proj-dental-2");
    expect(callInsertParams[0]).toContain("Sunrise Dental");
  });

  it("getCallContext rejects foreign project IDs and refuses fallback when org has only non-default projects", async () => {
    // Case A: call belongs to tenant-A, crm_project_id belongs to tenant-B -> MUST return null (no default fallback)
    dbMocks.query.mockImplementation(async (sql: string) => {
      if (sql.includes("FROM calls c")) {
        return {
          rows: [
            {
              call_id: "call-foreign",
              tenant_id: "tenant-A",
              status: "queued",
              direction: "outbound",
              call_type: "manual_entry",
              source: "manual",
              provider_call_id: "prov-f1",
              profile_version_id: null,
              profile_project_id: null,
              facts_hash: null,
              lead_id: "lead-f1",
              lead_name: "Lead",
              name_telugu: null,
              phone: "+919876543210",
              crm_project_id: "foreign-proj-B",
              call_crm_project_id: "foreign-proj-B",
              lead_source: "manual",
              agent_name: "Maya",
              voice: "kavitha_te_conversation",
              language_mode: "te-IN",
              system_prompt: null,
              greeting_templates: null,
              agent_id: "agent-A",
              project_facts: "Tenant A Legacy Facts",
              agent_company_name: "Tenant A Builders",
              agent_project_name: "Tenant A Default",
              project_interest: null,
              training_concept: null,
              training_welcome: null,
              training_agent_name: null,
              call_company_name: null,
              call_project_name: null,
              call_training_spec_json: null,
            },
          ],
          rowCount: 1,
        };
      }
      if (sql.includes("SELECT active_profile_version_id FROM tenants")) {
        return { rows: [{ active_profile_version_id: "ver-A" }], rowCount: 1 };
      }
      if (sql.includes("SELECT * FROM business_profile_versions")) {
        return {
          rows: [{ id: "ver-A", tenant_id: "tenant-A", company_name_te: "Tenant A", agent_name: "Maya", call_goal: "site_visit" }],
          rowCount: 1,
        };
      }
      if (sql.includes("SELECT * FROM profile_projects WHERE version_id")) {
        return {
          rows: [
            {
              id: "pp-A-def",
              version_id: "ver-A",
              crm_project_id: "proj-A-def",
              name_te: "A Default",
              facts_te: "1. A Default facts",
              is_default: true,
            },
          ],
          rowCount: 1,
        };
      }
      return { rows: [], rowCount: 0 };
    });

    const ctxForeign = await getCallContext("call-foreign");
    expect(ctxForeign).toBeNull();

    // Case B: missing project ID when org ONLY has non-default projects (no is_default=true) -> MUST return null
    dbMocks.query.mockImplementation(async (sql: string) => {
      if (sql.includes("FROM calls c")) {
        return {
          rows: [
            {
              call_id: "call-no-def",
              tenant_id: "tenant-A",
              status: "queued",
              direction: "outbound",
              call_type: "manual_entry",
              source: "manual",
              provider_call_id: "prov-nd1",
              profile_version_id: null,
              profile_project_id: null,
              facts_hash: null,
              lead_id: "lead-nd1",
              lead_name: "Lead",
              name_telugu: null,
              phone: "+919876543210",
              crm_project_id: null,
              call_crm_project_id: null,
              lead_source: "manual",
              agent_name: "Maya",
              voice: "kavitha_te_conversation",
              language_mode: "te-IN",
              system_prompt: null,
              greeting_templates: null,
              agent_id: null,
              project_facts: null,
              agent_company_name: null,
              agent_project_name: null,
              project_interest: null,
              training_concept: null,
              training_welcome: null,
              training_agent_name: null,
              call_company_name: null,
              call_project_name: null,
              call_training_spec_json: null,
            },
          ],
          rowCount: 1,
        };
      }
      if (sql.includes("SELECT active_profile_version_id FROM tenants")) {
        return { rows: [{ active_profile_version_id: "ver-A" }], rowCount: 1 };
      }
      if (sql.includes("SELECT * FROM business_profile_versions")) {
        return {
          rows: [{ id: "ver-A", tenant_id: "tenant-A", company_name_te: "Tenant A", agent_name: "Maya", call_goal: "site_visit" }],
          rowCount: 1,
        };
      }
      if (sql.includes("SELECT * FROM profile_projects WHERE version_id")) {
        return {
          rows: [
            {
              id: "pp-A-nondef",
              version_id: "ver-A",
              crm_project_id: "proj-A-branch-2",
              name_te: "Branch 2",
              facts_te: "1. Branch 2 secret facts",
              is_default: false,
            },
          ],
          rowCount: 1,
        };
      }
      return { rows: [], rowCount: 0 };
    });

    const ctxNoDefault = await getCallContext("call-no-def");
    expect(ctxNoDefault).toBeNull();
  });
});
