/**
 * Call languages arrive as codes ("en-IN") or as CRM labels ("English", "Telugu (తెలుగు)").
 * Prompts, greetings and the voice worker expect a code.
 */
const LANGUAGE_CODES: Array<[string, string]> = [
  ["telugu", "te-IN"],
  ["hindi", "hi-IN"],
  ["kannada", "kn-IN"],
  ["tamil", "ta-IN"],
  ["malayalam", "ml-IN"],
  ["marathi", "mr-IN"],
  ["bengali", "bn-IN"],
  ["gujarati", "gu-IN"],
  ["punjabi", "pa-IN"],
  ["odia", "or-IN"],
  ["english", "en-IN"],
];

export function normalizeLanguageCode(value: string | null | undefined, fallback = "te-IN"): string {
  const raw = (value || "").trim().toLowerCase();
  if (!raw) return fallback;
  for (const [name, code] of LANGUAGE_CODES) {
    if (raw === code.toLowerCase() || raw === code.slice(0, 2).toLowerCase() || raw.startsWith(name)) return code;
  }
  if (raw === "od-in" || raw === "od") return "or-IN";
  return fallback;
}
