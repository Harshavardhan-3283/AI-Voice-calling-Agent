/**
 * Utilities for validating and normalizing Indian phone numbers into E.164 (+91XXXXXXXXXX) format.
 */

export interface PhoneValidationResult {
  isValid: boolean;
  normalized?: string;
  error?: string;
}

/**
 * Normalizes an Indian mobile phone number into +91XXXXXXXXXX.
 * Accepts:
 *  - 10 digits starting with 6, 7, 8, 9 (e.g. 9876543210)
 *  - With country code prefix: +919876543210, 919876543210
 *  - With leading trunk zero: 09876543210
 *  - Formats with whitespace, hyphens, brackets, e.g. "+91 98765-43210"
 *
 * Returns E.164 string if valid, or throws/returns null.
 */
export function normalizeIndianPhone(input: string): string | null {
  if (!input || typeof input !== "string") {
    return null;
  }

  // Remove whitespace, hyphens, parentheses, dots
  let cleaned = input.trim().replace(/[\s\-().]/g, "");

  // Strip leading "+" if present
  if (cleaned.startsWith("+")) {
    cleaned = cleaned.slice(1);
  }

  // Strip leading 91 country code if it results in a 10 digit number
  if (cleaned.startsWith("91") && cleaned.length === 12) {
    cleaned = cleaned.slice(2);
  }

  // Strip leading 0 trunk prefix if it results in a 10 digit number
  if (cleaned.startsWith("0") && cleaned.length === 11) {
    cleaned = cleaned.slice(1);
  }

  // Must be exactly 10 digits and start with 6, 7, 8, or 9
  const indianMobileRegex = /^[6-9]\d{9}$/;
  if (!indianMobileRegex.test(cleaned)) {
    return null;
  }

  return `+91${cleaned}`;
}

/**
 * Validates whether the provided raw input is a valid Indian mobile number.
 */
export function validateIndianPhone(input: string): PhoneValidationResult {
  const normalized = normalizeIndianPhone(input);
  if (!normalized) {
    return {
      isValid: false,
      error: "Invalid Indian mobile number. Must be a 10-digit number starting with 6-9.",
    };
  }
  return {
    isValid: true,
    normalized,
  };
}

/**
 * Normalizes any phone number Exotel may send (mobile, landline ExoPhone with STD code,
 * or E.164) into E.164. Indian numbers without a country code get +91.
 * Returns null when the input cannot be a valid E.164 number.
 */
export function normalizeE164(input: string | null | undefined): string | null {
  if (!input || typeof input !== "string") {
    return null;
  }
  const cleaned = input.trim().replace(/[\s\-().]/g, "");
  if (cleaned.startsWith("+")) {
    return /^\+[1-9]\d{9,14}$/.test(cleaned) ? cleaned : null;
  }
  if (!/^\d+$/.test(cleaned)) {
    return null;
  }
  if (cleaned.length === 11 && cleaned.startsWith("0")) {
    return `+91${cleaned.slice(1)}`;
  }
  if (cleaned.length === 10) {
    return `+91${cleaned}`;
  }
  if (cleaned.length === 12 && cleaned.startsWith("91")) {
    return `+${cleaned}`;
  }
  return null;
}

/**
 * Returns the last 4 digits of a phone number for logging (never log full numbers).
 */
export function last4(phone: string | null | undefined): string {
  const digits = (phone || "").replace(/\D/g, "");
  return digits.length >= 4 ? `***${digits.slice(-4)}` : "***";
}
