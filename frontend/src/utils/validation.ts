/** Shared client-side field validators (mirror backend/app/core/validation.py). */

export const EMAIL_RE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;
export const PHONE_RE = /^\+?[0-9][0-9\s\-()]{8,18}$/;
export const MAX_DESCRIPTION_LENGTH = 500;

export function clampDescription(value: string, max = MAX_DESCRIPTION_LENGTH): string {
  return (value || '').slice(0, max);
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
