import assert from "node:assert/strict";
import test from "node:test";
import { identityFromTraining, spokenTrainingFacts } from "./spokenTraining.mjs";

const DEMO = "Vennela Heights demo facts";

test("a project call speaks its own Training Room snapshot", () => {
  const spoken = spokenTrainingFacts(
    "Project B: site visits are Saturday only.",
    "All Projects shared concept",
    DEMO
  );
  assert.equal(spoken.fromCall, true);
  assert.equal(spoken.facts, "Project B: site visits are Saturday only.");
});

test("without a snapshot, a custom shared concept is used", () => {
  const spoken = spokenTrainingFacts("", "Clinic hours are 9 to 5.", DEMO);
  assert.equal(spoken.fromCall, false);
  assert.equal(spoken.facts, "Clinic hours are 9 to 5.");
});

test("training room company and project are read from the concept", () => {
  const identity = identityFromTraining(
    "Company Name: Arunya Developers\nProject Name: Vennela Heights\nBusiness Name: Arunya Developers\n"
  );
  assert.equal(identity.company, "Arunya Developers");
  assert.equal(identity.project, "Vennela Heights");
});

test("the demo concept is not treated as client training", () => {
  assert.equal(spokenTrainingFacts("  ", DEMO, DEMO), null);
  assert.equal(spokenTrainingFacts(null, "", DEMO), null);
});
