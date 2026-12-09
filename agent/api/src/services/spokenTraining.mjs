/** Which Training Room text a call speaks. The per-call snapshot wins over the shared agent row. */
export function spokenTrainingFacts(callConcept, projectFacts, demoFacts) {
  const concept = String(callConcept || "").trim();
  if (concept) return { facts: concept, fromCall: true };
  const facts = String(projectFacts || "").trim();
  const demo = String(demoFacts || "").trim();
  if (facts && facts !== demo) return { facts, fromCall: false };
  return null;
}
