/**
 * Transliterates English text (such as Indian person names) to Telugu script
 * using Sarvam's Transliteration API (POST https://api.sarvam.ai/transliterate).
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
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 4000);
    const resp = await fetch("https://api.sarvam.ai/transliterate", {
      method: "POST",
      headers: {
        "api-subscription-key": sarvamKey,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        input: trimmed,
        source_language_code: "en-IN",
        target_language_code: "te-IN",
      }),
      signal: controller.signal,
    });
    clearTimeout(timer);

    if (resp.ok) {
      const data: any = await resp.json();
      const transliterated = data?.transliterated_text?.trim();
      if (transliterated) {
        return transliterated;
      }
    }
  } catch (err: any) {
    console.warn("[Transliterate] Failed to transliterate name to Telugu:", err.message);
  }

  // Fallback: first name only
  return trimmed.split(/\s+/)[0];
}
