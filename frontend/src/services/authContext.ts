/** Client portal auth session (JWT) — sessionStorage only (tab-lifetime). */

import { setClientOrganizationId } from './clientContext';
import { signOutFirebase } from './firebase';
import { authGet, authRemove, authSet, wipeAuthKeys } from './sessionVault';

const TOKEN_KEY = 'client_access_token';
const USER_KEY = 'client_auth_user';

const CLIENT_AUTH_KEYS = [
  TOKEN_KEY,
  USER_KEY,
  'client_organization_id',
  'client_project_id',
  'client_current_page',
  'client_company_mobile_number',
];

export interface AuthUser {
  id: string;
  name: string;
  email: string;
  role: string;
  organization_id: string;
  organization_name?: string | null;
  must_change_password: boolean;
  avatar_url?: string | null;
  phone?: string;
  status?: string;
  /** True when this client user has a linked Google identity (sub+issuer). */
  google_linked?: boolean;
  is_super_admin?: boolean;
  client_role_id?: string | null;
  client_role_name?: string | null;
  permissions?: import('../types').TeamPermissions;
  is_access_approved?: boolean;
  subscription_status?: string;
  plan_tier?: string;
  billing_mode?: 'SUBSCRIPTION' | 'PAYG' | string;
  included_minutes?: number | null;
  rate_per_minute?: number;
  has_billing?: boolean;
  is_payg?: boolean;
  is_subscription?: boolean;
  minutes_used?: number;
  minutes_remaining?: number | null;
  quota_exhausted?: boolean;
  /** ISO start of current 30-day AI-calling window (subscription clients). */
  subscription_activated_at?: string | null;
  /** ISO end of current 30-day AI-calling window. */
  subscription_expires_at?: string | null;
  /** True when 30-day window ended — inbound/outbound AI calling blocked; CRM stays open. */
  subscription_expired?: boolean;
  subscription_days_remaining?: number | null;
  subscription_validity_days?: number;
  platform_permissions?: import('../types').PlatformPermissions | null;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  must_change_password: boolean;
  user: AuthUser;
}

export function getAccessToken(): string | null {
  return authGet(TOKEN_KEY);
}

export function getAuthUser(): AuthUser | null {
  try {
    const raw = authGet(USER_KEY);
    if (!raw) return null;
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export function isAuthenticated(): boolean {
  return Boolean(getAccessToken() && getAuthUser());
}

export function mustChangePassword(): boolean {
  return Boolean(getAuthUser()?.must_change_password);
}

export function persistSession(data: LoginResponse): void {
  authSet(TOKEN_KEY, data.access_token);
  authSet(USER_KEY, JSON.stringify(data.user));
  // Never keep admin + client sessions mixed in durable storage
  authRemove('admin_access_token');
  authRemove('admin_user');
  if (typeof window !== 'undefined' && window.location.port !== '3001') {
    try {
      localStorage.removeItem('admin_access_token');
      localStorage.removeItem('admin_user');
    } catch {
      /* ignore */
    }
  }
  if (data.user.organization_id) {
    setClientOrganizationId(data.user.organization_id);
  }
}

export async function clearSession(): Promise<void> {
  wipeAuthKeys(CLIENT_AUTH_KEYS);

  try {
    localStorage.removeItem('selected_subscription_plan');
    localStorage.removeItem('selected_subscription_price');
    const keysToRemove: string[] = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (
        k &&
        (k.startsWith('client_') ||
          k.startsWith('selected_subscription_') ||
          k === TOKEN_KEY ||
          k === USER_KEY)
      ) {
        keysToRemove.push(k);
      }
    }
    keysToRemove.forEach((k) => localStorage.removeItem(k));
  } catch {
    /* ignore */
  }

  try {
    for (const k of [...CLIENT_AUTH_KEYS]) {
      sessionStorage.removeItem(k);
    }
  } catch {
    /* ignore */
  }

  try {
    await signOutFirebase();
  } catch {
    /* ignore */
  }
}

export function updateAuthUser(user: AuthUser): void {
  authSet(USER_KEY, JSON.stringify(user));
  if (user.organization_id) {
    setClientOrganizationId(user.organization_id);
  }
}

/** True for self-signup subscription clients (minute quota, no ₹ billing). */
export function isSubscriptionClient(user: AuthUser | null = getAuthUser()): boolean {
  if (!user) return false;
  if (user.is_payg === true || user.has_billing === true) return false;
  const mode = String(user.billing_mode || '').toUpperCase();
  if (mode === 'PAYG') return false;
  const tier = String(user.plan_tier || '')
    .toUpperCase()
    .replace(/-/g, '_');
  if (['PAY_AS_YOU_GO', 'PAYG', 'PAY_AS_YOUGO', 'CUSTOM'].includes(tier)) return false;
  if (mode === 'SUBSCRIPTION') return true;
  if (['STARTER', 'GROWTH', 'BUSINESS'].includes(tier)) return true;
  if (user.is_subscription === true) return true;
  return false;
}

/** True for Pay as you go (PAYG / Custom) accounts. */
export function isPayAsYouGoClient(user: AuthUser | null = getAuthUser()): boolean {
  if (!user) return false;
  if (user.is_payg === true) return true;
  const mode = String(user.billing_mode || '').toUpperCase();
  if (mode === 'PAYG') return true;
  if (mode === 'SUBSCRIPTION') return false;
  const tier = String(user.plan_tier || '')
    .toUpperCase()
    .replace(/-/g, '_');
  if (['PAY_AS_YOU_GO', 'PAYG', 'PAY_AS_YOUGO', 'CUSTOM'].includes(tier)) return true;
  if (['STARTER', 'GROWTH', 'BUSINESS'].includes(tier)) return false;
  return !isSubscriptionClient(user);
}

/**
 * Landing-page signup users who must complete / await the access-request form.
 * Admin-created PAYG clients (is_access_approved true / ACTIVE) never hit this gate.
 */
export function needsSubscriptionAccessGate(user: AuthUser | null = getAuthUser()): boolean {
  if (!user) return false;
  if (isPayAsYouGoClient(user)) return false;
  if (user.is_access_approved === false) return true;
  const status = String(user.subscription_status || '').toUpperCase();
  if (['PENDING_APPROVAL', 'REJECTED', 'PENDING'].includes(status)) return true;
  const mode = String(user.billing_mode || '').toUpperCase();
  if (mode === 'SUBSCRIPTION' && user.is_access_approved !== true) return true;
  return false;
}

/** True for admin-created Pay-as-you-go clients (Bill / Paid / Pending / Overdue). */
export function clientHasBilling(user: AuthUser | null = getAuthUser()): boolean {
  return isPayAsYouGoClient(user);
}

/**
 * Projects can only be created / managed by the Client Super Admin,
 * OR by any user who has all permissions across the entire system.
 */
export function canUserManageProjects(user: AuthUser | null): boolean {
  if (!user) return false;
  if (user.is_super_admin) return true;
  const perms = user.permissions;
  if (!perms) return false;
  if (perms.projects !== 'ALL') return false;
  const pages = perms.pages || {};
  const coreModules = [
    'projects',
    'manage-users',
    'dashboard',
    'training-room',
    'number-calls',
    'instant-call',
    'appointments',
    'api-key',
    'analytics',
  ];
  return coreModules.every((m) => Boolean(pages[m]));
}
