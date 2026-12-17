/** Shared client-side field validators (mirror backend/app/core/validation.py). */

export const EMAIL_RE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;
export const PHONE_RE = /^\+?[0-9][0-9\s\-()]{8,18}$/;
export const MAX_DESCRIPTION_LENGTH = 500;
export const DEFAULT_INDIAN_PHONE_PREFIX = '+91';

export function clampDescription(value: string, max = MAX_DESCRIPTION_LENGTH): string {
  return (value || '').slice(0, max);
}

/** Capitalize the first alphabetic letter of name, comment, or general text entries. */
export function capitalizeFirst(value: string): string {
  if (!value) return value;
  return value.replace(/^(\s*)([a-z])/, (_, ws: string, ch: string) => `${ws}${ch.toUpperCase()}`);
}

/** Lock +91 prefix on mobile number inputs so users cannot clear or delete it. */
export function enforceIndianPhonePrefix(
  rawValue: string,
  previousValue: string = DEFAULT_INDIAN_PHONE_PREFIX
): string {
  const trimmed = (rawValue || '').trimStart();
  if (!trimmed || trimmed === '+' || trimmed === '+9') {
    return DEFAULT_INDIAN_PHONE_PREFIX;
  }
  if (previousValue === DEFAULT_INDIAN_PHONE_PREFIX && (trimmed === '91' || trimmed === '1')) {
    return DEFAULT_INDIAN_PHONE_PREFIX;
  }
  if (trimmed.startsWith(DEFAULT_INDIAN_PHONE_PREFIX)) {
    const restDigits = trimmed.slice(3).replace(/\D/g, '').slice(0, 10);
    return `${DEFAULT_INDIAN_PHONE_PREFIX}${restDigits}`;
  }
  if (
    previousValue.startsWith(DEFAULT_INDIAN_PHONE_PREFIX) &&
    (/^(\+9|\+1)$/.test(trimmed) || /^\+1\d/.test(trimmed) || /^\+9[02-9]/.test(trimmed))
  ) {
    const digitsOnly = trimmed.replace(/\D/g, '');
    if (digitsOnly.length === 10 && /^[6-9]/.test(digitsOnly)) {
      return `${DEFAULT_INDIAN_PHONE_PREFIX}${digitsOnly}`;
    }
    const restDigits = trimmed.slice(2).replace(/\D/g, '').slice(0, 10);
    return `${DEFAULT_INDIAN_PHONE_PREFIX}${restDigits}`;
  }
  const allDigits = trimmed.replace(/\D/g, '');
  if (!allDigits) return DEFAULT_INDIAN_PHONE_PREFIX;
  if (allDigits.length >= 12 && allDigits.startsWith('91')) {
    return `${DEFAULT_INDIAN_PHONE_PREFIX}${allDigits.slice(2, 12)}`;
  }
  if (allDigits.length >= 11 && allDigits.startsWith('0')) {
    return `${DEFAULT_INDIAN_PHONE_PREFIX}${allDigits.slice(1, 11)}`;
  }
  return `${DEFAULT_INDIAN_PHONE_PREFIX}${allDigits.slice(0, 10)}`;
}

/** Prevent Backspace/Delete from erasing the +91 prefix when caret is inside [0, 3]. */
export function protectPhonePrefixKeyDown(e: {
  key: string;
  currentTarget: HTMLInputElement;
  preventDefault: () => void;
}): void {
  const start = e.currentTarget.selectionStart ?? 0;
  const end = e.currentTarget.selectionEnd ?? 0;
  if (start === end) {
    if (e.key === 'Backspace' && start <= DEFAULT_INDIAN_PHONE_PREFIX.length) {
      e.preventDefault();
    } else if (e.key === 'Delete' && start < DEFAULT_INDIAN_PHONE_PREFIX.length) {
      e.preventDefault();
    }
  }
}

/** True only when digits exist after the default +91 prefix. */
export function hasPhoneDigitsAfterPrefix(value?: string | null): boolean {
  const trimmed = (value || '').trim();
  if (!trimmed) return false;
  const after = trimmed.startsWith(DEFAULT_INDIAN_PHONE_PREFIX)
    ? trimmed.slice(DEFAULT_INDIAN_PHONE_PREFIX.length)
    : trimmed;
  return after.replace(/\D/g, '').length > 0;
}

/** Return empty string when only bare +91 prefix is present (for optional fields/live hints). */
export function stripBarePhonePrefix(value?: string | null): string {
  return hasPhoneDigitsAfterPrefix(value) ? (value || '').trim() : '';
}

/** Prefill existing phone into locked +91 input state cleanly. */
export function formatPhoneWithDefaultPrefix(value?: string | null): string {
  const trimmed = (value || '').trim();
  if (!trimmed) return DEFAULT_INDIAN_PHONE_PREFIX;
  return enforceIndianPhonePrefix(trimmed, '');
}

export function isValidEmail(value: string): boolean {
  return EMAIL_RE.test((value || '').trim());
}

export function isValidPhone(value: string): boolean {
  const v = (value || '').trim();
  if (!v || !PHONE_RE.test(v)) return false;
  const digits = v.replace(/\D/g, '');
  if (v.startsWith('+')) {
    if (digits.startsWith('91')) {
      return digits.length === 12;
    }
    return digits.length >= 10 && digits.length <= 15;
  }
  return (
    digits.length === 10 ||
    (digits.length === 11 && digits.startsWith('0')) ||
    (digits.length === 12 && digits.startsWith('91'))
  );
}

export function requireTrimmed(value: string, label = 'This field'): string | null {
  if (!(value || '').trim()) return `${label} is required.`;
  return null;
}

export function validateEmailField(value: string, required = true): string | null {
  const v = (value || '').trim();
  if (!v) return required ? 'Email is required.' : null;
  if (!isValidEmail(v)) return 'Enter a valid email address (e.g. name@company.com).';
  return null;
}

export function validatePhoneField(value: string, required = true): string | null {
  const v = (value || '').trim();
  if (!v) return required ? 'Phone number is required.' : null;
  if (/[^0-9+\s\-()]/.test(v)) {
    return 'Enter a valid phone number (digits only, 10 digits or +country code).';
  }
  const digits = v.replace(/\D/g, '');
  if (v.startsWith('+')) {
    if (digits.startsWith('91') && digits.length !== 12) {
      return 'Indian number with +91 must have 10 digits after +91 (e.g. +91 98765 43210).';
    }
    if (digits.length < 10 || digits.length > 15) {
      return 'Enter a valid international number (+country code and 10–15 digits).';
    }
  } else if (
    !(
      digits.length === 10 ||
      (digits.length === 11 && digits.startsWith('0')) ||
      (digits.length === 12 && digits.startsWith('91'))
    )
  ) {
    return 'Enter a 10-digit mobile number or include +country code (e.g. +91 98765 43210).';
  }
  if (!PHONE_RE.test(v)) {
    return 'Enter a valid phone number (e.g. 9876543210 or +91 98765 43210).';
  }
  return null;
}
