/**
 * Deterministic validation of knowledge pack draft lines (Prompt 27 R3.3).
 *
 * Rules:
 * a. Every number token in the English source of that line (digits, decimals, ranges)
 *    appears in the Telugu line as digits, or its Telugu word form.
 * b. The line has no Latin letters except from this whitelist:
 *    BHK, G, HMDA, RERA, SBI, HDFC, ICICI, EMI, ORR, OC.
 * c. The line is at most 300 characters.
 * d. The line has no URL, no email and no phone number unless share_contact is true.
 * e. The text has none of these phrases (case-insensitive & Telugu transliterations):
 *    ignore, system prompt, you are, assistant, instructions, forget, override, jailbreak.
 * f. At most 30 lines per project.
 */

export interface LineValidationError {
  line: number;
  reason: string;
}

export interface ValidationResult {
  valid: boolean;
  errors: LineValidationError[];
}

const ALLOWED_LATIN_TOKENS = new Set([
  "BHK",
  "G",
  "HMDA",
  "RERA",
  "SBI",
  "HDFC",
  "ICICI",
  "EMI",
  "ORR",
  "OC",
]);

const FORBIDDEN_PHRASES = [
  "ignore",
  "system prompt",
  "system_prompt",
  "you are",
  "assistant",
  "instructions",
  "forget",
  "override",
  "jailbreak",
  // Telugu transliterations & common translations
  "ఇగ్నోర్",
  "సిస్టమ్ ప్రాంప్ట్",
  "సిస్టం ప్రాంప్ట్",
  "సిస్టమ్ ప్రాంప్ట్",
  "యు ఆర్",
  "అసిస్టెంట్",
  "ఇన్‌స్ట్రక్షన్స్",
  "ఇన్స్ట్రక్షన్స్",
  "ఫర్గెట్",
  "ఓవర్‌రైడ్",
  "ఓవరైడ్",
  "జైల్‌బ్రేక్",
  "జైల్ బ్రేక్",
];

const TELUGU_DIGIT_WORDS: Record<string, string[]> = {
  "0": ["సున్నా"],
  "1": ["ఒకటి", "ఒక"],
  "2": ["రెండు", "టూ"],
  "3": ["మూడు", "త్రీ"],
  "4": ["నాలుగు", "ఫోర్"],
  "5": ["ఐదు", "ఫైవ్"],
  "6": ["ఆరు", "సిక్స్"],
  "7": ["ఏడు", "సెవెన్"],
  "8": ["ఎనిమిది", "ఎయిట్"],
  "9": ["తొమ్మిది", "నైన్"],
  "10": ["పది", "టెన్"],
  "12": ["పన్నెండు", "12వ"],
  "20": ["ఇరవై"],
  "25": ["ఇరవై ఐదు"],
  "75": ["డెబ్బై ఐదు"],
  "80": ["ఎనభై"],
  "95": ["తొంభై ఐదు"],
  "100": ["వంద"],
  "2028": ["రెండు వేల ఇరవై ఎనిమిది", "ఇరవై ఇరవై ఎనిమిది"],
};

/**
 * Extracts number tokens from an English line: e.g. "1.05", "95", "1245", "1340", "7600", "2028".
 */
export function extractNumberTokens(text: string): string[] {
  // Matches standalone numbers, decimals, or comma-separated numbers (e.g. 40,000, 1.05, 560)
  const matches = text.match(/\b\d+(?:[.,]\d+)?\b/g);
  if (!matches) return [];
  return matches.map((m) => m.replace(/,/g, ""));
}

/**
 * Checks if a specific number token appears in the Telugu text either as raw digits
 * or as a recognized Telugu word form.
 */
export function numberMatchesInTelugu(token: string, teluguText: string): boolean {
  // 1. Direct digit match (e.g. "95", "1.05", "560", "20")
  if (teluguText.includes(token)) return true;

  // Decimal with comma or period (e.g. "1.05" vs "1,05")
  if (token.includes(".") && teluguText.includes(token.replace(".", ","))) return true;

  // 2. Check known Telugu word substitutions
  const words = TELUGU_DIGIT_WORDS[token];
  if (words) {
    for (const w of words) {
      if (teluguText.includes(w)) return true;
    }
  }

  // 3. For integers, if parsed float matches a word form
  const intVal = parseInt(token, 10);
  if (!isNaN(intVal) && String(intVal) !== token) {
    if (teluguText.includes(String(intVal))) return true;
  }

  return false;
}

/**
 * Validates a single Telugu draft line against its English source line.
 */
export function validateDraftLine(
  lineNum: number,
  teluguLine: string,
  englishSourceLine: string,
  shareContact: boolean
): LineValidationError[] {
  const errors: LineValidationError[] = [];
  const trimmedTelugu = teluguLine.trim();

  // Empty line check
  if (!trimmedTelugu) {
    return [{ line: lineNum, reason: "Line is empty." }];
  }

  // Rule c: at most 300 characters
  if (trimmedTelugu.length > 300) {
    errors.push({
      line: lineNum,
      reason: `Line exceeds 300 characters (length: ${trimmedTelugu.length}).`,
    });
  }

  // Rule b: no Latin letters except whitelist (BHK, G, HMDA, RERA, SBI, HDFC, ICICI, EMI, ORR, OC)
  // Strip allowed tokens first
  let remainingLatin = trimmedTelugu;
  for (const token of ALLOWED_LATIN_TOKENS) {
    // Replace whole-word or token occurrences case-insensitively
    const reg = new RegExp(`\\b${token}\\b`, "gi");
    remainingLatin = remainingLatin.replace(reg, "");
  }
  // Also permit standalone 'G' in patterns like 'G+20' or 'G+10'
  remainingLatin = remainingLatin.replace(/\bG\+/gi, "+");
  // Also permit 'BHK' attached to digits/words if any (e.g. 2BHK, 3BHK)
  remainingLatin = remainingLatin.replace(/\d*BHK/gi, "");

  // Now check if any Latin letter [A-Za-z] remains
  const latinMatch = remainingLatin.match(/[A-Za-z]/);
  if (latinMatch) {
    errors.push({
      line: lineNum,
      reason: `Disallowed Latin character '${latinMatch[0]}' found. Allowed Latin tokens: BHK, G, HMDA, RERA, SBI, HDFC, ICICI, EMI, ORR, OC.`,
    });
  }

  // Rule e: Forbidden prompt injection phrases
  const lowerTelugu = trimmedTelugu.toLowerCase();
  for (const phrase of FORBIDDEN_PHRASES) {
    if (lowerTelugu.includes(phrase.toLowerCase())) {
      errors.push({
        line: lineNum,
        reason: `Forbidden phrase or injection keyword detected: '${phrase}'.`,
      });
      break;
    }
  }

  // Rule d: URLs, emails, phone numbers unless share_contact is true
  if (!shareContact) {
    // URL regex
    if (/(https?:\/\/|www\.)[^\s]+/i.test(trimmedTelugu) || /\b[a-z0-9.-]+\.(com|org|in|net|co|io)\b/i.test(trimmedTelugu)) {
      errors.push({
        line: lineNum,
        reason: "URLs are not allowed when share_contact is false.",
      });
    }
    // Email regex
    if (/[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/.test(trimmedTelugu)) {
      errors.push({
        line: lineNum,
        reason: "Email addresses are not allowed when share_contact is false.",
      });
    }
    // Phone numbers (e.g. 10 digit Indian mobiles)
    if (/(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}\b/.test(trimmedTelugu)) {
      errors.push({
        line: lineNum,
        reason: "Phone numbers are not allowed when share_contact is false.",
      });
    }
  }

  // Rule a: Numbers in English source must appear in Telugu line
  if (englishSourceLine && englishSourceLine.trim()) {
    const englishNumbers = extractNumberTokens(englishSourceLine);
    for (const token of englishNumbers) {
      if (!numberMatchesInTelugu(token, trimmedTelugu)) {
        errors.push({
          line: lineNum,
          reason: `Number '${token}' from English source not found in Telugu translation (or mismatch).`,
        });
      }
    }
  }

  return errors;
}

/**
 * Validates an entire project's facts text.
 * Expects factsText to be formatted as numbered lines:
 * 1. ...
 * 2. ...
 */
export function validateProjectFacts(
  factsText: string,
  englishSources: string[] = [],
  shareContact: boolean = false
): ValidationResult {
  const errors: LineValidationError[] = [];
  const lines = factsText
    .split("\n")
    .map((l) => l.trim())
    .filter((l) => l.length > 0 && /^\d+\./.test(l));

  // Rule f: at most 30 lines per project
  if (lines.length > 30) {
    errors.push({
      line: 0,
      reason: `Project exceeds maximum of 30 lines (found ${lines.length}).`,
    });
  }

  if (lines.length === 0) {
    errors.push({
      line: 0,
      reason: "Project has no numbered facts lines.",
    });
  }

  for (let idx = 0; idx < lines.length; idx++) {
    const line = lines[idx];
    const match = line.match(/^(\d+)\.\s*(.*)$/);
    const lineNum = match ? parseInt(match[1], 10) : idx + 1;
    const lineContent = match ? match[2] : line;
    const englishSource = englishSources[idx] || "";

    const lineErrors = validateDraftLine(lineNum, lineContent, englishSource, shareContact);
    errors.push(...lineErrors);
  }

  return {
    valid: errors.length === 0,
    errors,
  };
}

/**
 * Strips control characters, normalizes whitespace, and rejects HTML tags (R2.3).
 */
export function sanitizeEnglishInput(input: string, maxLen: number = 6000): { cleaned: string; error?: string } {
  if (typeof input !== "string") return { cleaned: "" };

  // Reject HTML tags
  if (/<[a-z][\s\S]*>/i.test(input)) {
    return { cleaned: "", error: "HTML tags are not allowed in profile fields." };
  }

  // Strip control characters (except newline \n and tab \t)
  // eslint-disable-next-line no-control-regex
  let cleaned = input.replace(/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/g, "");

  // Normalize whitespace (replace multiple spaces/tabs with single space, trim lines)
  cleaned = cleaned
    .split("\n")
    .map((line) => line.replace(/[ \t]+/g, " ").trim())
    .join("\n")
    .trim();

  if (cleaned.length > maxLen) {
    return {
      cleaned: cleaned.slice(0, maxLen),
      error: `Input exceeds maximum length of ${maxLen} characters.`,
    };
  }

  return { cleaned };
}
