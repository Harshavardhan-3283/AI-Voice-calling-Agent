/** CRM account label, not the client's company or project. */
export function isPlatformBrand(name) {
  const folded = String(name || "")
    .toLowerCase()
    .replace(/[\s_\-—–]+/g, "");
  if (!folded) return true;
  if (folded === "enquiry" || folded === "default" || folded === "mainproject") return true;
  return folded.endsWith("mainproject") || folded.endsWith("workspace");
}

function labelFromFacts(facts, labels) {
  const text = String(facts || "");
  for (const label of labels) {
    const match = text.match(new RegExp(`^${label}:\\s*(.+)$`, "im"));
    const value = match ? match[1].trim() : "";
    if (value && !isPlatformBrand(value)) return value;
  }
  return "";
}

/** Company and project written in the Training Room concept, when they are real names. */
export function identityFromTraining(facts) {
  const text = String(facts || "");
  const company = labelFromFacts(text, ["Company Name", "Business Name"]);
  let project = labelFromFacts(text, ["Project Name"]);
  if (!project) {
    const offering = text.match(/^Offering\s+\d+:\s*(.+)$/im);
    const value = offering ? offering[1].trim() : "";
    if (value && !isPlatformBrand(value)) project = value;
  }
  return { company, project };
}

/** Which Training Room text a call speaks. The per-call snapshot wins over the shared agent row. */
export function spokenTrainingFacts(callConcept, projectFacts, demoFacts) {
  const concept = String(callConcept || "").trim();
  if (concept) return { facts: concept, fromCall: true };
  const facts = String(projectFacts || "").trim();
  const demo = String(demoFacts || "").trim();
  if (facts && facts !== demo) return { facts, fromCall: false };
  return null;
}
