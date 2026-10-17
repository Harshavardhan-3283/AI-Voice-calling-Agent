/** Client portal auth session (JWT + must-change-password gate). */

import { setClientOrganizationId } from './clientContext';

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
  if (data.user.organization_id) {
    setClientOrganizationId(data.user.organization_id);
  }
}

export function clearSession(): void {
  try {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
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
