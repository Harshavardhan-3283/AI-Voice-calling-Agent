/** Client portal auth session (JWT + must-change-password gate). */

import { setClientOrganizationId } from './clientContext';
import { signOutFirebase } from './firebase';

const TOKEN_KEY = 'client_access_token';
const USER_KEY = 'client_auth_user';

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
  is_super_admin?: boolean;
  client_role_id?: string | null;
  client_role_name?: string | null;
  permissions?: import('../types').TeamPermissions;
  is_access_approved?: boolean;
  subscription_status?: string;
  plan_tier?: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  must_change_password: boolean;
  user: AuthUser;
}

export function getAccessToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function getAuthUser(): AuthUser | null {
  try {
    const raw = localStorage.getItem(USER_KEY);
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
  localStorage.setItem(TOKEN_KEY, data.access_token);
  localStorage.setItem(USER_KEY, JSON.stringify(data.user));
  if (typeof window !== 'undefined' && window.location.port !== '3001') {
    localStorage.removeItem('admin_access_token');
    localStorage.removeItem('admin_user');
  }
  if (data.user.organization_id) {
    setClientOrganizationId(data.user.organization_id);
  }
}

export async function clearSession(): Promise<void> {
  try {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
    localStorage.removeItem('client_organization_id');
    localStorage.removeItem('client_project_id');
    localStorage.removeItem('client_current_page');
    localStorage.removeItem('client_company_mobile_number');
    localStorage.removeItem('selected_subscription_plan');
    localStorage.removeItem('selected_subscription_price');

    // Sweep any residual client-related items from localStorage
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
    sessionStorage.clear();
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
  localStorage.setItem(USER_KEY, JSON.stringify(user));
  if (user.organization_id) {
    setClientOrganizationId(user.organization_id);
  }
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
