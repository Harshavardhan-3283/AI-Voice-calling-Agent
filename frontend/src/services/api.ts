import {
  AIPerformanceData,
  CallSession,
  KnowledgeDocument,
  ApiKeyItem,
  AutoCallSettings,
  RecentApiSubmissionItem
} from '../types';

import { getApiProjectId } from './clientContext';
import { authGet, authRemove, authSet, getCookieValue } from './sessionVault';

const API_BASE = '/api/v1';

/** Selected project workspace for client-portal reads/writes (undefined = All Projects). */
function projParam(params?: { project_id?: string }): string | undefined {
  if (params && 'project_id' in params) return params.project_id || undefined;
  return getApiProjectId();
}

function withProject(url: string): string {
  const pid = getApiProjectId();
  if (!pid) return url;
  return `${url}${url.includes('?') ? '&' : '?'}project_id=${encodeURIComponent(pid)}`;
}

function authHeaders(url: string = ''): Record<string, string> {
  try {
    const isCompanyAdminEndpoint = url.includes('/company') || url.includes('/auth/admin');
    const isCompanyAdminContext =
      typeof window !== 'undefined' &&
      (window.location.port === '3001' || window.location.pathname.startsWith('/admin'));

    const adminToken = authGet('admin_access_token');
    const clientToken = authGet('client_access_token');

    // 1. Company Admin endpoints (/company/*, /auth/admin/*): strictly send admin token
    if (isCompanyAdminEndpoint) {
      if (adminToken) return { Authorization: `Bearer ${adminToken}` };
      if (clientToken) return { Authorization: `Bearer ${clientToken}` };
    }

    // 2. Client Portal endpoints (/auth/change-password, /auth/me, /team/*, /projects/*, etc.): strictly send client token
    if (!isCompanyAdminContext || url.includes('/auth/change-password') || url.includes('/auth/me')) {
      if (clientToken) return { Authorization: `Bearer ${clientToken}` };
    }

    // 3. Admin portal context general fallback
    if (isCompanyAdminContext && adminToken) {
      return { Authorization: `Bearer ${adminToken}` };
    }

    // 4. Default fallback
    if (clientToken) return { Authorization: `Bearer ${clientToken}` };
    if (adminToken) return { Authorization: `Bearer ${adminToken}` };
  } catch {
    /* ignore */
  }
  return {};
}

let clientRefreshInFlight: Promise<string | null> | null = null;
let adminRefreshInFlight: Promise<string | null> | null = null;

function isAdminPortalRequest(url: string): boolean {
  if (url.includes('/company') || url.includes('/auth/admin')) return true;
  if (url.includes('/auth/change-password') || url.includes('/auth/me') || url.includes('/auth/refresh')) return false;
  return (
    typeof window !== 'undefined' &&
    (window.location.port === '3001' || window.location.pathname.startsWith('/admin'))
  );
}

function csrfHeaders(method?: string): Record<string, string> {
  const m = (method || 'GET').toUpperCase();
  if (m === 'GET' || m === 'HEAD' || m === 'OPTIONS') return {};
  const csrf = getCookieValue('crm_csrf_token');
  return csrf ? { 'X-CSRF-Token': csrf } : {};
}

export async function refreshPortalAccessToken(kind: 'client' | 'admin'): Promise<string | null> {
  if (kind === 'admin') {
    if (adminRefreshInFlight) return adminRefreshInFlight;
    adminRefreshInFlight = (async () => {
      try {
        const res = await fetch(`${API_BASE}/auth/admin/refresh`, {
          method: 'POST',
          credentials: 'include',
          headers: {
            'Content-Type': 'application/json',
            ...csrfHeaders('POST'),
          },
          body: JSON.stringify({}),
        });
        if (!res.ok) return null;
        const data = await res.json();
        if (data?.access_token) {
          authSet('admin_access_token', data.access_token);
          if (data.admin) authSet('admin_user', JSON.stringify(data.admin));
          return data.access_token as string;
        }
        return null;
      } catch {
        return null;
      } finally {
        adminRefreshInFlight = null;
      }
    })();
    return adminRefreshInFlight;
  }

  if (clientRefreshInFlight) return clientRefreshInFlight;
  clientRefreshInFlight = (async () => {
    try {
      const res = await fetch(`${API_BASE}/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
          ...csrfHeaders('POST'),
        },
        body: JSON.stringify({}),
      });
      if (!res.ok) return null;
      const data = await res.json();
      if (data?.access_token) {
        authSet('client_access_token', data.access_token);
        if (data.user) authSet('client_auth_user', JSON.stringify(data.user));
        return data.access_token as string;
      }
      return null;
    } catch {
      return null;
    } finally {
      clientRefreshInFlight = null;
    }
  })();
  return clientRefreshInFlight;
}

async function fetchJson<T>(url: string, options?: RequestInit, _retried = false): Promise<T> {
  const { headers: optionHeaders, ...rest } = options || {};
  let response: Response;
  try {
    response = await fetch(url, {
      ...rest,
      credentials: rest.credentials ?? 'include',
      headers: {
        'Content-Type': 'application/json',
        ...csrfHeaders(rest.method),
        ...authHeaders(url),
        ...(optionHeaders as Record<string, string> | undefined),
      },
    });
  } catch {
    throw new Error(
      'Cannot reach API. Start the backend (port 8000) and open Admin on http://localhost:3001 (npm run dev:admin).'
    );
  }
  const skipAutoRefresh =
    _retried ||
    url.includes('/auth/login') ||
    url.includes('/auth/admin/login') ||
    url.includes('/auth/refresh') ||
    url.includes('/auth/admin/refresh') ||
    url.includes('/auth/mfa/verify') ||
    url.includes('/auth/forgot-password') ||
    url.includes('/auth/reset-password') ||
    url.includes('/auth/logout') ||
    url.includes('/auth/admin/logout');
  if (response.status === 401 && !skipAutoRefresh) {
    const portalKind: 'admin' | 'client' = isAdminPortalRequest(url) ? 'admin' : 'client';
    const nextToken = await refreshPortalAccessToken(portalKind);
    if (nextToken) {
      return fetchJson<T>(url, options, true);
    }
  }
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const errBody = await response.json();
      if (typeof errBody?.detail === 'string') detail = errBody.detail;
      else if (errBody?.detail) detail = JSON.stringify(errBody.detail);
      else detail = JSON.stringify(errBody);
    } catch {
      try {
        detail = (await response.text()) || detail;
      } catch {
        /* ignore */
      }
    }
    // 502 from Instant Call usually means the voice platform is unreachable — not that CRM :8000 is down.
    if (response.status === 502) {
      const hint =
        detail && detail !== response.statusText
          ? detail
          : 'Voice calling service unavailable. Ensure the Voice API is running (port 3000) and VOICE_API_URL points to it.';
      throw new Error(hint);
    }
    if (
      response.status === 403 &&
      /\bdeactivated\b/i.test(detail) &&
      !url.includes('/auth/login') &&
      !url.includes('/auth/google') &&
      !url.includes('/auth/profile') &&
      !url.includes('/public/') &&
      !url.includes('/applications/submit')
    ) {
      const isCompanyAdmin =
        typeof window !== 'undefined' &&
        (window.location.port === '3001' || window.location.pathname.startsWith('/admin'));
      if (!isCompanyAdmin && authGet('client_access_token') && typeof window !== 'undefined') {
        window.dispatchEvent(
          new CustomEvent('client_session_deactivated', { detail: { message: detail } })
        );
      }
    }
    if (response.status === 401 && (detail.toLowerCase().includes('token') || detail.toLowerCase().includes('authenticated'))) {
      const isCompanyAdmin = typeof window !== 'undefined' &&
        (window.location.port === '3001' || window.location.pathname.startsWith('/admin'));
      if (isCompanyAdmin) {
        authRemove('admin_access_token');
        authRemove('admin_user');
      } else {
        authRemove('client_access_token');
        authRemove('client_auth_user');
      }
      if (typeof window !== 'undefined' && !window.location.pathname.includes('/login')) {
        window.location.href = isCompanyAdmin ? '/admin/login' : '/login';
      }
    }
    throw new Error(detail || `API Error ${response.status}`);
  }
  return response.json();
}

export const api = {
  // Client team (multi-user: roles + sub-admins, own org only)
  getTeamOverview: () =>
    fetchJson<import('../types').TeamOverview>(`${API_BASE}/team/overview`),
  createTeamRole: (payload: { name: string; description?: string; permissions: import('../types').TeamPermissions }) =>
    fetchJson<{ success: boolean; role: import('../types').TeamRole }>(`${API_BASE}/team/roles`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateTeamRole: (roleId: string, payload: { name: string; description?: string; permissions: import('../types').TeamPermissions }) =>
    fetchJson<{ success: boolean; role: import('../types').TeamRole }>(`${API_BASE}/team/roles/${roleId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteTeamRole: (roleId: string) =>
    fetchJson<{ success: boolean; message: string }>(`${API_BASE}/team/roles/${roleId}`, { method: 'DELETE' }),
  createTeamUser: (payload: {
    name: string;
    email: string;
    phone?: string;
    password?: string;
    client_role_id: string;
    permissions?: import('../types').TeamPermissions;
  }) =>
    fetchJson<{
      success: boolean;
      message: string;
      temp_password?: string | null;
      email_sent?: boolean;
      email_detail?: string;
      user: import('../types').TeamUser;
    }>(`${API_BASE}/team/users`, { method: 'POST', body: JSON.stringify(payload) }),
  updateTeamUser: (
    userId: string,
    payload: {
      name?: string;
      phone?: string;
      client_role_id?: string;
      status?: string;
      permissions?: import('../types').TeamPermissions;
      clear_permission_overrides?: boolean;
    }
  ) =>
    fetchJson<{ success: boolean; user: import('../types').TeamUser }>(`${API_BASE}/team/users/${userId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deactivateTeamUser: (userId: string) =>
    fetchJson<{ success: boolean; message: string }>(`${API_BASE}/team/users/${userId}`, { method: 'DELETE' }),

  // Projects (multi-project workspace inside one client Organization)
  getProjects: (includeArchived = false) =>
    fetchJson<import('../types').ProjectItem[]>(
      `${API_BASE}/projects${includeArchived ? '?include_archived=true' : ''}`
    ),
  createProject: (payload: import('../types').ProjectCreatePayload) =>
    fetchJson<import('../types').ProjectItem>(`${API_BASE}/projects`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateProject: (projectId: string, payload: Partial<import('../types').ProjectItem>) =>
    fetchJson<import('../types').ProjectItem>(`${API_BASE}/projects/${projectId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  softArchiveProject: (projectId: string) =>
    fetchJson<import('../types').ProjectItem>(`${API_BASE}/projects/${projectId}`, {
      method: 'PATCH',
      body: JSON.stringify({ status: 'ARCHIVED' }),
    }),
  archiveProject: (projectId: string) =>
    fetchJson<{ success: boolean; project_id: string; status: string }>(
      `${API_BASE}/projects/${projectId}`,
      { method: 'DELETE' }
    ),
  unarchiveProject: (projectId: string) =>
    fetchJson<import('../types').ProjectItem>(`${API_BASE}/projects/${projectId}`, {
      method: 'PATCH',
      body: JSON.stringify({ status: 'ACTIVE' }),
    }),
  getVobizInventory: (params: { country?: string; search?: string; page?: number; per_page?: number } = {}) => {
    const qs = new URLSearchParams();
    if (params.country) qs.set('country', params.country);
    if (params.search) qs.set('search', params.search);
    if (params.page) qs.set('page', String(params.page));
    if (params.per_page) qs.set('per_page', String(params.per_page));
    const q = qs.toString();
    return fetchJson<import('../types').VobizInventoryResponse>(
      `${API_BASE}/projects/vobiz/inventory${q ? `?${q}` : ''}`
    );
  },
  getVobizOwnedNumbers: (params: { search?: string; page?: number; per_page?: number } = {}) => {
    const qs = new URLSearchParams();
    if (params.search) qs.set('search', params.search);
    if (params.page) qs.set('page', String(params.page));
    if (params.per_page) qs.set('per_page', String(params.per_page));
    const q = qs.toString();
    return fetchJson<import('../types').VobizOwnedResponse>(
      `${API_BASE}/projects/vobiz/owned${q ? `?${q}` : ''}`
    );
  },
  buyProjectNumber: (projectId: string, payload: { e164: string; currency?: string }) =>
    fetchJson<{ project: import('../types').ProjectItem; purchase: any }>(
      `${API_BASE}/projects/${projectId}/buy-number`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),
  assignProjectNumber: (projectId: string, phone: string | null) =>
    fetchJson<{ project: import('../types').ProjectItem }>(
      `${API_BASE}/projects/${projectId}/assign-number`,
      {
        method: 'POST',
        body: JSON.stringify({ phone }),
      }
    ),
  releaseProjectNumber: (projectId: string, e164: string) =>
    fetchJson<{ project: import('../types').ProjectItem; released: string }>(
      `${API_BASE}/projects/${projectId}/release-number`,
      {
        method: 'POST',
        body: JSON.stringify({ e164 }),
      }
    ),

  // Auth
  login: (email: string, password: string) =>
    fetchJson<import('./authContext').LoginResponse>(`${API_BASE}/auth/login`, {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),

  refreshClientSession: () =>
    fetchJson<import('./authContext').LoginResponse>(`${API_BASE}/auth/refresh`, {
      method: 'POST',
      body: JSON.stringify({}),
    }),

  logoutClient: () =>
    fetchJson<{ success: boolean; message?: string }>(`${API_BASE}/auth/logout`, {
      method: 'POST',
      body: JSON.stringify({}),
    }),

  verifyMfa: (challenge_token: string, code: string) =>
    fetchJson<any>(`${API_BASE}/auth/mfa/verify`, {
      method: 'POST',
      body: JSON.stringify({ challenge_token, code }),
    }),

  mfaSetup: () =>
    fetchJson<{ secret: string; otpauth_uri: string }>(`${API_BASE}/auth/mfa/setup`, {
      method: 'POST',
    }),

  mfaEnable: (code: string) =>
    fetchJson<{ success: boolean; mfa_enabled: boolean; recovery_codes: string[] }>(`${API_BASE}/auth/mfa/enable`, {
      method: 'POST',
      body: JSON.stringify({ code }),
    }),

  mfaDisable: (current_password: string, code: string) =>
    fetchJson<{ success: boolean; mfa_enabled: boolean }>(`${API_BASE}/auth/mfa/disable`, {
      method: 'POST',
      body: JSON.stringify({ current_password, code }),
    }),

  forgotPassword: (email: string) =>
    fetchJson<{ success: boolean; message: string }>(`${API_BASE}/auth/forgot-password`, {
      method: 'POST',
      body: JSON.stringify({ email }),
    }),

  resetPassword: (token: string, new_password: string) =>
    fetchJson<{ success: boolean; message: string }>(`${API_BASE}/auth/reset-password`, {
      method: 'POST',
      body: JSON.stringify({ token, new_password }),
    }),

  signup: (payload: {
    email: string;
    password: string;
    name?: string;
    business_name?: string;
    account_type?: 'COMPANY' | 'INDIVIDUAL';
    plan?: string;
    price?: string;
  }) =>
    fetchJson<import('./authContext').LoginResponse & { selected_plan?: string; account_type?: string }>(
      `${API_BASE}/auth/signup`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),

  /** Browser redirect into backend Google OAuth start (authorization code + state). */
  googleStartUrl: (opts: { mode: 'signup' | 'login'; plan?: string; return_to?: string }) => {
    const sp = new URLSearchParams();
    sp.set('mode', opts.mode);
    if (opts.plan) sp.set('plan', opts.plan);
    if (opts.return_to) sp.set('return_to', opts.return_to);
    return `${API_BASE}/auth/google/start?${sp.toString()}`;
  },

  /** Authenticated: start Google account linking (returns authorize_url). */
  googleLinkStart: (return_to?: string) => {
    const sp = new URLSearchParams();
    if (return_to) sp.set('return_to', return_to);
    const q = sp.toString();
    return fetchJson<{ success: boolean; authorize_url: string }>(
      `${API_BASE}/auth/google/link/start${q ? `?${q}` : ''}`,
      { method: 'POST' }
    );
  },

  /** Exchange one-time ticket from OAuth callback for JWT session. */
  googleExchange: (ticket: string) =>
    fetchJson<
      import('./authContext').LoginResponse & {
        selected_plan?: string;
        created?: boolean;
      }
    >(`${API_BASE}/auth/google/exchange`, {
      method: 'POST',
      body: JSON.stringify({ ticket }),
    }),

  adminLogin: (email: string, password: string) =>
    fetchJson<{
      access_token?: string;
      token_type?: string;
      mfa_required?: boolean;
      challenge_token?: string;
      admin?: { id: string; name: string; email: string; role: string; status?: string; mfa_enabled?: boolean };
    }>(`${API_BASE}/auth/admin/login`, {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),

  refreshAdminSession: () =>
    fetchJson<{
      access_token: string;
      token_type: string;
      admin: { id: string; name: string; email: string; role: string; status?: string; mfa_enabled?: boolean };
    }>(`${API_BASE}/auth/admin/refresh`, {
      method: 'POST',
      body: JSON.stringify({}),
    }),

  logoutAdmin: () =>
    fetchJson<{ success: boolean; message?: string }>(`${API_BASE}/auth/admin/logout`, {
      method: 'POST',
      body: JSON.stringify({}),
    }),

  adminMfaSetup: () =>
    fetchJson<{ secret: string; otpauth_uri: string }>(`${API_BASE}/auth/admin/mfa/setup`, {
      method: 'POST',
    }),

  adminMfaEnable: (code: string) =>
    fetchJson<{ success: boolean; mfa_enabled: boolean; recovery_codes: string[] }>(`${API_BASE}/auth/admin/mfa/enable`, {
      method: 'POST',
      body: JSON.stringify({ code }),
    }),

  adminMfaDisable: (current_password: string, code: string) =>
    fetchJson<{ success: boolean; mfa_enabled: boolean }>(`${API_BASE}/auth/admin/mfa/disable`, {
      method: 'POST',
      body: JSON.stringify({ current_password, code }),
    }),

  adminMe: () =>
    fetchJson<{ id: string; name: string; email: string; role: string; status?: string }>(
      `${API_BASE}/auth/admin/me`
    ),

  adminChangePassword: (current_password: string, new_password: string) =>
    fetchJson<{ success: boolean; message: string }>(`${API_BASE}/auth/admin/change-password`, {
      method: 'POST',
      body: JSON.stringify({ current_password, new_password }),
    }),

  changePassword: (current_password: string, new_password: string) =>
    fetchJson<{
      access_token: string;
      token_type: string;
      must_change_password: boolean;
      user: import('./authContext').AuthUser;
      success: boolean;
      message: string;
    }>(
      `${API_BASE}/auth/change-password`,
      {
        method: 'POST',
        body: JSON.stringify({ current_password, new_password }),
      }
    ),

  getMe: () => fetchJson<import('./authContext').AuthUser>(`${API_BASE}/auth/me`),

  getClientProfile: () =>
    fetchJson<{
      user: import('./authContext').AuthUser;
      organization: {
        id: string;
        name: string;
        slug?: string;
        business_type?: string | null;
        address?: string | null;
        contact_name?: string | null;
        contact_email?: string | null;
        contact_phone?: string | null;
        timezone?: string | null;
        business_hours_start?: string | null;
        business_hours_end?: string | null;
        status?: string | null;
        billing_status?: string | null;
        website_url?: string | null;
        receiving_phone_number?: string | null;
        created_at?: string | null;
      } | null;
    }>(`${API_BASE}/auth/profile`),

  retryCall: (callId: string) =>
    fetchJson<any>(`${API_BASE}/calls/${callId}/retry`, {
      method: 'POST',
    }),
  batchRetryCalls: (callIds: string[]) =>
    fetchJson<{ total: number; succeeded: number; failed: number; results: any[] }>(`${API_BASE}/calls/batch-retry`, {
      method: 'POST',
      body: JSON.stringify({ call_ids: callIds }),
    }),

  // Analytics
  getAIPerformance: (dateRange = 'last_30_days') =>
    fetchJson<AIPerformanceData>(withProject(`${API_BASE}/analytics/ai-performance?date_range=${dateRange}`)),
  getOverallDashboard: (projectId = 'ALL', status = 'ALL', viewMode = 'monthly') => {
    const params = new URLSearchParams();
    if (projectId) params.set('project_id', projectId);
    if (status) params.set('status', status);
    if (viewMode) params.set('view_mode', viewMode);
    return fetchJson<import('../types').OverallDashboardResponse>(
      `${API_BASE}/analytics/overall-dashboard?${params.toString()}`
    );
  },

  // Calls
  getCalls: (params?: {
    status?: string;
    organization_id?: string;
    project_id?: string;
    search?: string;
    direction?: string;
    call_source?: string;
    outcome?: string;
    date_from?: string;
    date_to?: string;
    limit?: number;
    offset?: number;
  }) => {
    const searchParams = new URLSearchParams();
    if (params?.status) searchParams.append('status', params.status);
    const pid = projParam(params);
    if (pid) searchParams.append('project_id', pid);
    if (params?.organization_id) searchParams.append('organization_id', params.organization_id);
    if (params?.search) searchParams.append('search', params.search);
    if (params?.direction) searchParams.append('direction', params.direction);
    if (params?.call_source) searchParams.append('call_source', params.call_source);
    if (params?.outcome) searchParams.append('outcome', params.outcome);
    if (params?.date_from) searchParams.append('date_from', params.date_from);
    if (params?.date_to) searchParams.append('date_to', params.date_to);
    if (params?.limit) searchParams.append('limit', params.limit.toString());
    if (params?.offset != null) searchParams.append('offset', params.offset.toString());
    return fetchJson<CallSession[]>(`${API_BASE}/calls?${searchParams.toString()}`);
  },
  getCallDetails: (callId: string) =>
    fetchJson<CallSession>(`${API_BASE}/calls/${callId}`),
  getRecordingPlaybackUrl: async (callId: string): Promise<{ url: string; revokeWhenDone: boolean }> => {
    let response: Response;
    try {
      const recUrl = `${API_BASE}/calls/${callId}/recording`;
      response = await fetch(recUrl, { headers: authHeaders(recUrl) });
    } catch {
      throw new Error('Cannot reach API.');
    }
    if (!response.ok) throw new Error(response.status === 404 ? 'No recording for this call' : 'Recording unavailable');
    const contentType = response.headers.get('content-type') || '';
    if (contentType.startsWith('audio/')) {
      return { url: URL.createObjectURL(await response.blob()), revokeWhenDone: true };
    }
    const legacy = await response.json() as { playback_url: string };
    return { url: legacy.playback_url, revokeWhenDone: false };
  },

  // Leads
  bulkImportLeads: (payload: {
    leads: any[];
    queue_calls?: boolean;
    batch_id?: string;
    language?: string;
    project_id?: string;
    file_name?: string;
    rows_in_file?: number;
    skipped_count?: number;
  }) =>
    fetchJson<{
      success: boolean;
      batch_id: string;
      imported_count: number;
      existing_leads_count?: number;
      queued_for_call: number;
      skipped_duplicates?: number;
      invalid_count?: number;
      queue_failed_count?: number;
      invalid_rows?: { row?: number; reason?: string; phone?: string }[];
      message: string;
    }>(`${API_BASE}/leads/bulk-import`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getLatestBulkUpload: (projectId?: string) => {
    const params = new URLSearchParams();
    if (projectId) params.set('project_id', projectId);
    const q = params.toString();
    return fetchJson<{
      batch_id: string | null;
      rows: Array<{
        name: string;
        phone: string;
        email?: string;
        city?: string;
        lead_context?: string;
        language?: string;
        jobStatus?: string;
        callStatus?: string | null;
        outcome?: string | null;
        error?: string | null;
        callSessionId?: string | null;
        uploadedAt?: string;
      }>;
      confirm: {
        fileName: string;
        rowsInFile: number;
        extracted: number;
        placed: number;
        failed: number;
        skipped: number;
        status: 'Completed' | 'Partial' | 'Failed' | 'Processing' | 'Queued' | 'Uploaded';
      } | null;
    }>(`${API_BASE}/leads/bulk-latest${q ? `?${q}` : ''}`);
  },
  getBulkBatchStatus: (batchId: string) =>
    fetchJson<{
      batch_id: string;
      jobs: Array<{
        job_id: string;
        name: string;
        phone: string;
        job_status: string;
        call_session_id?: string | null;
        call_status?: string | null;
        outcome?: string | null;
        last_error?: string | null;
      }>;
    }>(`${API_BASE}/leads/bulk-batches/${encodeURIComponent(batchId)}`),

  // Knowledge Base (per-project when a project workspace is selected)
  getKnowledgeDocs: (projectId?: string) =>
    fetchJson<KnowledgeDocument[]>(
      projectId ? `${API_BASE}/agent/knowledge?project_id=${encodeURIComponent(projectId)}` : withProject(`${API_BASE}/agent/knowledge`)
    ),
  addKnowledgeDoc: (doc: { title: string; doc_type: string; content: string; source_url?: string; project_id?: string }) =>
    fetchJson<KnowledgeDocument>(`${API_BASE}/agent/knowledge`, {
      method: 'POST',
      body: JSON.stringify({ project_id: getApiProjectId(), ...doc }),
    }),

  // Instant AI Calling
  triggerInstantCall: (payload: {
    name: string;
    phone: string;
    project_id?: string;
    email?: string;
    city?: string;
    lead_context?: string;
    target_goal?: string;
    voice_speaker?: string;
    dialect?: string;
    preferred_language?: string;
    language_mode?: string;
    organization_id?: string;
    call_source?: 'INSTANT_MANUAL' | 'INSTANT_AUTO';
    call_type?: 'form_submission' | 'manual_entry' | 'bulk_call';
    platform_source?: string;
    event_id?: string;
    consent_given?: boolean;
    consent_text?: string;
    consent_captured_by?: string;
    previous_call_id?: string;
    lead_id?: string;
    form_submission_id?: string;
  }) =>
    fetchJson<any>(`${API_BASE}/leads/instant-call`, {
      method: 'POST',
      body: JSON.stringify({ project_id: getApiProjectId(), ...payload }),
    }),

  // Company Admin Dashboard (Internal Platform Management)
  getCompanyOverview: async (dateRange = 'this_month') => {
    return fetchJson<import('../types').AdminDashboardOverviewData>(
      `${API_BASE}/company/overview?date_range=${dateRange}`
    );
  },

  getAdminOverallDashboard: async (companyId = 'ALL', status = 'ALL', viewMode = 'monthly') => {
    const params = new URLSearchParams();
    if (companyId) params.set('company_id', companyId);
    params.set('project_id', 'ALL');
    if (status) params.set('status', status);
    if (viewMode) params.set('view_mode', viewMode);
    return fetchJson<import('../types').AdminOverallDashboardResponse>(
      `${API_BASE}/company/overall-dashboard?${params.toString()}`
    );
  },

  getMasterClients: async (params?: { status?: string; search?: string }) => {
    const searchParams = new URLSearchParams();
    if (params?.status && params.status !== 'ALL') searchParams.append('status', params.status);
    if (params?.search) searchParams.append('search', params.search);
    return fetchJson<import('../types').MasterClientItem[]>(`${API_BASE}/company/clients?${searchParams.toString()}`);
  },

  getOnboardingEmailStatus: () =>
    fetchJson<{
      configured: boolean;
      mode: string;
      smtp_host?: string | null;
      smtp_from?: string | null;
      resend_enabled?: boolean;
      hint: string;
      frontend_client_url?: string;
    }>(`${API_BASE}/company/email-status`),

  sendOnboardingTestEmail: (to_email: string) =>
    fetchJson<{ success: boolean; email_sent: boolean; detail: string; to_email: string }>(
      `${API_BASE}/company/email-test`,
      {
        method: 'POST',
        body: JSON.stringify({ to_email }),
      }
    ),

  createMasterClient: async (payload: import('../types').MasterClientCreatePayload) => {
    // Real auth provisioning only — never fall back to mock (mock clients cannot log in)
    return await fetchJson<{
      success: boolean;
      client_id: string;
      client_name: string;
      business_name?: string;
      message: string;
      login_email?: string;
      email_sent?: boolean;
      email_detail?: string;
      one_time_password?: string;
      must_change_password?: boolean;
    }>(`${API_BASE}/company/clients`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  updateClientStatus: async (orgId: string, status: 'ACTIVE' | 'DEACTIVATED') => {
    return fetchJson<{ success: boolean; client_id: string; status: string; message: string }>(
      `${API_BASE}/company/clients/${orgId}/status?status=${status}`,
      { method: 'PATCH' }
    );
  },

  updateClientDetails: async (orgId: string, payload: any) => {
    return fetchJson<{ success: boolean; client_id: string; message: string }>(`${API_BASE}/company/clients/${orgId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  /** Admin: rotate organizations.api_key in PostgreSQL */
  regenerateClientApiKey: async (orgId: string) => {
    return fetchJson<{ success: boolean; client_id: string; api_key: string; message: string }>(
      `${API_BASE}/company/clients/${orgId}/regenerate-api-key`,
      { method: 'POST', body: JSON.stringify({}) }
    );
  },

  getClientFullDetails: async (orgId: string) => {
    return fetchJson<import('../types').ClientFullDetailsData>(`${API_BASE}/company/clients/${orgId}/details`);
  },

  // Training Room — client-owned AI speaking concept (scoped to own org + selected project)
  getMyTrainingConcept: async (projectId?: string) => {
    const url = projectId
      ? `${API_BASE}/agent/training?project_id=${encodeURIComponent(projectId)}`
      : withProject(`${API_BASE}/agent/training`);
    return await fetchJson<import('../types').TrainingRoomCompany>(url);
  },

  saveMyTrainingConcept: async (
    concept: string | undefined,
    profile?: {
      agent_name?: string;
      language?: string;
      voice_id?: string;
      project_name?: string;
      project_description?: string;
      project_location?: string;
      project_website_url?: string;
      project_receiving_phone_number?: string;
      details?: import('../types').ProjectTrainingDetails;
      collect_fields?: import('../types').LeadCollectField[];
      training_data?: Record<string, any>;
    },
    projectId?: string
  ) => {
    const body: Record<string, unknown> = { ...(profile || {}) };
    // Omit concept entirely when step3 is not granted (undefined).
    if (typeof concept === 'string') {
      body.concept = concept;
    }
    const url = projectId
      ? `${API_BASE}/agent/training?project_id=${encodeURIComponent(projectId)}`
      : withProject(`${API_BASE}/agent/training`);
    return await fetchJson<
      import('../types').TrainingRoomCompany & { success: boolean; message: string }
    >(url, {
      method: 'PUT',
      body: JSON.stringify(body),
    });
  },

  deleteKnowledgeDoc: (docId: string) =>
    fetchJson<{ success: boolean; deleted_id: string }>(`${API_BASE}/agent/knowledge/${docId}`, {
      method: 'DELETE',
    }),

  getBillingClients: async () => {
    return fetchJson<Array<{
      id: string;
      business_name: string;
      client_name: string;
      email: string;
      status: string;
      project_count: number;
    }>>(`${API_BASE}/company/billing-clients`);
  },

  getClientBillingProjects: async (orgId: string) => {
    return fetchJson<{
      organization_id: string;
      business_name: string;
      client_name: string;
      records_from_period: string;
      projects: Array<{
        id: string;
        name: string;
        color: string;
        status: string;
        monthly_records: Array<{
          period: string;
          period_key: string;
          all_calls: number;
          duration_seconds: number;
          duration: string;
          bill: number;
          status: string;
        }>;
      }>;
    }>(`${API_BASE}/company/clients/${orgId}/billing`);
  },

  getClientPaymentPeriods: async () => {
    return fetchJson<Array<{
      id: string;
      organization_id: string;
      period_mode: string;
      period_key: string;
      status: string;
      updated_at?: string;
    }>>(`${API_BASE}/settings/payment-periods`);
  },

  upsertPaymentPeriod: async (payload: {
    organization_id: string;
    period_mode: string;
    period_key: string;
    status: 'ONGOING' | 'PAID' | 'PENDING' | 'OVERDUE';
  }) => {
    return fetchJson<{ success: boolean; organization_id: string; period_mode: string; period_key: string; status: string }>(
      `${API_BASE}/company/payment-periods`,
      { method: 'PUT', body: JSON.stringify(payload) }
    );
  },

  // API Keys & Website Intake (Prompt 28)
  getApiKeys: async (projectId?: string) => {
    const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
    return fetchJson<ApiKeyItem[]>(`${API_BASE}/api-keys${qs}`);
  },

  createApiKey: async (payload: {
    project_id: string;
    name?: string;
    key_type: 'secret' | 'publishable';
    allowed_origins: string[];
    scopes?: string[];
  }) => {
    return fetchJson<ApiKeyItem & { raw_key: string }>(`${API_BASE}/api-keys`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  updateApiKey: async (id: string, payload: { name?: string; allowed_origins?: string[] }) => {
    return fetchJson<ApiKeyItem>(`${API_BASE}/api-keys/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  revokeApiKey: async (id: string) => {
    return fetchJson<ApiKeyItem>(`${API_BASE}/api-keys/${id}/revoke`, {
      method: 'POST',
    });
  },

  rotateApiKey: async (id: string) => {
    return fetchJson<ApiKeyItem & { raw_key: string }>(`${API_BASE}/api-keys/${id}/rotate`, {
      method: 'POST',
    });
  },

  getAutoCallSettings: async () => {
    return fetchJson<AutoCallSettings>(`${API_BASE}/api-keys/settings/auto-call`);
  },

  updateAutoCallSettings: async (payload: Partial<AutoCallSettings>) => {
    return fetchJson<AutoCallSettings>(`${API_BASE}/api-keys/settings/auto-call`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },

  getRecentApiSubmissions: async (limit = 20, projectId?: string) => {
    const base = `${API_BASE}/api-keys/recent-submissions?limit=${limit}`;
    return fetchJson<RecentApiSubmissionItem[]>(
      projectId ? `${base}&project_id=${encodeURIComponent(projectId)}` : withProject(base)
    );
  },
};

