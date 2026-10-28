/** Shared client-side field validators (mirror backend/app/core/validation.py). */

export const EMAIL_RE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

export function isValidEmail(value: string): boolean {
  return EMAIL_RE.test((value || '').trim());
}

export function isValidPhone(value: string): boolean {
  const digits = (value || '').replace(/\D/g, '');
  return digits.length >= 10 && digits.length <= 15;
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
  if (!isValidPhone(v)) return 'Enter a valid phone number (10–15 digits).';
  return null;
}
