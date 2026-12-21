/** Admin portal session (port 3001) — sessionStorage only (tab-lifetime). */

import { authGet, authRemove, authSet, wipeAuthKeys } from './sessionVault';

const ADMIN_TOKEN_KEY = 'admin_access_token';
const ADMIN_USER_KEY = 'admin_user';

export interface AdminUserInfo {
  id: string;
  name: string;
  email: string;
  role: string;
  status?: string;
  portal?: string;
  mfa_enabled?: boolean;
}

export function getAdminToken(): string | null {
  return authGet(ADMIN_TOKEN_KEY);
}

export function getAdminUser(): AdminUserInfo | null {
  try {
    const raw = authGet(ADMIN_USER_KEY);
    return raw ? (JSON.parse(raw) as AdminUserInfo) : null;
  } catch {
    return null;
  }
}

export function persistAdminSession(token: string, admin: AdminUserInfo) {
  authSet(ADMIN_TOKEN_KEY, token);
  authSet(ADMIN_USER_KEY, JSON.stringify(admin));
}

export function clearAdminSession() {
  wipeAuthKeys([ADMIN_TOKEN_KEY, ADMIN_USER_KEY]);
  authRemove('admin_current_page');
  try {
    localStorage.removeItem('admin_current_page');
  } catch {
    /* ignore */
  }
}

export function isAdminAuthenticated(): boolean {
  return !!getAdminToken();
}
