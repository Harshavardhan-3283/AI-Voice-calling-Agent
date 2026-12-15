from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, ConfigDict, Field

# Base Schema Config
class BaseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

# Organization & User Schemas
class OrganizationOut(BaseSchema):
    id: str
    name: str
    slug: str
    logo_url: Optional[str] = None
    timezone: str
    business_hours_start: str
    business_hours_end: str
    created_at: datetime

class UserOut(BaseSchema):
    id: str
    organization_id: str
    name: str
    email: str
    role: str
    avatar_url: Optional[str] = None
    must_change_password: bool = False
    created_at: datetime

# Project Schemas (multi-project workspace inside one client Organization)
class ProjectCreate(BaseModel):
    name: str
    description: Optional[str] = None
    location: Optional[str] = None
    receiving_phone_number: Optional[str] = None
    website_url: Optional[str] = None
    color: Optional[str] = None
    avatar: Optional[str] = None


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    location: Optional[str] = None
    status: Optional[str] = None  # ACTIVE | PAUSED | ARCHIVED
    receiving_phone_number: Optional[str] = None
    website_url: Optional[str] = None
    color: Optional[str] = None
    avatar: Optional[str] = None
    is_default: Optional[bool] = None


class ProjectOut(BaseSchema):
    id: str
    organization_id: str
    name: str
    code: Optional[str] = None
    description: Optional[str] = None
    location: Optional[str] = None
    status: str = "ACTIVE"
    is_default: bool = False
    receiving_phone_number: Optional[str] = None
    website_url: Optional[str] = None
    color: Optional[str] = None
    avatar: Optional[str] = None
    stats: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


# Lead Schemas
class LeadBase(BaseModel):
    name: str
    phone: str
    project_id: Optional[str] = None
    email: Optional[str] = None
    company: Optional[str] = None
    requirement: Optional[str] = None
    source: str = "Website Form"
    status: str = "NEW"
    preferred_language: Optional[str] = None
    custom_fields: Dict[str, Any] = Field(default_factory=dict)

class LeadCreate(LeadBase):
    pass

class LeadUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    company: Optional[str] = None
    requirement: Optional[str] = None
    source: Optional[str] = None
    status: Optional[str] = None
    preferred_language: Optional[str] = None
    custom_fields: Optional[Dict[str, Any]] = None

class LeadOut(LeadBase, BaseSchema):
    id: str
    organization_id: str
    project_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    total_calls_count: int = 0
    last_call_status: Optional[str] = None
    last_call_at: Optional[datetime] = None
    has_appointment: bool = False

# Message Schemas
class ConversationMessageOut(BaseSchema):
    id: str
    call_session_id: str
    speaker: str  # AI, LEAD
    text: str     # Telugu text
    translation_en: Optional[str] = None
    start_time: float
    end_time: float
    confidence: float = 0.98
    language: str = "te-IN"
    created_at: datetime

class CallRecordingOut(BaseSchema):
    id: str
    call_session_id: str
    storage_key: str
    duration_seconds: int
    format: str
    size_bytes: int
    waveform_peaks: List[float] = []
    created_at: datetime

class SignedRecordingUrlOut(BaseModel):
    recording_id: str
    call_session_id: str
    download_url: str
    playback_url: str
    expires_at: datetime
    format: str
    duration_seconds: int

class CallOutcomeIntelligenceOut(BaseSchema):
    id: str
    call_session_id: str
    summary: str
    customer_intent: str
    lead_quality: str
    requirement: Optional[str] = None
    budget: Optional[str] = None
    timeline: Optional[str] = None
    next_action: Optional[str] = None
    sentiment: str
    key_topics: List[str] = []
    objections: List[str] = []
    questions_asked: List[str] = []

# Call Session Schemas
class CallSessionOut(BaseSchema):
    id: str
    call_code: str
    organization_id: str
    project_id: Optional[str] = None
    project_name: Optional[str] = None
    lead_id: str
    lead_name: Optional[str] = None
    lead_phone: Optional[str] = None
    lead_company: Optional[str] = None
    lead_requirement: Optional[str] = None
    provider_call_id: Optional[str] = None
    direction: str
    call_source: str = "INSTANT_MANUAL"  # NUMBER_CALL | INSTANT_AUTO | INSTANT_MANUAL
    called_number: Optional[str] = None
    platform_source: Optional[str] = None
    form_submission_id: Optional[str] = None
    idempotency_key: Optional[str] = None
    voice_call_id: Optional[str] = None
    voice_snapshot: Optional[Dict[str, Any]] = None
    voice_snapshot_at: Optional[datetime] = None
    started_at: datetime
    answered_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    duration_seconds: int
    customer_speaking_seconds: int
    ai_speaking_seconds: int
    status: str
    outcome: str
    recording_id: Optional[str] = None
    ai_participated: bool
    language: Optional[str] = None
    created_at: datetime
    # Retry tracking (Busy, Not Answered, Call Failed, Connection Issue)
    original_call_id: Optional[str] = None
    retry_attempt: int = 0
    retry_source: Optional[str] = None
    retry_status: Optional[str] = "NONE"
    next_retry_at: Optional[datetime] = None
    retry_count: int = 0

class FormSubmissionDetails(BaseModel):
    """Submitted enquiry / dialer form payload for Instant Auto & Instant Manual calls."""
    application_id: Optional[str] = None
    form_name: Optional[str] = None
    platform_source: Optional[str] = None
    source_url: Optional[str] = None
    customer_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    city: Optional[str] = None
    requirement: Optional[str] = None
    target_goal: Optional[str] = None
    form_data: Dict[str, Any] = Field(default_factory=dict)
    submitted_at: Optional[datetime] = None
    call_source: Optional[str] = None


class WhatsAppDispatchDetails(BaseModel):
    sent: bool
    status: str = "NOT_SENT"
    to_phone: Optional[str] = None
    recipient_name: Optional[str] = None
    message_text: Optional[str] = None
    sent_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    channel: str = "WhatsApp Cloud API"
    requirement: Optional[str] = None
    appointment_time: Optional[str] = None
    brochure_url: Optional[str] = None
    error_detail: Optional[str] = None
    fields: Dict[str, Any] = Field(default_factory=dict)


class CallSessionDetailOut(CallSessionOut):
    lead: Optional[LeadOut] = None
    messages: List[ConversationMessageOut] = []
    recording: Optional[CallRecordingOut] = None
    intelligence: Optional[CallOutcomeIntelligenceOut] = None
    form_submission: Optional[FormSubmissionDetails] = None
    whatsapp_dispatch: Optional[WhatsAppDispatchDetails] = None
    retry_history: List[Dict[str, Any]] = []


# Calling & Retry Settings Schemas
class CallingSettingsOut(BaseSchema):
    id: str
    organization_id: str
    auto_call_failed_attempts: bool = True
    retry_delay_minutes: int = 60
    max_retry_attempts: int = 3
    calling_mode: str = "AUTOMATIC"
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class CallingSettingsUpdate(BaseModel):
    auto_call_failed_attempts: Optional[bool] = None
    retry_delay_minutes: Optional[int] = None
    max_retry_attempts: Optional[int] = None

# Appointment Schemas
class AppointmentBase(BaseModel):
    title: str
    scheduled_at: datetime
    status: str = "UPCOMING"
    appointment_source: str = "AI_VOICE_AGENT"  # 🤖 AI Booked
    notes: Optional[str] = None
    location_or_link: str = "Google Meet / Telephonic Consultation"

class AppointmentCreate(AppointmentBase):
    lead_id: str
    call_session_id: Optional[str] = None
    project_id: Optional[str] = None

class AppointmentUpdate(BaseModel):
    title: Optional[str] = None
    scheduled_at: Optional[datetime] = None
    status: Optional[str] = None
    appointment_source: Optional[str] = None
    notes: Optional[str] = None
    location_or_link: Optional[str] = None

class AppointmentOut(AppointmentBase, BaseSchema):
    id: str
    organization_id: str
    project_id: Optional[str] = None
    lead_id: str
    lead_name: Optional[str] = None
    lead_phone: Optional[str] = None
    lead_company: Optional[str] = None
    lead_requirement: Optional[str] = None
    call_session_id: Optional[str] = None
    call_code: Optional[str] = None
    call_flow_source: Optional[str] = None  # NUMBER_CALL | INSTANT_AUTO | INSTANT_MANUAL
    call_direction: Optional[str] = None
    call_duration_seconds: Optional[int] = None
    called_number: Optional[str] = None
    platform_source: Optional[str] = None
    created_at: datetime

# Lead Timeline Event Schema
class LeadTimelineEvent(BaseModel):
    id: str
    event_type: str  # LEAD_CREATED, CALL_ATTEMPT, CONVERSATION, QUALIFICATION, APPOINTMENT
    title: str
    description: str
    timestamp: datetime
    actor: str  # AI, SYSTEM, CUSTOMER
    metadata: Dict[str, Any] = Field(default_factory=dict)

class LeadTimelineOut(BaseModel):
    lead: LeadOut
    timeline: List[LeadTimelineEvent]

# Agent Configuration Schemas
class AgentConfigOut(BaseSchema):
    id: str
    organization_id: str
    project_id: Optional[str] = None
    name: str
    language: str
    voice_id: str
    greeting_text: str
    greeting_text_en: Optional[str] = None
    system_instructions: str
    max_call_duration_seconds: int
    max_retries: int
    retry_interval_minutes: int
    business_hours_only: bool
    allowed_start_time: str
    allowed_end_time: str
    recording_enabled: bool
    retention_days: int
    consent_announcement_enabled: bool
    updated_at: datetime

class AgentConfigUpdate(BaseModel):
    name: Optional[str] = None
    language: Optional[str] = None
    voice_id: Optional[str] = None
    greeting_text: Optional[str] = None
    greeting_text_en: Optional[str] = None
    system_instructions: Optional[str] = None
    max_call_duration_seconds: Optional[int] = None
    max_retries: Optional[int] = None
    retry_interval_minutes: Optional[int] = None
    business_hours_only: Optional[bool] = None
    allowed_start_time: Optional[str] = None
    allowed_end_time: Optional[str] = None
    recording_enabled: Optional[bool] = None
    retention_days: Optional[int] = None
    consent_announcement_enabled: Optional[bool] = None

# Knowledge Base Schemas
class KnowledgeDocumentCreate(BaseModel):
    title: str
    doc_type: str = "TEXT"  # TEXT, FAQ, PDF, URL
    content: str
    source_url: Optional[str] = None
    project_id: Optional[str] = None

class KnowledgeDocumentOut(BaseSchema):
    id: str
    organization_id: str
    project_id: Optional[str] = None
    title: str
    doc_type: str
    content: str
    source_url: Optional[str] = None
    status: str
    created_at: datetime

# Dashboard & Analytics Schemas
class DashboardMetricsOut(BaseModel):
    total_calls: int
    answered_calls: int
    no_answer_calls: int
    failed_calls: int
    busy_calls: int
    
    ai_handled_calls: int
    ai_resolution_rate: float
    average_call_duration_seconds: int
    
    total_conversation_minutes: int
    ai_speaking_minutes: int
    customer_speaking_minutes: int
    
    qualified_leads: int
    appointments_booked: int
    callbacks_scheduled: int
    not_interested: int
    
    appointment_booking_rate: float

class AIPerformanceTimeSeriesPoint(BaseModel):
    date: str
    total_calls: int
    ai_handled: int
    failed_unanswered: int
    appointments: int
    conversation_minutes: float
    average_duration_seconds: int

class AIPerformanceOut(BaseModel):
    overview: DashboardMetricsOut
    status_distribution: Dict[str, int]
    time_series: List[AIPerformanceTimeSeriesPoint]
    funnel_metrics: List[Dict[str, Any]]

# Live Simulator Action Schemas
class StartSimulatedCallRequest(BaseModel):
    lead_name: str = "Ravi Kumar"
    phone: str = "+91 98480 11223"
    scenario: str = "website_inquiry"  # website_inquiry, real_estate_plot, solar_installation, cloud_erp
