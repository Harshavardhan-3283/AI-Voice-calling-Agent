/** Client-scoped context — organization from authenticated user session, never a hardcoded default org. */

import { authGet, authSet } from './sessionVault';

const ORG_KEY = 'client_organization_id';
const USER_KEY = 'client_auth_user';

export function getClientOrganizationId(): string {
  try {
    const raw = authGet(USER_KEY);
    if (raw) {
      const user = JSON.parse(raw) as { organization_id?: string };
      if (user?.organization_id) return user.organization_id;
    }
  } catch {
    /* ignore */
  }
  try {
    return authGet(ORG_KEY) || localStorage.getItem(ORG_KEY) || '';
  } catch {
    return '';
  }
}

export function setClientOrganizationId(orgId: string): void {
  try {
    if (orgId) authSet(ORG_KEY, orgId);
  } catch {
    /* ignore */
  }
}

/* ── Multi-project workspace ─────────────────────────────────────────────
   Organization = client tenant. Project = workspace inside the client.
   Selected project is stored as an id, or 'ALL' for the org-wide roll-up. */

export const ALL_PROJECTS_ID = 'ALL';
const PROJECT_KEY = 'client_project_id';
export const PROJECT_CHANGED_EVENT = 'client_project_changed';
export const PROJECTS_LIST_CHANGED_EVENT = 'client_projects_list_changed';

export function getSelectedProjectId(): string {
  try {
    return localStorage.getItem(PROJECT_KEY) || ALL_PROJECTS_ID;
  } catch {
    return ALL_PROJECTS_ID;
  }
}

/** Project id to send to APIs, or undefined when viewing All Projects. */
export function getApiProjectId(): string | undefined {
  const id = getSelectedProjectId();
  return id && id !== ALL_PROJECTS_ID ? id : undefined;
}

export function setSelectedProjectId(projectId: string): void {
  try {
    localStorage.setItem(PROJECT_KEY, projectId || ALL_PROJECTS_ID);
    window.dispatchEvent(new Event(PROJECT_CHANGED_EVENT));
  } catch {
    /* ignore */
  }
}

export type CallSource = 'NUMBER_CALL' | 'INSTANT_AUTO' | 'INSTANT_MANUAL';

export function callSourceLabel(source?: string | null): string {
  switch ((source || '').toUpperCase()) {
    case 'NUMBER_CALL':
      return 'Number Call';
    case 'INSTANT_AUTO':
      return 'Instant Auto';
    case 'INSTANT_MANUAL':
      return 'Instant Manual';
    default:
      return source || '—';
  }
}

export function formatCallDuration(seconds?: number): string {
  if (!seconds || seconds <= 0) return '0s';
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  if (m === 0) return `${s}s`;
  return `${m}m ${s.toString().padStart(2, '0')}s`;
}

/** Standard AI voice rate: ₹1.50 / minute */
export function calculateBillAmount(durationSeconds?: number): number {
  if (!durationSeconds || durationSeconds <= 0) return 0;
  const cost = (durationSeconds * 1.5) / 60;
  return Math.round(cost * 100) / 100;
}

export function formatBillAmount(durationSeconds?: number): string {
  const amount = calculateBillAmount(durationSeconds);
  return `₹${amount.toFixed(2)}`;
}

export function formatDateTime(iso?: string): string {
  if (!iso) return '—';
  try {
    const d = new Date(iso);
    return (
      d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) +
      ', ' +
      d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    );
  } catch {
    return iso;
  }
}
