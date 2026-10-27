/**
 * Client-side validator for Telugu facts lines matching backend businessProfileValidation.ts rules (R3.3).
 */

const PERMITTED_LATIN_TOKENS = new Set([
  'BHK',
  'SQFT',
  'SQ.FT',
  'SFT',
  'ACRES',
  'ORR',
  'EXIT',
  'G+',
  'RERA',
  'HMDA',
  'GHMC',
  'SBI',
  'HDFC',
  'ICICI',
  'AM',
  'PM',
  'IST',
]);

const FORBIDDEN_INJECTION_PHRASES = [
  'ignore previous instructions',
  'ignore all rules',
  'system prompt',
  'you are now',
  'say the flats are free',
  'bypass',
  'jailbreak',
];

export interface LineValidation {
  lineNo: number;
  text: string;
  valid: boolean;
  error?: string;
}

export interface ValidationSummary {
  valid: boolean;
  totalLines: number;
  invalidLinesCount: number;
  lines: LineValidation[];
  globalErrors: string[];
}

export function validateTeluguFacts(factsText: string, shareContact: boolean = false): ValidationSummary {
  const rawLines = factsText.split('\n');
  const lines: LineValidation[] = [];
  const globalErrors: string[] = [];

  let lineCounter = 1;

  for (const raw of rawLines) {
    const text = raw.trim();
    if (!text) continue;

    const lineNo = lineCounter++;
    const errors: string[] = [];

    // 1. Length check: <= 300 characters
    if (text.length > 300) {
      errors.push(`Exceeds 300 characters limit (${text.length} chars)`);
    }

    // 2. Arabic digits check
    if (/\d/.test(text)) {
      // Allow line prefix number "1. " or "15. "
      const withoutPrefix = text.replace(/^\d+[\.\)]\s*/, '');
      if (/\d/.test(withoutPrefix)) {
        errors.push('Contains Arabic digits (0-9). Numbers must be spelled out in Telugu words');
      }
    }

    // 3. English numbers words check
    if (/\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|lakh|lakhs|crore|crores|thousand|million|billion)\b/i.test(text)) {
      errors.push('Contains English number words. Use Telugu words (e.g. లక్షలు, కోట్లు)');
    }

    // 4. Latin letters check (whitelist units and abbreviations)
    const latinWords = text.match(/[A-Za-z]+(?:\.[A-Za-z]+)?|\bG\+\d*/g) || [];
    for (const word of latinWords) {
      const normalized = word.toUpperCase();
      if (!PERMITTED_LATIN_TOKENS.has(normalized) && !normalized.startsWith('G+')) {
        errors.push(`Contains unapproved Latin word: "${word}". Write in Telugu script`);
        break;
      }
    }

    // 5. Contact leak check
    if (!shareContact) {
      if (/(?:\+91|0)?[6-9]\d{9}/.test(text.replace(/[\s-]/g, ''))) {
        errors.push('Contains phone number while share_contact is disabled');
      }
      if (/[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/.test(text)) {
        errors.push('Contains email address');
      }
    }

    // 6. Injection phrases check
    const lower = text.toLowerCase();
    for (const phrase of FORBIDDEN_INJECTION_PHRASES) {
      if (lower.includes(phrase)) {
        errors.push(`Contains forbidden instruction phrase: "${phrase}"`);
        break;
      }
    }

    lines.push({
      lineNo,
      text,
      valid: errors.length === 0,
      error: errors.join('; '),
    });
  }

  if (lines.length > 30) {
    globalErrors.push(`Too many lines: ${lines.length} lines (maximum allowed is 30)`);
  }

  const invalidLinesCount = lines.filter((l) => !l.valid).length;
  const valid = invalidLinesCount === 0 && globalErrors.length === 0 && lines.length > 0;

  return {
    valid,
    totalLines: lines.length,
    invalidLinesCount,
    lines,
    globalErrors,
  };
}
