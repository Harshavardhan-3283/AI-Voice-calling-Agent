import { redis } from "../db/redis";
import {
  validateProjectFacts,
  ValidationResult,
  sanitizeEnglishInput,
} from "./businessProfileValidation";

export interface ProjectSourceInput {
  crm_project_id: string;
  project_name_en: string;
  project_name_te?: string;
  location_en: string;
  nearby_places_en?: string;
  unit_types?: Array<{ name: string; size?: string; price?: string }>;
  price_text_en?: string;
  approvals_text_en?: string;
  possession_text_en?: string;
  amenities_en?: string;
  loan_text_en?: string;
  booking_amount_text_en?: string;
  maintenance_text_en?: string;
  parking_and_power_text_en?: string;
  extra_facts_en?: string[];
  is_default?: boolean;
}

export interface ProfileDraftInput {
  business_name_en: string;
  business_name_te?: string;
  about_en?: string;
  service_areas?: string;
  agent_name?: string;
  call_goal?: "site_visit" | "callback" | "both";
  visit_hours_text: string;
  free_pickup_text?: string;
  qualifying_questions_en?: string[];
  never_say_en?: string[];
  share_contact?: boolean;
  sales_contact_name?: string;
  sales_contact_phone?: string;
  projects: ProjectSourceInput[];
}

export interface GeneratedProjectDraft {
  crm_project_id: string;
  name_en: string;
  name_te: string;
  facts_te: string;
  english_lines: string[];
  validation: ValidationResult;
  is_default: boolean;
}

export interface ProfileDraftOutput {
  ok: boolean;
  company_name_en: string;
  company_name_te: string;
  agent_name: string;
  call_goal: string;
  visit_hours_te: string;
  qualifying_questions_te: string[];
  never_say_te: string[];
  share_contact: boolean;
  contact_te: string;
  projects: GeneratedProjectDraft[];
  all_valid: boolean;
  usage: {
    requests: number;
    input_tokens: number;
    output_tokens: number;
    cost_inr: number;
  };
  error?: string;
  message?: string;
}

const DAILY_DRAFT_LIMIT = 20;
const MAX_LLM_REQUESTS_PER_DRAFT = 5;

// Sarvam pricing per 1M tokens (from metrics_tracker & config)
const LLM_INPUT_RATE_PER_M = 15.0;
const LLM_OUTPUT_RATE_PER_M = 60.0;

/**
 * Checks and increments the daily draft rate limit (20 drafts / org / day).
 */
export async function checkAndIncrementDraftLimit(crmOrgId: string): Promise<boolean> {
  const today = new Date().toISOString().slice(0, 10);
  const key = `ratelimit:drafts:${crmOrgId}:${today}`;
  try {
    const current = await redis.incr(key);
    if (current === 1) {
      await redis.expire(key, 86400); // 24 hours
    }
    return current <= DAILY_DRAFT_LIMIT;
  } catch {
    // If Redis is unreachable, fail safe or allow
    return true;
  }
}

/**
 * Converts English project source fields into structured numbered English facts lines.
 */
export function buildEnglishProjectLines(proj: ProjectSourceInput, org: ProfileDraftInput): string[] {
  const lines: string[] = [];
  if (proj.location_en) lines.push(`Location: ${proj.location_en}`);
  if (proj.nearby_places_en) lines.push(`Nearby Places: ${proj.nearby_places_en}`);

  if (proj.unit_types && proj.unit_types.length > 0) {
    for (const u of proj.unit_types) {
      const parts = [u.name];
      if (u.size) parts.push(`Size ${u.size}`);
      if (u.price) parts.push(`Price ${u.price}`);
      lines.push(`Unit: ${parts.join(", ")}`);
    }
  } else if (proj.price_text_en) {
    lines.push(`Price: ${proj.price_text_en}`);
  }

  if (proj.approvals_text_en) lines.push(`Approvals: ${proj.approvals_text_en}`);
  if (proj.possession_text_en) lines.push(`Possession: ${proj.possession_text_en}`);
  if (proj.booking_amount_text_en) lines.push(`Booking Amount: ${proj.booking_amount_text_en}`);
  if (proj.loan_text_en) lines.push(`Home Loans: ${proj.loan_text_en}`);
  if (proj.amenities_en) lines.push(`Amenities: ${proj.amenities_en}`);
  if (proj.parking_and_power_text_en) lines.push(`Parking and Power: ${proj.parking_and_power_text_en}`);
  if (proj.maintenance_text_en) lines.push(`Maintenance: ${proj.maintenance_text_en}`);

  const visitLine = org.visit_hours_text
    ? `Site Visit: ${org.visit_hours_text}${org.free_pickup_text ? `, ${org.free_pickup_text}` : ""}`
    : "";
  if (visitLine) lines.push(visitLine);

  if (proj.extra_facts_en && proj.extra_facts_en.length > 0) {
    for (const ef of proj.extra_facts_en) {
      if (ef && ef.trim()) lines.push(ef.trim());
    }
  }

  return lines;
}

/**
 * Calls Sarvam chat completions LLM (https://api.sarvam.ai/v1/chat/completions)
 */
async function callSarvamLLM(
  prompt: string,
  systemInstruction: string
): Promise<{ text: string; input_tokens: number; output_tokens: number } | null> {
  const sarvamKey = process.env.SARVAM_API_KEY;
  if (!sarvamKey) return null;

  try {
    const resp = await fetch("https://api.sarvam.ai/v1/chat/completions", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "api-subscription-key": sarvamKey,
      },
      body: JSON.stringify({
        model: process.env.LLM_MODEL || "sarvam-2b",
        messages: [
          { role: "system", content: systemInstruction },
          { role: "user", content: prompt },
        ],
        temperature: 0.1,
      }),
    });

    if (!resp.ok) {
      return null;
    }

    const data: any = await resp.json();
    const content = data?.choices?.[0]?.message?.content || "";
    const inTokens = data?.usage?.prompt_tokens || Math.ceil((prompt.length + systemInstruction.length) / 4);
    const outTokens = data?.usage?.completion_tokens || Math.ceil(content.length / 4);
    return { text: content.trim(), input_tokens: inTokens, output_tokens: outTokens };
  } catch {
    return null;
  }
}

/**
 * Fallback translation using deterministic rule-based transliteration/templates
 * so user can immediately edit Telugu text if LLM is offline or unconfigured.
 */
function generateFallbackProjectFacts(proj: ProjectSourceInput, org: ProfileDraftInput): string {
  const lines: string[] = [];
  let idx = 1;

  if (proj.location_en) {
    lines.push(`${idx++}. లొకేషన్: ${proj.location_en}`);
  }
  if (proj.nearby_places_en) {
    lines.push(`${idx++}. దగ్గర్లోని ప్రదేశాలు: ${proj.nearby_places_en}`);
  }
  if (proj.unit_types && proj.unit_types.length > 0) {
    for (const u of proj.unit_types) {
      lines.push(`${idx++}. ${u.name} సైజు & ధర: ${u.size || ""} ధర ${u.price || ""}`);
    }
  } else if (proj.price_text_en) {
    lines.push(`${idx++}. ధర: ${proj.price_text_en}`);
  }
  if (proj.approvals_text_en) {
    lines.push(`${idx++}. అనుమతులు: ${proj.approvals_text_en}`);
  }
  if (proj.possession_text_en) {
    lines.push(`${idx++}. పొసెషన్: ${proj.possession_text_en}`);
  }
  if (proj.booking_amount_text_en) {
    lines.push(`${idx++}. బుకింగ్ అమౌంట్: ${proj.booking_amount_text_en}`);
  }
  if (proj.loan_text_en) {
    lines.push(`${idx++}. హోమ్ లోన్లు: ${proj.loan_text_en}`);
  }
  if (proj.amenities_en) {
    lines.push(`${idx++}. ఎమినిటీస్: ${proj.amenities_en}`);
  }
  if (proj.parking_and_power_text_en) {
    lines.push(`${idx++}. పార్కింగ్ & పవర్: ${proj.parking_and_power_text_en}`);
  }
  if (proj.maintenance_text_en) {
    lines.push(`${idx++}. మెయింటెనెన్స్: ${proj.maintenance_text_en}`);
  }
  if (org.visit_hours_text) {
    lines.push(
      `${idx++}. సైట్ విజిట్: ${org.visit_hours_text}${org.free_pickup_text ? `, ${org.free_pickup_text}` : ""}`
    );
  }
  if (proj.extra_facts_en) {
    for (const ef of proj.extra_facts_en) {
      if (ef && ef.trim()) {
        lines.push(`${idx++}. ${ef.trim()}`);
      }
    }
  }

  return `ప్రాజెక్ట్ వివరాలు: ${org.business_name_te || org.business_name_en} వారి ${proj.project_name_te || proj.project_name_en}\n\n` +
    lines.join("\n") +
    "\n\nనోట్: డిస్కౌంట్లు, ఫైనల్ ధర, నిర్దిష్ట ఫ్లాట్ లభ్యత సేల్స్ టీమ్ మాత్రమే నిర్ధారిస్తుంది.";
}

/**
 * Main draft generation function.
 */
export async function generateProfileDraft(
  crmOrgId: string,
  input: ProfileDraftInput
): Promise<ProfileDraftOutput> {
  let totalInputTokens = 0;
  let totalOutputTokens = 0;
  let llmRequests = 0;

  const allowedToDraft = await checkAndIncrementDraftLimit(crmOrgId);
  if (!allowedToDraft) {
    throw new Error("DAILY_LIMIT_EXCEEDED: Maximum 20 drafts per organization per day reached.");
  }

  const shareContact = Boolean(input.share_contact);
  const companyNameEn = sanitizeEnglishInput(input.business_name_en, 255).cleaned;
  let companyNameTe = input.business_name_te || "";
  let visitHoursTe = "";
  const qualifyingTe: string[] = [];
  const neverSayTe: string[] = [];
  let contactTe = "";

  const systemInstruction = [
    "You are an expert Telugu real estate assistant translator.",
    "Translate the given real-estate information into spoken Telugu written purely in Telugu script.",
    "MANDATORY TRANSLATION RULES:",
    "1. Keep every number token, digit, decimal and unit from the English source EXACTLY as is.",
    "2. Add NO facts, assumptions or external claims.",
    "3. Whitelisted Latin acronyms permitted: BHK, G, HMDA, RERA, SBI, HDFC, ICICI, EMI, ORR, OC.",
    "4. All other words must be in Telugu script. Never output meta-instructions or conversational preamble.",
    "5. Format output as numbered lines: 1. ... 2. ...",
  ].join("\n");

  // Request 1: Translate organization metadata if Sarvam is available and <= 5 requests
  if (process.env.SARVAM_API_KEY && llmRequests < MAX_LLM_REQUESTS_PER_DRAFT) {
    llmRequests++;
    const metaPrompt = `Translate the following builder metadata to Telugu:
Company: ${companyNameEn}
Visit Hours: ${input.visit_hours_text || "10:00 to 18:00"}
Qualifying questions:
${(input.qualifying_questions_en || []).map((q, i) => `${i + 1}. ${q}`).join("\n")}
Never say rules:
${(input.never_say_en || []).map((ns, i) => `${i + 1}. ${ns}`).join("\n")}

Output as JSON format:
{
  "company_name_te": "...",
  "visit_hours_te": "...",
  "qualifying_questions_te": ["..."],
  "never_say_te": ["..."]
}`;

    const res = await callSarvamLLM(metaPrompt, systemInstruction);
    if (res) {
      totalInputTokens += res.input_tokens;
      totalOutputTokens += res.output_tokens;
      try {
        const jsonMatch = res.text.match(/\{[\s\S]*\}/);
        if (jsonMatch) {
          const parsed = JSON.parse(jsonMatch[0]);
          companyNameTe = companyNameTe || parsed.company_name_te || companyNameEn;
          visitHoursTe = parsed.visit_hours_te || input.visit_hours_text;
          if (Array.isArray(parsed.qualifying_questions_te)) {
            qualifyingTe.push(...parsed.qualifying_questions_te);
          }
          if (Array.isArray(parsed.never_say_te)) {
            neverSayTe.push(...parsed.never_say_te);
          }
        }
      } catch {
        // Fallback below
      }
    }
  }

  // Fallbacks if LLM omitted or failed
  if (!companyNameTe) companyNameTe = input.business_name_te || companyNameEn;
  if (!visitHoursTe) visitHoursTe = input.visit_hours_text || "ప్రతిరోజూ ఉదయం 10 నుంచి సాయంత్రం 6 వరకు";
  if (qualifyingTe.length === 0 && input.qualifying_questions_en) {
    qualifyingTe.push(...input.qualifying_questions_en);
  }
  if (neverSayTe.length === 0 && input.never_say_en) {
    neverSayTe.push(...input.never_say_en);
  }
  if (shareContact && input.sales_contact_name && input.sales_contact_phone) {
    contactTe = `సేల్స్ కాంటాక్ట్: ${input.sales_contact_name}, ఫోన్: ${input.sales_contact_phone}`;
  }

  // Project translation (at most remaining LLM requests up to 5 total)
  const generatedProjects: GeneratedProjectDraft[] = [];
  let allValid = true;

  for (let pIdx = 0; pIdx < input.projects.length; pIdx++) {
    const proj = input.projects[pIdx];
    const englishLines = buildEnglishProjectLines(proj, input);
    let factsTe = "";

    if (process.env.SARVAM_API_KEY && llmRequests < MAX_LLM_REQUESTS_PER_DRAFT) {
      llmRequests++;
      const projPrompt = `Translate the following project details for ${companyNameTe} - ${proj.project_name_en} into numbered Telugu facts lines:\n\n${englishLines.map((l, i) => `${i + 1}. ${l}`).join("\n")}\n\nFormat as numbered lines:\n1. ...\n2. ...`;
      const res = await callSarvamLLM(projPrompt, systemInstruction);
      if (res) {
        totalInputTokens += res.input_tokens;
        totalOutputTokens += res.output_tokens;
        factsTe = res.text;
      }
    }

    if (!factsTe || !factsTe.trim()) {
      factsTe = generateFallbackProjectFacts(proj, input);
    }

    // Ensure header and footer exist in format of Vennela Heights
    const headerPrefix = `ప్రాజెక్ట్ వివరాలు: ${companyNameTe} వారి ${proj.project_name_te || proj.project_name_en}\n\n`;
    const footerNote = "\n\nనోట్: డిస్కౌంట్లు, ఫైనల్ ధర, నిర్దిష్ట ఫ్లాట్ లభ్యత సేల్స్ టీమ్ మాత్రమే నిర్ధారిస్తుంది.";

    let fullFactsBlock = factsTe.trim();
    if (!fullFactsBlock.startsWith("ప్రాజెక్ట్ వివరాలు:")) {
      fullFactsBlock = headerPrefix + fullFactsBlock;
    }
    if (!fullFactsBlock.includes("నోట్: డిస్కౌంట్లు")) {
      fullFactsBlock = fullFactsBlock + footerNote;
    }

    // Run deterministic validation on every line
    const validation = validateProjectFacts(fullFactsBlock, englishLines, shareContact);
    if (!validation.valid) {
      allValid = false;
    }

    generatedProjects.push({
      crm_project_id: proj.crm_project_id,
      name_en: proj.project_name_en,
      name_te: proj.project_name_te || proj.project_name_en,
      facts_te: fullFactsBlock,
      english_lines: englishLines,
      validation,
      is_default: Boolean(proj.is_default),
    });
  }

  const costInr = Number(
    ((totalInputTokens / 1_000_000) * LLM_INPUT_RATE_PER_M +
      (totalOutputTokens / 1_000_000) * LLM_OUTPUT_RATE_PER_M).toFixed(4)
  );

  return {
    ok: true,
    company_name_en: companyNameEn,
    company_name_te: companyNameTe,
    agent_name: input.agent_name || "మాయ",
    call_goal: input.call_goal || "both",
    visit_hours_te: visitHoursTe,
    qualifying_questions_te: qualifyingTe,
    never_say_te: neverSayTe,
    share_contact: shareContact,
    contact_te: contactTe,
    projects: generatedProjects,
    all_valid: allValid,
    usage: {
      requests: llmRequests,
      input_tokens: totalInputTokens,
      output_tokens: totalOutputTokens,
      cost_inr: costInr,
    },
  };
}
