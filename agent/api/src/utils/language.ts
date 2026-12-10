/**
 * Call languages arrive as codes ("en-IN") or as CRM labels ("English", "Telugu (తెలుగు)").
 * Prompts, greetings and the voice worker expect a code.
 */
const LANGUAGE_CODES: Array<[string, string, string]> = [
  ["telugu", "te-IN", "Telugu (తెలుగు)"],
  ["hindi", "hi-IN", "Hindi (हिन्दी)"],
  ["kannada", "kn-IN", "Kannada (ಕನ್ನಡ)"],
  ["tamil", "ta-IN", "Tamil (தமிழ்)"],
  ["malayalam", "ml-IN", "Malayalam (മലയാളം)"],
  ["marathi", "mr-IN", "Marathi (मराठी)"],
  ["bengali", "bn-IN", "Bengali (বাংলা)"],
  ["gujarati", "gu-IN", "Gujarati (ગુજરાતી)"],
  ["punjabi", "pa-IN", "Punjabi (ਪੰਜਾਬੀ)"],
  ["odia", "or-IN", "Odia (ଓଡ଼ିଆ)"],
  ["english", "en-IN", "English"],
];

export const LANGUAGE_LABELS: Record<string, string> = Object.fromEntries(
  LANGUAGE_CODES.map(([, code, label]) => [code, label])
);

export function normalizeLanguageCode(value: string | null | undefined, fallback = "te-IN"): string {
  const raw = (value || "").trim().toLowerCase();
  if (!raw) return fallback;
  for (const [name, code] of LANGUAGE_CODES) {
    if (raw === code.toLowerCase() || raw === code.slice(0, 2).toLowerCase() || raw.startsWith(name)) return code;
  }
  if (raw === "od-in" || raw === "od") return "or-IN";
  return fallback;
}
