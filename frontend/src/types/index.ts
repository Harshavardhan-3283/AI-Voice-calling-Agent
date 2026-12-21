export interface Organization {
  id: string;
  name: string;
  slug: string;
  logo_url?: string;
  timezone: string;
  business_hours_start: string;
  business_hours_end: string;
}

export interface TeamPermissions {
  pages: Record<string, boolean>;
  projects: 'ALL' | string[];
  project_permissions?: Record<string, Record<string, boolean>>;
}

export interface PermissionCatalogItem {
  id: string;
  label: string;
  group: string;
}

export interface TeamRole {
  id: string;
  name: string;
  description?: string;
  permissions: TeamPermissions;
  permission_count: number;
  is_system: boolean;
  user_count: number;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface TeamUser {
  id: string;
  name: string;
  email: string;
  phone?: string;
  role: string;
  status: string;
  is_super_admin: boolean;
  client_role_id?: string | null;
  client_role_name?: string | null;
  permission_overrides?: TeamPermissions | null;
  effective_permissions: TeamPermissions;
  must_change_password?: boolean;
  last_login?: string | null;
  created_at?: string | null;
}

export interface TeamOverview {
  organization_id: string;
  me: TeamUser;
  permission_catalog: PermissionCatalogItem[];
  projects: { id: string; name: string; code?: string; status?: string; color?: string; avatar?: string }[];
  roles: TeamRole[];
  users: TeamUser[];
}

/** A workspace inside one client Organization (multi-project architecture). */
export interface ProjectItem {
  id: string;
  organization_id: string;
  name: string;
  code?: string;
  description?: string;
  location?: string;
  status: 'ACTIVE' | 'PAUSED' | 'ARCHIVED' | string;
  is_default: boolean;
  receiving_phone_number?: string;
  website_url?: string;
  color?: string;
  avatar?: string;
  stats?: {
    leads: number;
    calls: number;
    appointments: number;
    applications: number;
    minutes: number;
    duration_seconds?: number;
    duration_label?: string;
  };
  created_at?: string;
  updated_at?: string;
}

export interface ProjectCreatePayload {
  name: string;
  description?: string;
  location?: string;
  receiving_phone_number?: string;
  website_url?: string;
  color?: string;
  avatar?: string;
}

export interface VobizInventoryNumber {
  id: string;
  e164: string;
  country: string;
  region: string;
  status: string;
  setup_fee: number | string | null;
  monthly_fee: number | string | null;
  currency: string;
  voice_enabled: boolean;
}

export interface VobizOwnedNumber {
  id: string;
  e164: string;
  country: string;
  region: string;
  status: string;
  voice_enabled: boolean;
  application_id: string | null;
  assigned_project_id?: string | null;
  assigned_project_name?: string | null;
  assigned_elsewhere?: boolean;
}

export interface VobizInventoryResponse {
  items: VobizInventoryNumber[];
  page: number;
  per_page: number;
  total: number;
  balance?: { balance: number | string | null; currency: string } | null;
}

export interface VobizOwnedResponse {
  items: VobizOwnedNumber[];
  page: number;
  per_page: number;
  total: number;
}

export interface User {
  id: string;
  name: string;
  email: string;
  role: 'ADMIN' | 'MANAGER' | 'OPERATOR' | 'VIEWER';
  avatar_url?: string;
  organization_id?: string;
  must_change_password?: boolean;
}

export interface ConversationMessage {
  id: string;
  call_session_id: string;
  speaker: 'AI' | 'LEAD' | 'CUSTOMER';
  text: string;
  translation_en?: string;
  start_time: number;
  end_time: number;
  confidence: number;
  language: string;
}

export interface CallRecording {
  id: string;
  call_session_id: string;
  storage_key: string;
  duration_seconds: number;
  format: string;
  size_bytes: number;
  waveform_peaks: number[];
  created_at: string;
}

export interface CallOutcomeIntelligence {
  id: string;
  call_session_id: string;
  summary: string;
  customer_intent: string;
  lead_quality: 'High' | 'Medium' | 'Low';
  requirement?: string;
  budget?: string;
  timeline?: string;
  next_action?: string;
  sentiment: 'Positive' | 'Neutral' | 'Negative';
  key_topics: string[];
  objections: string[];
  questions_asked: string[];
  appointment_date?: string;
  appointment_time?: string;
}

export type CallSource = 'NUMBER_CALL' | 'INSTANT_AUTO' | 'INSTANT_MANUAL';

export interface FormSubmissionDetails {
  application_id?: string;
  form_name?: string;
  platform_source?: string;
  source_url?: string;
  customer_name?: string;
  phone?: string;
  email?: string;
  city?: string;
  requirement?: string;
  target_goal?: string;
  form_data?: Record<string, unknown>;
  submitted_at?: string;
  call_source?: string;
}

export interface CallSession {
  id: string;
  call_code: string;
  organization_id: string;
  project_id?: string | null;
  project_name?: string | null;
  lead_id: string;
  lead_name?: string;
  lead_phone?: string;
  lead_company?: string;
  lead_requirement?: string;
  provider_call_id?: string;
  direction: 'OUTBOUND' | 'INBOUND';
  /** Original call-flow source retained across all views */
  call_source?: CallSource | string;
  called_number?: string;
  platform_source?: string;
  form_submission_id?: string;
  idempotency_key?: string;
  voice_call_id?: string;
  voice_snapshot?: {
    recording?: { available?: boolean } | null;
    [key: string]: unknown;
  };
  voice_snapshot_at?: string;
  started_at: string;
  answered_at?: string;
  ended_at?: string;
  duration_seconds: number;
  customer_speaking_seconds: number;
  ai_speaking_seconds: number;
  status: string;
  outcome: string;
  recording_id?: string;
  ai_participated: boolean;
  language?: string | null;
  created_at: string;
  lead?: Lead;
  messages?: ConversationMessage[];
  recording?: CallRecording;
  intelligence?: CallOutcomeIntelligence;
  /** Instant Auto / Manual submitted form payload */
  form_submission?: FormSubmissionDetails;
  /** WhatsApp automated follow-up dispatch details */
  whatsapp_dispatch?: WhatsAppDispatchInfo;
  /** Retry tracking (Busy, Not Answered, Call Failed, Connection Issue) */
  original_call_id?: string;
  retry_attempt?: number;
  retry_source?: 'AUTOMATIC' | 'MANUAL' | string;
  retry_status?: 'NONE' | 'ELIGIBLE' | 'SCHEDULED' | 'CALLING' | 'COMPLETED' | 'MAX_RETRIES_REACHED' | string;
  next_retry_at?: string;
  retry_count?: number;
  retry_history?: CallRetryHistoryItem[];
}

export interface CallRetryHistoryItem {
  id?: string;
  call_id?: string;
  call_code: string;
  started_at?: string;
  status: string;
  outcome?: string;
  duration_seconds: number;
  retry_attempt: number;
  retry_source?: string;
  retry_status?: string;
  next_retry_at?: string;
}

export interface CallingSettings {
  id?: string;
  organization_id: string;
  /** Always true — platform policy (1-hour auto-retry). */
  auto_call_failed_attempts: boolean;
  /** Always 60 — platform policy. */
  retry_delay_minutes: number;
  max_retry_attempts: number;
  calling_mode: 'AUTOMATIC' | 'MANUAL';
  created_at?: string;
  updated_at?: string;
}

export interface WhatsAppDispatchInfo {
  sent: boolean;
  status: 'DELIVERED' | 'SENT' | 'FAILED' | 'NOT_SENT' | string;
  to_phone?: string;
  recipient_name?: string;
  message_text?: string;
  sent_at?: string;
  delivered_at?: string;
  channel?: string;
  requirement?: string;
  appointment_time?: string;
  brochure_url?: string;
  error_detail?: string;
  fields?: Record<string, any>;
}

export interface Lead {
  id: string;
  organization_id: string;
  project_id?: string | null;
  name: string;
  phone: string;
  email?: string;
  company?: string;
  requirement?: string;
  preferred_language?: string;
  source: string;
  status: 'NEW' | 'CONTACTED' | 'INTERESTED' | 'QUALIFIED' | 'APPOINTMENT_BOOKED' | 'NOT_INTERESTED' | 'CONVERTED' | 'UNREACHABLE';
  custom_fields?: Record<string, any>;
  created_at: string;
  updated_at: string;
  total_calls_count?: number;
  last_call_status?: string;
  last_call_at?: string;
  has_appointment?: boolean;
  call_status?: 'QUEUED' | 'DISPATCHED' | 'COMPLETED' | 'FAILED' | 'SKIPPED' | 'IDLE' | string;
  call_skip_reason?: string | null;
  consent_given?: boolean;
  consent_text?: string | null;
  consent_timestamp?: string | null;
  consent_source?: string | null;
  consent_proof_hash?: string | null;
  dnc_flagged?: boolean;
}

export interface ApiKeyItem {
  id: string;
  organization_id: string;
  project_id?: string | null;
  project_name?: string | null;
  project_code?: string | null;
  name: string;
  key_type: 'secret' | 'publishable';
  key_prefix: string;
  scopes: string[];
  allowed_origins: string[];
  active: boolean;
  created_at: string;
  last_used_at?: string | null;
  revoked_at?: string | null;
  expires_at?: string | null;
  raw_key?: string;
}

export interface AutoCallSettings {
  auto_call_new_leads: boolean;
  auto_call_delay_seconds: number;
  auto_call_sources: string[];
}

export interface RecentApiSubmissionAttempt {
  id: string;
  status?: string | null;
  outcome?: string | null;
  duration_seconds?: number;
  started_at?: string | null;
  retry_attempt?: number;
}

export interface RecentApiSubmissionItem {
  id: string;
  record_type?: 'lead' | 'application';
  lead_id?: string | null;
  application_id?: string | null;
  project_id?: string | null;
  name: string;
  phone: string;
  email?: string | null;
  requirement?: string | null;
  source: string;
  preferred_language?: string | null;
  call_status: string;
  call_skip_reason?: string | null;
  consent_hash?: string | null;
  api_key_name?: string | null;
  created_at?: string | null;
  attempts?: RecentApiSubmissionAttempt[];
  job_status?: string | null;
  call_session_id?: string | null;
  submitted_count?: number;
}

export interface LeadTimelineEvent {
  id: string;
  event_type: 'LEAD_CREATED' | 'CALL_ATTEMPT' | 'QUALIFICATION' | 'APPOINTMENT';
  title: string;
  description: string;
  timestamp: string;
  actor: 'AI' | 'SYSTEM' | 'CUSTOMER';
  metadata?: Record<string, any>;
}

export interface LeadTimelineData {
  lead: Lead;
  timeline: LeadTimelineEvent[];
}

export interface Appointment {
  id: string;
  organization_id: string;
  project_id?: string | null;
  lead_id: string;
  lead_name?: string;
  lead_phone?: string;
  lead_company?: string;
  lead_requirement?: string;
  call_session_id?: string;
  call_code?: string;
  /** Mirrors linked call_session.call_source — same record across views */
  call_flow_source?: CallSource | string;
  call_direction?: 'OUTBOUND' | 'INBOUND' | string;
  call_duration_seconds?: number;
  called_number?: string;
  platform_source?: string;
  title: string;
  scheduled_at: string;
  status: 'UPCOMING' | 'COMPLETED' | 'CANCELLED' | 'RESCHEDULED';
  appointment_source: string; // 'AI_VOICE_AGENT'
  notes?: string;
  location_or_link: string;
  created_at: string;
}

export interface AgentConfig {
  id: string;
  organization_id: string;
  project_id?: string | null;
  name: string;
  language: string;
  voice_id: string;
  greeting_text: string;
  greeting_text_en?: string;
  system_instructions: string;
  max_call_duration_seconds: number;
  max_retries: number;
  retry_interval_minutes: number;
  business_hours_only: boolean;
  allowed_start_time: string;
  allowed_end_time: string;
  recording_enabled: boolean;
  retention_days: number;
  consent_announcement_enabled: boolean;
  updated_at: string;
}

export interface KnowledgeDocument {
  id: string;
  organization_id: string;
  project_id?: string | null;
  title: string;
  doc_type: 'TEXT' | 'FAQ' | 'PDF' | 'URL';
  content: string;
  source_url?: string;
  status: 'INDEXED' | 'PROCESSING' | 'FAILED';
  created_at: string;
}

export interface DashboardMetrics {
  total_calls: number;
  answered_calls: number;
  no_answer_calls: number;
  failed_calls: number;
  busy_calls: number;
  ai_handled_calls: number;
  ai_resolution_rate: number;
  average_call_duration_seconds: number;
  total_conversation_minutes: number;
  ai_speaking_minutes: number;
  customer_speaking_minutes: number;
  qualified_leads: number;
  appointments_booked: number;
  callbacks_scheduled: number;
  not_interested: number;
  appointment_booking_rate: number;
}

export interface TimeSeriesPoint {
  date: string;
  total_calls: number;
  ai_handled: number;
  failed_unanswered: number;
  appointments: number;
  conversation_minutes: number;
  average_duration_seconds: number;
}

export interface AIPerformanceData {
  overview: DashboardMetrics;
  status_distribution: {
    ai_handled: number;
    no_answer: number;
    busy: number;
    failed: number;
    appointments?: number;
  };
  time_series: TimeSeriesPoint[];
  funnel_metrics: Array<{
    stage: string;
    count: number;
    rate: string;
  }>;
}

export interface LiveCallState {
  is_active: boolean;
  call_code: string | null;
  lead_name: string | null;
  phone: string | null;
  stage: 'IDLE' | 'RINGING' | 'AI_SPEAKING' | 'CUSTOMER_SPEAKING' | 'COMPLETED';
  duration: number;
  ai_time: number;
  customer_time: number;
  messages: Array<{
    speaker: 'AI' | 'CUSTOMER';
    text: string;
    translation_en?: string;
    timestamp: number;
  }>;
  outcome?: string | null;
}

export interface FirebaseConfig {
  apiKey?: string;
  authDomain?: string;
  projectId: string;
  storageBucket?: string;
  messagingSenderId?: string;
  appId?: string;
}

export interface FirebaseStatus {
  is_connected: boolean;
  project_id: string;
  auth_method: string;
  error?: string | null;
  collections: {
    organizations: number;
    users: number;
    leads: number;
    call_sessions: number;
    appointments: number;
    agent_configs: number;
    knowledge_documents: number;
  };
}

export interface FirestoreSyncResult {
  success: boolean;
  message: string;
  synced_records: {
    organizations: number;
    users: number;
    leads: number;
    call_sessions: number;
    appointments: number;
    agent_configs: number;
    knowledge_documents: number;
    status: string;
    message?: string;
  };
}

export interface Application {
  id: string;
  organization_id?: string;
  project_id?: string | null;
  customer_name: string;
  phone: string;
  email?: string;
  form_name: string;
  source_url?: string;
  form_data?: Record<string, any>;
  ai_call_status: 'TRIGGERED' | 'CALL_IN_PROGRESS' | 'COMPLETED' | 'FAILED' | 'PENDING';
  call_outcome: string;
  call_session_id?: string;
  call_code?: string;
  duration_seconds?: number;
  submitted_at: string;
}

export interface ApplicationDetail extends Application {
  call_session?: {
    id: string;
    call_code: string;
    status: string;
    outcome: string;
    duration_seconds: number;
    ai_speaking_seconds: number;
    customer_speaking_seconds: number;
    started_at: string;
    recording_url?: string;
    messages: Array<{
      id: string;
      speaker: 'AI' | 'LEAD' | 'CUSTOMER';
      text: string;
      translation_en?: string;
      start_time: number;
      end_time: number;
    }>;
    intelligence?: {
      summary?: string;
      customer_intent?: string;
      lead_quality?: string;
      budget?: string;
      timeline?: string;
      sentiment?: string;
      key_topics?: string[];
      next_action?: string;
    };
    appointment?: {
      id: string;
      title: string;
      scheduled_at: string;
      status: string;
    };
  };
}

export interface ClientOrganization {
  id: string;
  name: string;
  slug: string;
  industry: string;
  plan_tier: 'ENTERPRISE' | 'GROWTH' | 'STARTER';
  rate_per_minute: number;
  monthly_budget_inr: number;
  status: 'ACTIVE' | 'TRIAL' | 'PAUSED';
  contact_name?: string;
  contact_email?: string;
  contact_phone?: string;
  logo_url?: string;
  website_url?: string;
  created_at?: string;
  application_count: number;
  call_count: number;
  connected_call_count: number;
  connect_rate_percent: number;
  total_minutes_used: number;
  total_billed_inr: number;
  budget_consumed_percent: number;
  appointments_count: number;
  outcomes: Record<string, number>;
  last_active_at?: string;
}

export interface CompanyOverviewStats {
  total_clients: number;
  active_clients: number;
  total_applications: number;
  total_calls: number;
  connected_calls: number;
  overall_connect_rate: number;
  total_minutes_used: number;
  total_billed_inr: number;
  total_appointments: number;
  industry_breakdown: Array<{ industry: string; client_count: number }>;
  daily_trends: Array<{ date: string; calls: number; applications: number }>;
}

export interface ClientActivityDrilldown {
  client: {
    id: string;
    name: string;
    slug: string;
    industry: string;
    plan_tier: string;
    rate_per_minute: number;
    monthly_budget_inr: number;
    status: string;
    contact_name?: string;
    contact_email?: string;
    contact_phone?: string;
    logo_url?: string;
    website_url?: string;
    timezone?: string;
    business_hours?: string;
  };
  stats: {
    total_applications: number;
    total_calls: number;
    total_minutes_used: number;
    total_billed_inr: number;
    total_appointments: number;
  };
  recent_applications: Application[];
  recent_calls: Array<{
    id: string;
    call_code: string;
    lead_name: string;
    lead_phone: string;
    status: string;
    outcome: string;
    duration_seconds: number;
    started_at: string;
    recording_url?: string;
    summary: string;
    customer_intent: string;
    messages_count: number;
    messages: Array<{
      speaker: string;
      text: string;
      translation_en?: string;
      start_time: number;
    }>;
  }>;
  recent_appointments: Array<{
    id: string;
    lead_name: string;
    lead_phone: string;
    title: string;
    scheduled_at: string;
    location_or_link?: string;
    status: string;
  }>;
}

export interface AdminTopKPIs {
  total_clients: number;
  active_clients: number;
  deactivated_clients: number;
  total_ai_calls: number;
  current_billing_inr: number;
  total_leads?: number;
  total_calling_minutes?: number;
  total_appointments?: number;
}

export interface AdminUsageOverview {
  total_leads?: number;
  total_ai_calls: number;
  total_calling_minutes?: number;
  total_appointments?: number;
  scheduled_callbacks?: number;
  not_interested?: number;
  no_answer?: number;
  busy?: number;
  call_failed?: number;
}

export interface AdminClientActivityItem {
  id: string;
  client_name: string;
  business_name: string;
  leads?: number;
  ai_calls: number;
  calling_minutes: number;
  appointments: number;
  status: 'ACTIVE' | 'DEACTIVATED' | string;
  last_activity?: string;
  rate_per_minute: number;
}

export interface AdminDayTrend {
  date: string;
  leads?: number;
  ai_calls: number;
  calling_minutes: number;
  appointments: number;
}

export interface AdminDashboardOverviewData {
  top_kpis: AdminTopKPIs;
  usage_overview?: AdminUsageOverview;
  client_activity?: AdminClientActivityItem[];
  day_wise_trends?: AdminDayTrend[];
}

export interface MasterClientItem {
  id: string;
  client_id: string;
  name?: string;
  client_name?: string;
  business_name: string;
  email: string;
  phone: string;
  business_type?: string;
  total_calls?: number;
  appointments?: number;
  status: 'Active' | 'Deactivated' | string;
  raw_status?: string;
  created_date: string;
  ai_calling_minutes?: number;
  calling_minutes?: number;
  billing?: number;
  rate_per_minute?: number;
  address?: string;
  api_key?: string;
  ai_service?: string;
  ai_calling_number?: string;
  total_leads?: number;
  ai_calls?: number;
  last_activity?: string;
  monthly_budget_inr?: number;
  billing_mode?: string;
  plan_tier?: string;
}

/** One field the AI should collect from a lead during the call. */
export interface LeadCollectField {
  key: string;
  label: string;
  enabled: boolean;
  required: boolean;
  hint?: string;
}

export interface ProjectTrainingDetails {
  category?: string;
  price_range?: string;
  highlights?: string;
  site_address?: string;
  brochure_url?: string;
}

export interface ProjectProfileView {
  id: string;
  name: string;
  code?: string;
  location?: string;
  description?: string;
  website_url?: string;
  receiving_phone_number?: string;
  status?: string;
  color?: string;
  avatar?: string;
  is_default?: boolean;
  details?: ProjectTrainingDetails;
  collect_fields?: LeadCollectField[];
  training_data?: Record<string, any>;
}

/** Client Training Room — own company's AI speaking concept (per project when selected) */
export interface TrainingRoomCompany {
  organization_id?: string;
  project_id?: string | null;
  project_name?: string | null;
  project?: ProjectProfileView;
  id: string;
  client_id?: string;
  business_name: string;
  client_name?: string;
  business_type?: string;
  status?: string;
  language?: string | null;
  voice_id?: string | null;
  agent_name?: string | null;
  concept: string;
  has_concept: boolean;
  training_complete?: boolean;
  missing_fields?: string[];
  updated_at?: string | null;
  allowed_steps?: {
    step1: boolean;
    step2: boolean;
    step3: boolean;
  };
  synced_with_voice_platform?: boolean;
  voice_sync_error?: string | null;
}

export interface PlatformPermissions {
  /** @deprecated removed from Platform Permissions UI — kept optional for old rows */
  languages?: string[];
  max_projects: number;
  project_creation_enabled?: boolean;
  unlimited_projects?: boolean;
  whatsapp_integration: boolean;
  website_integrations?: boolean;
  quick_calls_enabled?: boolean;
  enquiry_calls_enabled?: boolean;
  auto_call_on: {
    connection_failed: boolean;
    busy: boolean;
    not_answered: boolean;
  };
  bulk_calling_enabled?: boolean;
  max_bulk_calling: number;
  sub_users_enabled?: boolean;
  max_users: number;
  max_roles: number;
  training_room_steps: {
    step1: boolean;
    step2: boolean;
    step3: boolean;
  };
  billing_type?: 'PAYG' | 'RESTRICTED' | string;
  minutes_restriction_enabled: boolean;
  calling_minutes_limit: number;
  subscription_plan_id?: string;
  subscription_plan_name?: string;
}

export interface BillingHistoryRow {
  previous_rate: number | null;
  current_rate: number;
  effective_from: string | null;
  changed_by?: string | null;
  notes?: string | null;
}

export interface PermissionHistoryRow {
  previous_permissions: PlatformPermissions | null;
  current_permissions: PlatformPermissions;
  previous_rate?: number | null;
  current_rate?: number | null;
  effective_from: string | null;
  changed_by?: string | null;
  notes?: string | null;
}

export interface MasterClientCreatePayload {
  business_name: string;
  phone: string;
  ai_calling_number?: string;
  address?: string;
  name: string; // Authorized signatory
  email: string; // Portal login email
  business_type?: string;
  ai_service_name?: string;
  ai_language?: string;
  ai_voice?: string;
  daily_call_quota?: number;
  concurrency_limit?: number;
  selected_rate_id?: string;
  rate_per_minute?: number;
  billing_unit?: string;
  billing_status?: string;
  status?: string;
  login_email?: string;
  initial_password?: string;
  monthly_budget_inr?: number;
  industry?: string;
  billing_type?: string;
  platform_permissions?: PlatformPermissions;
  /** Landing business enquiry ID when onboarding via Rollback */
  source_enquiry_id?: string;
}

export interface ClientFullDetailsData {
  client_info: {
    client_id: string;
    id?: string;
    name?: string;
    client_name?: string;
    business_name: string;
    email: string;
    phone: string;
    ai_calling_number?: string;
    business_type?: string;
    address?: string;
    status: string;
    raw_status?: string;
    created_date: string;
    rate_per_minute?: number;
    billing_status?: string;
    api_key?: string;
    platform_permissions?: PlatformPermissions | null;
  };
  platform_permissions?: PlatformPermissions | null;
  usage_metrics?: {
    total_ai_calls: number;
    appointments_booked: number;
    missed_calls: number;
    calling_minutes: number;
  };
  usage?: {
    total_leads?: number;
    total_ai_calls?: number;
    total_calling_minutes?: number;
    total_appointments?: number;
  };
  billing_summary?: {
    billing_period: string;
    total_minutes: number;
    current_rate: number;
    current_amount_inr: number;
    billing_status: string;
  };
  billing_history?: BillingHistoryRow[];
  permission_history?: PermissionHistoryRow[];
  recent_ai_calls?: Array<{
    id: string;
    call_code: string;
    customer_name: string;
    phone: string;
    duration_seconds: number;
    started_at: string;
    status: string;
    outcome: string;
    summary: string;
  }>;
  recent_leads?: any;
}

export interface RevisionBillingItem {
  period: string;
  ai_calls: number;
  calling_minutes: number;
  rate_per_minute: number;
  total_billed: number;
  appointments_booked: number;
  missed_calls?: number;
  billing_status?: string;
}

export interface RevisionBillingResponse {
  clients: Array<{ id: string; client_name: string; business_name: string }>;
  selected_client_id: string;
  selected_client_name: string;
  view_mode: 'daily' | 'monthly' | 'yearly';
  statistics: {
    total_ai_calls: number;
    appointments_booked: number;
    total_calling_minutes: number;
    total_revenue_billed: number;
    missed_calls?: number;
  };
  breakdown: RevisionBillingItem[];
}

export interface RevisionDataResponse {
  selected_client_id: string;
  general_stats: AdminUsageOverview;
  call_statistics: {
    ai_calls: number;
    calling_minutes: number;
    average_call_duration_seconds: number;
  };
  lead_statistics: {
    total_leads: number;
    new_leads: number;
    called_leads: number;
    appointment_leads: number;
    callback_leads: number;
    not_interested_leads: number;
  };
  appointment_statistics: {
    total_appointments: number;
    upcoming_appointments: number;
    completed_appointments: number;
    cancelled_appointments: number;
  };
  day_wise_performance: Array<{
    label: string;
    leads: number;
    ai_calls: number;
    calling_minutes: number;
    appointments: number;
  }>;
  month_wise_performance: Array<{
    label: string;
    leads: number;
    ai_calls: number;
    calling_minutes: number;
    appointments: number;
  }>;
}

export interface BillingKPIs {
  total_billable_minutes: number;
  total_client_charges: number;
  paid_amount: number;
  pending_amount: number;
  overdue_amount: number;
}

export interface ClientBillingTableRow {
  client_id: string;
  client_name: string;
  billing_period: string;
  ai_calls: number;
  calling_minutes: number;
  rate: number;
  usage_charge: number;
  additional_charges: number;
  discount: number;
  tax: number;
  total: number;
  billing_status: 'Paid' | 'Pending' | 'Overdue' | string;
}

export interface BillingOverviewResponse {
  kpis: BillingKPIs;
  client_billing_table: ClientBillingTableRow[];
}

export interface InvoiceItem {
  id: string;
  invoice_number: string;
  client_id: string;
  client_name: string;
  billing_period: string;
  total_calls: number;
  total_minutes: number;
  rate_applied: number;
  usage_charge: number;
  additional_charges: number;
  discount: number;
  tax: number;
  final_amount: number;
  status: 'PAID' | 'PENDING' | 'OVERDUE' | string;
  created_date?: string;
  notes?: string;
}

export interface FinanceRateItem {
  id: string;
  service_name: string;
  billing_unit: string;
  client_rate: number;
  internal_cost: number;
  description?: string;
  effective_from: string;
  effective_until?: string;
  status: 'ACTIVE' | 'DEACTIVATED' | 'ARCHIVED' | string;
  created_by: string;
  created_date: string;
}

export interface FinanceRatesResponse {
  active_rates: FinanceRateItem[];
  rate_history: FinanceRateItem[];
}

export interface FinanceMarginAnalysis {
  total_minutes: number;
  client_rate: number;
  internal_cost_rate: number;
  client_revenue_inr: number;
  internal_cost_inr: number;
  gross_margin_inr: number;
  gross_margin_percent: number;
}

export interface IntegrationCardItem {
  id: string;
  category: string;
  provider: string;
  status: 'CONNECTED' | 'DEGRADED' | 'DISCONNECTED' | string;
  config_masked: Record<string, any>;
  is_enabled: boolean;
  last_checked: string;
  usage_stats?: Record<string, any>;
}

export interface AuditLogItem {
  id: string;
  timestamp: string;
  admin_user: string;
  action: string;
  module: string;
  client_name: string;
  previous_value: string;
  new_value: string;
  details?: Record<string, any>;
}

export interface AdminSettingsData {
  company: {
    name: string;
    logo_url?: string;
    email: string;
    phone: string;
    address: string;
    currency: string;
    timezone: string;
  };
  admin_users: Array<{
    id: string;
    name: string;
    email: string;
    role: string;
    status: string;
    last_login?: string;
  }>;
  roles: Array<{
    role: string;
    code: string;
    description: string;
    users_count: number;
  }>;
  security: {
    two_factor_auth: boolean;
    session_timeout_minutes: number;
    ip_allowlist: string;
    enforce_strong_password: boolean;
  };
  notifications: {
    notify_new_client: boolean;
    notify_high_usage: boolean;
    notify_billing_generated: boolean;
    notify_api_failure: boolean;
    notify_system_errors: boolean;
  };
}

export interface FollowUpSettings {
  id: string;
  organization_id: string;
  enabled: boolean;
  preferred_channel: 'WHATSAPP' | 'SMS' | 'BOTH' | string;
  brochure_pdf_url?: string | null;
  website_url?: string | null;
  maps_url?: string | null;
  site_visit_address?: string | null;
  rule_interested_send_brochure: boolean;
  rule_appointment_send_confirmation: boolean;
  rule_site_visit_send_location: boolean;
  require_messaging_consent: boolean;
  templates: Record<string, string>;
  whatsapp: {
    phone_number_id?: string | null;
    business_account_id?: string | null;
    configured: boolean;
    access_token_masked?: string | null;
    has_access_token?: boolean;
  };
  sms: {
    provider: string;
    sender_id?: string | null;
    configured: boolean;
    auth_key_masked?: string | null;
    has_credentials?: boolean;
  };
  test_phone?: string | null;
  updated_at?: string | null;
}

export interface FollowUpSettingsUpdate {
  enabled?: boolean;
  preferred_channel?: string;
  brochure_pdf_url?: string | null;
  website_url?: string | null;
  maps_url?: string | null;
  site_visit_address?: string | null;
  rule_interested_send_brochure?: boolean;
  rule_appointment_send_confirmation?: boolean;
  rule_site_visit_send_location?: boolean;
  require_messaging_consent?: boolean;
  templates?: Record<string, string>;
  whatsapp_phone_number_id?: string | null;
  whatsapp_business_account_id?: string | null;
  whatsapp_access_token?: string;
  sms_provider?: string;
  sms_sender_id?: string | null;
  sms_auth_key?: string;
  twilio_account_sid?: string;
  twilio_auth_token?: string;
  msg91_dlt_template_id?: string;
  test_phone?: string | null;
}

export interface FollowUpMessageItem {
  id: string;
  call_session_id?: string | null;
  lead_id?: string | null;
  channel: string;
  content_type: string;
  rule_type: string;
  to_phone: string;
  body_preview?: string | null;
  status: string;
  provider?: string | null;
  provider_message_id?: string | null;
  error_detail?: string | null;
  attempt_count: number;
  created_at?: string | null;
  sent_at?: string | null;
  delivered_at?: string | null;
}

export interface OverallDashboardProject {
  id: string;
  name: string;
  is_default: boolean;
  color: string;
  avatar?: string;
  code?: string;
}

export interface OverallDashboardStats {
  all_calls: number;
  number_calls: number;
  instant_calls: number;
  total_duration_seconds: number;
  total_duration: string;
  total_bill: number;
  total_paid: number;
  total_pending: number;
}

export interface MonthlyBillingRecord {
  period: string;
  period_key: string;
  all_calls: number;
  number_calls: number;
  instant_calls: number;
  duration_seconds: number;
  duration: string;
  bill: number;
  status: 'ONGOING' | 'PAID' | 'PENDING' | 'DUE' | 'OVERDUE' | string;
  payment: string;
}

export interface YearlyBillingRecord {
  year: string;
  period_key: string;
  all_calls: number;
  number_calls: number;
  instant_calls: number;
  duration_seconds: number;
  duration: string;
  bill: number;
  status: 'ONGOING' | 'PAID' | 'PENDING' | 'DUE' | 'OVERDUE' | string;
  payment: string;
  action: string;
}

export interface OverallDashboardResponse {
  organization_id: string;
  organization_name: string;
  account_started_at?: string;
  records_from_period?: string;
  selected_project_id: string;
  selected_project_name: string;
  selected_status: string;
  view_mode: 'monthly' | 'yearly';
  applied_rate_per_minute: number;
  projects: OverallDashboardProject[];
  statistics: OverallDashboardStats;
  monthly_records: MonthlyBillingRecord[];
  yearly_records: YearlyBillingRecord[];
}

export interface AdminOverallCompanyItem {
  id: string;
  name: string;
  code: string;
  rate_per_minute?: number;
}

export interface AdminOverallDashboardResponse {
  selected_company_id: string;
  selected_company_name: string;
  selected_project_id: string;
  selected_project_name: string;
  selected_status: string;
  view_mode: 'monthly' | 'yearly';
  account_started_at?: string;
  records_from_period?: string;
  companies: AdminOverallCompanyItem[];
  projects: OverallDashboardProject[];
  statistics: OverallDashboardStats;
  monthly_records: MonthlyBillingRecord[];
  yearly_records: YearlyBillingRecord[];
}




