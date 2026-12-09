declare module "./spokenTraining.mjs" {
  export function spokenTrainingFacts(
    callConcept: string | null | undefined,
    projectFacts: string | null | undefined,
    demoFacts: string
  ): { facts: string; fromCall: boolean } | null;
}
