/** Lowercase letters only, repeated letters collapsed ("Harshaa" -> "harsha"). */
function nameKey(value: string): string {
  return value.toLowerCase().replace(/[^a-z]/g, "").replace(/(.)\1+/g, "$1");
}

async function sarvamTransliterate(
  sarvamKey: string,
  input: string,
  source: string,
  target: string
): Promise<string | undefined> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 4000);
  try {
    const resp = await fetch("https://api.sarvam.ai/transliterate", {
      method: "POST",
      headers: {
        "api-subscription-key": sarvamKey,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        input,
        source_language_code: source,
        target_language_code: target,
      }),
      signal: controller.signal,
    });
    if (!resp.ok) return undefined;
    const data: any = await resp.json();
    return data?.transliterated_text?.trim() || undefined;
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Transliterates English text (such as Indian person names) to Telugu script
 * using Sarvam's Transliteration API (POST https://api.sarvam.ai/transliterate).
 *
 * The API sometimes guesses a different name ("Harsha" -> హృష, read "Hrusha"), so the result is
 * transliterated back to English and kept only if it matches the input. Otherwise the English name is
 * returned as typed: Bulbul reads Latin-script names correctly inside Telugu text.
 *
 * If transliteration fails or SARVAM_API_KEY is missing, falls back to the first name only.
 */
export async function transliterateToTelugu(text: string): Promise<string> {
  const trimmed = text.trim();
  if (!trimmed) {
    return "";
  }

  // If already in Telugu script (Unicode range \u0C00-\u0C7F), return as is
  if (/[\u0C00-\u0C7F]/.test(trimmed)) {
    return trimmed;
  }

  const sarvamKey = process.env.SARVAM_API_KEY;
  if (!sarvamKey) {
    return trimmed.split(/\s+/)[0];
  }

  try {
    const transliterated = await sarvamTransliterate(sarvamKey, trimmed, "en-IN", "te-IN");
    if (transliterated) {
      const roundTrip = await sarvamTransliterate(sarvamKey, transliterated, "te-IN", "en-IN");
      if (roundTrip !== undefined && nameKey(roundTrip) === nameKey(trimmed)) {
        return transliterated;
      }
      console.warn("[Transliterate] Telugu spelling did not round-trip; keeping the English name");
      return trimmed;
    }
  } catch (err: any) {
    console.warn("[Transliterate] Failed to transliterate name to Telugu:", err.message);
  }

  // Fallback: first name only
  return trimmed.split(/\s+/)[0];
}
