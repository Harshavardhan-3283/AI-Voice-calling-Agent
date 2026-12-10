declare module "./spokenTraining.mjs" {
  export function isPlatformBrand(name: string | null | undefined): boolean;
  export function identityFromTraining(facts: string | null | undefined): { company: string; project: string };
  export function spokenTrainingFacts(
    callConcept: string | null | undefined,
    projectFacts: string | null | undefined,
    demoFacts: string
  ): { facts: string; fromCall: boolean } | null;
}
