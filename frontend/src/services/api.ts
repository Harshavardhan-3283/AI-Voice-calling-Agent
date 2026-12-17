import {
  DashboardMetrics,
  AIPerformanceData,
  CallSession,
  Lead,
  LeadTimelineData,
  Appointment,
  AgentConfig,
  KnowledgeDocument,
  Organization,
  User,
  FirebaseStatus,
  FirestoreSyncResult,
  Application,
  ApplicationDetail,
  ApiKeyItem,
  AutoCallSettings,
  RecentApiSubmissionItem
} from '../types';
import { getClientOrganizationId } from './clientContext';

import { getApiProjectId } from './clientContext';
import { authGet, authRemove } from './sessionVault';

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

async function fetchJson<T>(url: string, options?: RequestInit): Promise<T> {
  const { headers: optionHeaders, ...rest } = options || {};
  let response: Response;
  try {
    response = await fetch(url, {
      ...rest,
      headers: {
        'Content-Type': 'application/json',
        ...authHeaders(url),
        ...(optionHeaders as Record<string, string> | undefined),
      },
    });
  } catch {
    throw new Error(
      'Cannot reach API. Start the backend (port 8000) and open Admin on http://localhost:3001 (npm run dev:admin).'
    );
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
      access_token: string;
      token_type: string;
      admin: { id: string; name: string; email: string; role: string; status?: string };
    }>(`${API_BASE}/auth/admin/login`, {
      method: 'POST',
      body: JSON.stringify({ email, password }),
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
    fetchJson<import('./authContext').LoginResponse & { success: boolean; message: string }>(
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

  // Post-Call Follow-up (client portal)
  getFollowUpSettings: () =>
    fetchJson<import('../types').FollowUpSettings>(`${API_BASE}/follow-up/settings`),
  updateFollowUpSettings: (payload: Partial<import('../types').FollowUpSettingsUpdate>) =>
    fetchJson<{ success: boolean; message: string; settings: import('../types').FollowUpSettings }>(
      `${API_BASE}/follow-up/settings`,
      { method: 'PUT', body: JSON.stringify(payload) }
    ),
  sendFollowUpTest: (payload: { channel: string; to_phone?: string; include_pdf?: boolean }) =>
    fetchJson<{ success: boolean; results: any[]; error?: string }>(`${API_BASE}/follow-up/test`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getFollowUpMessages: (limit = 50, callSessionId?: string) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (callSessionId) params.append('call_session_id', callSessionId);
    return fetchJson<import('../types').FollowUpMessageItem[]>(
      `${API_BASE}/follow-up/messages?${params.toString()}`
    );
  },

  // Calling Settings (Auto-Call Failed Attempts & Retries)
  getCallingSettings: () =>
    fetchJson<import('../types').CallingSettings>(`${API_BASE}/settings/calling`),
  updateCallingSettings: (payload: Partial<import('../types').CallingSettings>) =>
    fetchJson<import('../types').CallingSettings>(`${API_BASE}/settings/calling`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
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
  getOverview: (dateRange = 'last_30_days', agentId = 'all') =>
    fetchJson<DashboardMetrics>(withProject(`${API_BASE}/analytics/overview?date_range=${dateRange}&agent_id=${agentId}`)),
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
  getRecordingUrl: (callId: string) =>
    fetchJson<{
      recording_id: string;
      call_session_id: string;
      download_url: string;
      playback_url: string;
      expires_at: string;
      format: string;
      duration_seconds: number;
    }>(`${API_BASE}/calls/${callId}/recording`),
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
  getLeads: (params?: { status?: string; search?: string; project_id?: string }) => {
    const searchParams = new URLSearchParams();
    if (params?.status) searchParams.append('status', params.status);
    const pid = projParam(params);
    if (pid) searchParams.append('project_id', pid);
    if (params?.search) searchParams.append('search', params.search);
    return fetchJson<Lead[]>(`${API_BASE}/leads?${searchParams.toString()}`);
  },
  getLead: (leadId: string) =>
    fetchJson<Lead>(`${API_BASE}/leads/${leadId}`),
  getLeadTimeline: (leadId: string) =>
    fetchJson<LeadTimelineData>(`${API_BASE}/leads/${leadId}/timeline`),
  createLead: (lead: Partial<Lead>) =>
    fetchJson<Lead>(`${API_BASE}/leads`, {
      method: 'POST',
      body: JSON.stringify({ project_id: getApiProjectId(), ...lead }),
    }),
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

  // Appointments
  getAppointments: (params?: {
    status?: string;
    source?: string;
    organization_id?: string;
    project_id?: string;
    call_flow?: string;
    instant_source?: string;
  }) => {
    const searchParams = new URLSearchParams();
    if (params?.status) searchParams.append('status', params.status);
    if (params?.source) searchParams.append('source', params.source);
    const pid = projParam(params);
    if (pid) searchParams.append('project_id', pid);
    if (params?.organization_id) searchParams.append('organization_id', params.organization_id);
    if (params?.call_flow) searchParams.append('call_flow', params.call_flow);
    if (params?.instant_source) searchParams.append('instant_source', params.instant_source);
    return fetchJson<Appointment[]>(`${API_BASE}/appointments?${searchParams.toString()}`);
  },
  createAppointment: (apt: Partial<Appointment>) =>
    fetchJson<Appointment>(`${API_BASE}/appointments`, {
      method: 'POST',
      body: JSON.stringify({ project_id: getApiProjectId(), ...apt }),
    }),
  updateAppointment: (id: string, apt: Partial<Appointment>) =>
    fetchJson<Appointment>(`${API_BASE}/appointments/${id}`, {
      method: 'PUT',
      body: JSON.stringify(apt),
    }),

  // Agent & Knowledge Base (per-project when a project workspace is selected)
  getAgentConfig: () =>
    fetchJson<AgentConfig>(withProject(`${API_BASE}/agent/config`)),
  updateAgentConfig: (config: Partial<AgentConfig>) =>
    fetchJson<AgentConfig>(withProject(`${API_BASE}/agent/config`), {
      method: 'PUT',
      body: JSON.stringify(config),
    }),
  getKnowledgeDocs: (projectId?: string) =>
    fetchJson<KnowledgeDocument[]>(
      projectId ? `${API_BASE}/agent/knowledge?project_id=${encodeURIComponent(projectId)}` : withProject(`${API_BASE}/agent/knowledge`)
    ),
  addKnowledgeDoc: (doc: { title: string; doc_type: string; content: string; source_url?: string; project_id?: string }) =>
    fetchJson<KnowledgeDocument>(`${API_BASE}/agent/knowledge`, {
      method: 'POST',
      body: JSON.stringify({ project_id: getApiProjectId(), ...doc }),
    }),

  // Settings & Users
  getOrganization: () =>
    fetchJson<Organization>(`${API_BASE}/settings/organization`),
  getUsers: () =>
    fetchJson<User[]>(`${API_BASE}/settings/users`),
  getAuditLogs: () =>
    fetchJson<any[]>(`${API_BASE}/settings/audit-logs`),

  // Firebase / Firestore Database
  getFirebaseStatus: () =>
    fetchJson<FirebaseStatus>(`${API_BASE}/firebase/status`),
  testFirebaseConnection: (payload?: { project_id?: string }) =>
    fetchJson<{ success: boolean; message: string; status: FirebaseStatus }>(`${API_BASE}/firebase/test-connection`, {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    }),
  syncToFirestore: () =>
    fetchJson<FirestoreSyncResult>(`${API_BASE}/firebase/sync`, {
      method: 'POST',
      body: JSON.stringify({}),
    }),

  // Instant AI Calling & Integrations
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
  getIntegrationsStatus: () =>
    fetchJson<any>(`${API_BASE}/integrations/status`),

  // Number Calls — receiving DID + inbound simulate
  getReceivingNumber: (organizationId?: string) => {
    const searchParams = new URLSearchParams();
    if (organizationId) searchParams.append('organization_id', organizationId);
    return fetchJson<{
      organization_id: string;
      organization_name: string;
      receiving_phone_number?: string;
      contact_phone?: string;
    }>(`${API_BASE}/webhooks/telephony/receiving-number?${searchParams.toString()}`);
  },
  updateReceivingNumber: (payload: { organization_id?: string; receiving_phone_number: string }) =>
    fetchJson<{ success: boolean; receiving_phone_number: string }>(
      `${API_BASE}/webhooks/telephony/receiving-number`,
      { method: 'PUT', body: JSON.stringify(payload) }
    ),
  simulateInboundCall: (payload: {
    caller_number: string;
    called_number?: string;
    organization_id?: string;
    caller_name?: string;
    book_appointment?: boolean;
  }) =>
    fetchJson<any>(`${API_BASE}/webhooks/telephony/inbound-simulate`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Website Form Applications
  getApplications: (status?: string, organizationId?: string, projectId?: string) => {
    const searchParams = new URLSearchParams();
    if (status && status !== 'ALL') searchParams.append('status', status);
    const pid = projectId !== undefined ? projectId : getApiProjectId();
    if (pid) searchParams.append('project_id', pid);
    if (organizationId && organizationId !== 'ALL') searchParams.append('organization_id', organizationId);
    return fetchJson<Application[]>(`${API_BASE}/applications?${searchParams.toString()}`);
  },
  getApplicationDetails: (id: string) =>
    fetchJson<ApplicationDetail>(`${API_BASE}/applications/${id}`),
  submitWebsiteForm: (payload: any) =>
    fetchJson<any>(`${API_BASE}/applications/submit`, {
      method: 'POST',
      body: JSON.stringify({ project_id: getApiProjectId(), ...payload }),
    }),
  simulateWebsiteFormSubmission: (organizationId?: string) => {
    const searchParams = new URLSearchParams();
    if (organizationId) searchParams.append('organization_id', organizationId);
    return fetchJson<any>(`${API_BASE}/applications/simulate?${searchParams.toString()}`, {
      method: 'POST',
      body: JSON.stringify({}),
    });
  },
  getApiKeyInfo: (organizationId?: string) => {
    const searchParams = new URLSearchParams();
    if (organizationId) searchParams.append('organization_id', organizationId);
    return fetchJson<{
      organization_id: string;
      organization_name: string;
      api_key: string;
      endpoint_url: string;
      integration_guides: {
        html_form: string;
        javascript_fetch: string;
        curl: string;
      };
    }>(`${API_BASE}/applications/api-key/info?${searchParams.toString()}`);
  },
  regenerateApiKey: (organizationId?: string) => {
    const searchParams = new URLSearchParams();
    if (organizationId) searchParams.append('organization_id', organizationId);
    return fetchJson<{
      success: boolean;
      api_key: string;
      message: string;
    }>(`${API_BASE}/applications/api-key/regenerate?${searchParams.toString()}`, {
      method: 'POST',
      body: JSON.stringify({}),
    });
  },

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

  getRevisionBilling: async (clientId = 'ALL', viewMode = 'monthly') => {
    return fetchJson<import('../types').RevisionBillingResponse>(
      `${API_BASE}/company/revision-billing?client_id=${clientId}&view_mode=${viewMode}`
    );
  },

  getRevisionData: async (clientId = 'ALL', dateRange = 'this_month') => {
    return fetchJson<import('../types').RevisionDataResponse>(
      `${API_BASE}/company/revision?client_id=${clientId}&date_range=${dateRange}`
    );
  },

  getBillingOverview: async (period = 'current_month') => {
    return fetchJson<import('../types').BillingOverviewResponse>(`${API_BASE}/company/billing?period=${period}`);
  },

  generateInvoice: async (payload: {
    organization_id: string;
    period_start: string;
    period_end: string;
    discount?: number;
    additional_charges?: number;
    notes?: string;
  }) => {
    return fetchJson<{ success: boolean; invoice_id: string; invoice_number: string; final_amount: number; message: string }>(
      `${API_BASE}/company/invoices/generate`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  getInvoices: async (orgId?: string) => {
    const searchParams = new URLSearchParams();
    if (orgId && orgId !== 'ALL') searchParams.append('organization_id', orgId);
    return fetchJson<import('../types').InvoiceItem[]>(`${API_BASE}/company/invoices?${searchParams.toString()}`);
  },

  updateInvoiceStatus: async (invoiceId: string, status: 'PAID' | 'PENDING' | 'OVERDUE') => {
    return fetchJson<{ success: boolean; invoice_id: string; status: string; message: string }>(
      `${API_BASE}/company/invoices/${invoiceId}/status?status=${status}`,
      { method: 'PATCH' }
    );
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

  getFinanceRates: async () => {
    return fetchJson<import('../types').FinanceRatesResponse>(`${API_BASE}/company/finance/rates`);
  },

  createFinanceRate: async (payload: {
    service_name: string;
    billing_unit: string;
    client_rate: number;
    internal_cost: number;
    description?: string;
    effective_from?: string;
    created_by?: string;
  }) => {
    return fetchJson<{ success: boolean; rate_id: string; client_rate: number; internal_cost: number; message: string }>(
      `${API_BASE}/company/finance/rates`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  updateFinanceRate: async (rateId: string, payload: {
    service_name?: string;
    billing_unit?: string;
    client_rate?: number;
    internal_cost?: number;
    description?: string;
  }) => {
    return fetchJson<{ success: boolean; rate_id: string; message: string }>(
      `${API_BASE}/company/finance/rates/${rateId}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }
    );
  },

  updateFinanceRateStatus: async (rateId: string, status: 'ACTIVE' | 'DEACTIVATED') => {
    return fetchJson<{ success: boolean; rate_id: string; status: string; message: string }>(
      `${API_BASE}/company/finance/rates/${rateId}/status?status=${status}`,
      { method: 'PATCH' }
    );
  },

  getFinanceMarginAnalysis: async () => {
    return fetchJson<import('../types').FinanceMarginAnalysis>(`${API_BASE}/company/finance/margin-analysis`);
  },

  getCompanyIntegrations: async () => {
    return fetchJson<import('../types').IntegrationCardItem[]>(`${API_BASE}/company/integrations`);
  },

  testCompanyIntegration: async (integrationId: string) => {
    return fetchJson<{ success: boolean; provider: string; status: string; latency_ms: number; message: string }>(
      `${API_BASE}/company/integrations/${integrationId}/test`,
      { method: 'POST', body: JSON.stringify({}) }
    );
  },

  updateCompanyIntegration: async (integrationId: string, payload: { is_enabled?: boolean; config?: any }) => {
    return fetchJson<{
      success: boolean;
      provider: string;
      is_enabled: boolean;
      status?: string;
      config_masked?: Record<string, any>;
      message: string;
    }>(`${API_BASE}/company/integrations/${integrationId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  getCompanyAuditLogs: async (module?: string) => {
    const searchParams = new URLSearchParams();
    if (module && module !== 'ALL') searchParams.append('module', module);
    return fetchJson<import('../types').AuditLogItem[]>(`${API_BASE}/company/audit-logs?${searchParams.toString()}`);
  },

  getCompanyAdminSettings: async () => {
    return fetchJson<import('../types').AdminSettingsData>(`${API_BASE}/company/settings`);
  },

  createAdminUser: async (payload: { name: string; email: string; role: string }) => {
    return fetchJson<{ success: boolean; admin_id: string; message: string }>(`${API_BASE}/company/settings/admin-users`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  updateAdminUserStatus: async (adminId: string, status: 'ACTIVE' | 'DEACTIVATED') => {
    return fetchJson<{ success: boolean; admin_id: string; status: string; message: string }>(
      `${API_BASE}/company/settings/admin-users/${adminId}/status?status=${status}`,
      { method: 'PATCH' }
    );
  },

  updateCompanyProfile: async (payload: any) => {
    return fetchJson<{ success: boolean; message: string }>(`${API_BASE}/company/settings/company`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },

  updateSecuritySettings: async (payload: any) => {
    return fetchJson<{ success: boolean; message: string }>(`${API_BASE}/company/settings/security`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },

  updateNotificationSettings: async (payload: any) => {
    return fetchJson<{ success: boolean; message: string }>(`${API_BASE}/company/settings/notifications`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },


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

  getAdminClientCalls: async (orgId: string, params?: {
    search?: string;
    call_source?: string;
    date_from?: string;
    date_to?: string;
    limit?: number;
  }) => {
    const searchParams = new URLSearchParams();
    if (params?.search) searchParams.append('search', params.search);
    if (params?.call_source) searchParams.append('call_source', params.call_source);
    if (params?.date_from) searchParams.append('date_from', params.date_from);
    if (params?.date_to) searchParams.append('date_to', params.date_to);
    if (params?.limit) searchParams.append('limit', String(params.limit));
    return fetchJson<CallSession[]>(`${API_BASE}/company/clients/${orgId}/calls?${searchParams.toString()}`);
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

  getPaymentPeriods: async (organizationId?: string) => {
    const searchParams = new URLSearchParams();
    if (organizationId && organizationId !== 'ALL') searchParams.append('organization_id', organizationId);
    return fetchJson<Array<{
      id: string;
      organization_id: string;
      period_mode: string;
      period_key: string;
      status: string;
      updated_at?: string;
    }>>(`${API_BASE}/company/payment-periods?${searchParams.toString()}`);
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

  submitEnquiry: async (payload: {
    account_type?: 'COMPANY' | 'INDIVIDUAL';
    entity_type?: 'COMPANY' | 'INDIVIDUAL';
    company_name?: string;
    contact_name?: string;
    mobile_number?: string;
    mobile?: string;
    email_address?: string;
    email?: string;
    company_address?: string;
    address?: string;
    selected_plan?: string;
    plan_name?: string;
    plan_tier?: string;
    subscription_amount?: string;
    plan_amount?: string;
    billing_period?: string;
  }) => {
    return fetchJson<{ success: boolean; message: string; enquiry_id: string; status: string }>(
      `${API_BASE}/enquiries`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  getMyEnquiryStatus: async () => {
    return fetchJson<{
      is_access_approved: boolean;
      subscription_status: string;
      subscription_expired?: boolean;
      plan_tier: string;
      enquiry?: {
        id: string;
        account_type: string;
        company_name?: string;
        contact_name?: string;
        mobile_number?: string;
        email_address?: string;
        company_address?: string;
        selected_plan: string;
        subscription_amount: string;
        billing_period: string;
        status: string;
        admin_notes?: string;
        created_at?: string;
      };
    }>(`${API_BASE}/enquiries/my-status`);
  },

  changeMySubscriptionPlan: async (payload: {
    plan_tier?: string;
    selected_plan?: string;
    plan_name?: string;
  }) => {
    return fetchJson<{
      success: boolean;
      message: string;
      plan_tier: string;
      selected_plan: string;
      subscription_amount: string;
      is_access_approved: boolean;
      enquiry_id?: string | null;
      enquiry_status?: string | null;
    }>(`${API_BASE}/enquiries/my-plan`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  getAdminEnquiries: async (params?: {
    status?: string;
    account_type?: string;
    plan?: string;
    search?: string;
    page?: number;
    page_size?: number;
  }) => {
    const sp = new URLSearchParams();
    if (params?.status && params.status !== 'ALL') sp.append('status', params.status);
    if (params?.account_type && params.account_type !== 'ALL') sp.append('account_type', params.account_type);
    if (params?.plan && params.plan !== 'ALL') sp.append('plan', params.plan);
    if (params?.search) sp.append('search', params.search);
    if (params?.page) sp.append('page', String(params.page));
    if (params?.page_size) sp.append('page_size', String(params.page_size));

    return fetchJson<{
      success: boolean;
      statistics: {
        total: number;
        pending: number;
        activate: number;
        rejected: number;
        plan_expired: number;
        under_review?: number;
        approved?: number;
      };
      enquiries: Array<{
        id: string;
        account_type: string;
        company_name: string;
        contact_name: string;
        display_name: string;
        mobile_number: string;
        email_address: string;
        company_address: string;
        selected_plan: string;
        subscription_amount: string;
        billing_period: string;
        status: 'PENDING' | 'ACTIVATE' | 'REJECTED' | 'PLAN_EXPIRED';
        organization_id?: string;
        user_id?: string;
        admin_notes?: string;
        reviewed_by?: string;
        reviewed_at?: string;
        created_at?: string;
      }>;
      pagination: {
        total: number;
        page: number;
        page_size: number;
        total_pages: number;
      };
    }>(`${API_BASE}/company/enquiries?${sp.toString()}`);
  },

  updateAdminEnquiryStatus: async (enquiryId: string, status: string, adminNotes?: string) => {
    return fetchJson<{ success: boolean; message: string; enquiry_id: string; status: string }>(
      `${API_BASE}/company/enquiries/${enquiryId}/status`,
      {
        method: 'PATCH',
        body: JSON.stringify({ status, admin_notes: adminNotes }),
      }
    );
  },

  approveAdminEnquiry: async (enquiryId: string) => {
    return fetchJson<{ success: boolean; message: string; enquiry_id: string; status: string; organization_unlocked: boolean }>(
      `${API_BASE}/company/enquiries/${enquiryId}/approve`,
      { method: 'POST' }
    );
  },

  getAdminBusinessEnquiries: async (params?: {
    status?: string;
    search?: string;
    page?: number;
    page_size?: number;
  }) => {
    const sp = new URLSearchParams();
    if (params?.status && params.status !== 'ALL') sp.append('status', params.status);
    if (params?.search) sp.append('search', params.search);
    if (params?.page) sp.append('page', String(params.page));
    if (params?.page_size) sp.append('page_size', String(params.page_size));
    return fetchJson<{
      success: boolean;
      statistics: {
        total: number;
        pending: number;
        active: number;
        rejected: number;
        expired: number;
        reviewed?: number;
        converted?: number;
      };
      enquiries: Array<{
        id: string;
        company_name: string;
        business_address: string;
        contact_name: string;
        mobile_number: string;
        email_address: string;
        monthly_lead_volume: number;
        status: string;
        admin_notes?: string;
        reviewed_by?: string;
        reviewed_at?: string;
        converted_organization_id?: string;
        created_at?: string;
        updated_at?: string;
      }>;
      pagination: {
        total: number;
        page: number;
        page_size: number;
        total_pages: number;
      };
    }>(`${API_BASE}/company/business-enquiries?${sp.toString()}`);
  },

  getAdminBusinessEnquiry: async (enquiryId: string) => {
    return fetchJson<{ success: boolean; enquiry: any }>(
      `${API_BASE}/company/business-enquiries/${enquiryId}`
    );
  },

  updateAdminBusinessEnquiryStatus: async (
    enquiryId: string,
    status?: string,
    adminNotes?: string
  ) => {
    return fetchJson<{ success: boolean; message: string; enquiry: any }>(
      `${API_BASE}/company/business-enquiries/${enquiryId}/status`,
      {
        method: 'PATCH',
        body: JSON.stringify({ status, admin_notes: adminNotes }),
      }
    );
  },

  // Voice Agent Business Profile & Knowledge Pack (Prompt 27)
  getBusinessProfile: async () => {
    return fetchJson<any>(`${API_BASE}/business-profile`);
  },

  saveBusinessProfile: async (data: any) => {
    return fetchJson<any>(`${API_BASE}/business-profile`, {
      method: 'PUT',
      body: JSON.stringify(data),
    });
  },

  generateProfileDraft: async (data?: any) => {
    return fetchJson<any>(`${API_BASE}/business-profile/draft`, {
      method: 'POST',
      body: data ? JSON.stringify(data) : undefined,
    });
  },

  publishBusinessProfile: async (approvalConfirmed: boolean) => {
    return fetchJson<any>(`${API_BASE}/business-profile/publish`, {
      method: 'POST',
      body: JSON.stringify({ approval_confirmed: approvalConfirmed }),
    });
  },

  getProfileVersionHistory: async () => {
    return fetchJson<any[]>(`${API_BASE}/business-profile/history`);
  },

  rollbackProfileVersion: async (version: number) => {
    return fetchJson<any>(`${API_BASE}/business-profile/rollback`, {
      method: 'POST',
      body: JSON.stringify({ version }),
    });
  },

  previewProfileKnowledge: async () => {
    return fetchJson<any>(`${API_BASE}/business-profile/preview`);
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

  submitPublicLead: async (
    payload: {
      name: string;
      phone: string;
      email?: string;
      requirement?: string;
      notes?: string;
      project_id?: string;
      preferred_language?: string;
      platform_source?: string;
      consent_given: boolean;
      consent_text: string;
      source_url?: string;
      hp?: string;
    },
    apiKey: string
  ) => {
    return fetchJson<any>(`${API_BASE}/public/leads`, {
      method: 'POST',
      headers: {
        'X-Api-Key': apiKey,
      },
      body: JSON.stringify(payload),
    });
  },
};

