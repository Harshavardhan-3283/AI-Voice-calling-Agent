import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Column, String, Integer, Float, Boolean, DateTime, ForeignKey, Text, JSON
)
from sqlalchemy.orm import relationship
from app.core.database import Base

def generate_uuid():
    return str(uuid.uuid4())

def generate_api_key():
    return f"kn_live_{uuid.uuid4().hex}"

def utc_now():
    return datetime.now(timezone.utc)

class Project(Base):
    """
    A client (Organization) can run multiple Projects — e.g. separate
    properties, campaigns, clinics, or business units under one login.

    Every operational record (lead, call, appointment, application,
    agent config, knowledge doc, call job) may belong to a Project.
    Organization stays the billing / auth tenant; Project is the workspace.
    """
    __tablename__ = "projects"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    code = Column(String(64), nullable=True, index=True)  # short display code e.g. PRJ-101
    description = Column(Text, nullable=True)
    location = Column(String(255), nullable=True)
    status = Column(String(32), default="ACTIVE")  # ACTIVE | PAUSED | ARCHIVED
    is_default = Column(Boolean, default=False)
    receiving_phone_number = Column(String(32), nullable=True)
    website_url = Column(String(512), nullable=True)
    color = Column(String(16), default="#059669")
    avatar = Column(String(64), nullable=True)
    # Structured Training Room profile: {details: {...}, collect_fields: [{key,label,enabled,required,hint}]}
    training_profile = Column(JSON, default=dict)
    # Multi-Industry Polymorphic Offering fields
    industry_vertical = Column(String(64), default="REAL_ESTATE", index=True)  # REAL_ESTATE, BFSI_LOANS, EDUCATION, AUTOMOTIVE, HEALTHCARE, ECOMMERCE_D2C, B2B_SAAS, SOLAR_HOME, CUSTOM
    offering_metadata = Column(JSON, default=dict)  # vertical catalog: courses & fees, car variants, loan types/interest rates, BHK & sq yds
    qualification_schema = Column(JSON, default=list)  # 3-5 fields AI extracts: ["monthly_salary", "cibil_score"]
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    organization = relationship("Organization", back_populates="projects")
    leads = relationship("Lead", back_populates="project")
    call_sessions = relationship("CallSession", back_populates="project")
    appointments = relationship("Appointment", back_populates="project")
    applications = relationship("Application", back_populates="project")
    agent_configs = relationship("AgentConfig", back_populates="project")
    knowledge_documents = relationship("KnowledgeDocument", back_populates="project")
    call_jobs = relationship("CallJob", back_populates="project")


# Polymorphic Offering alias for universal multi-industry compatibility
Offering = Project


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    name = Column(String(255), nullable=False)
    slug = Column(String(100), unique=True, nullable=False)
    api_key = Column(String(128), default=generate_api_key, unique=True)
    industry = Column(String(128), nullable=True)  # optional / legacy
    industry_vertical = Column(String(64), default="REAL_ESTATE")  # REAL_ESTATE, BFSI_LOANS, EDUCATION, AUTOMOTIVE, etc.
    address = Column(Text, nullable=True)
    plan_tier = Column(String(32), default="PAY_AS_YOU_GO")
    billing_mode = Column(String(32), default="PAYG")
    rate_per_minute = Column(Float, nullable=True)  # set only when admin/billing assigns a rate
    included_minutes = Column(Integer, nullable=True)  # from platform_permissions minutes cap / subscription
    # Legacy billing fields — no longer filled by Master Creations (kept nullable for old rows)
    monthly_budget_inr = Column(Float, nullable=True)
    daily_call_quota = Column(Integer, nullable=True)
    concurrency_limit = Column(Integer, nullable=True)
    daily_spend_limit = Column(Float, nullable=True)
    monthly_spend_limit = Column(Float, nullable=True)
    billing_status = Column(String(32), default="ACTIVE")
    status = Column(String(32), default="ACTIVE")
    contact_name = Column(String(255), nullable=True)
    contact_email = Column(String(255), nullable=True)
    contact_phone = Column(String(32), nullable=True)
    receiving_phone_number = Column(String(32), nullable=True)
    website_url = Column(String(512), nullable=True)
    logo_url = Column(String(512), nullable=True)
    timezone = Column(String(64), nullable=True)
    business_hours_start = Column(String(10), nullable=True)
    business_hours_end = Column(String(10), nullable=True)
    is_access_approved = Column(Boolean, default=True)
    subscription_status = Column(String(32), default="ACTIVE")
    # Start of the current 30-day AI-calling window (subscription orgs). Reset on renew/reactivate.
    subscription_activated_at = Column(DateTime, nullable=True)
    auto_call_new_leads = Column(Boolean, default=False)
    auto_call_delay_seconds = Column(Integer, nullable=True)
    auto_call_sources = Column(JSON, nullable=True)
    platform_permissions = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    projects = relationship("Project", back_populates="organization", cascade="all, delete-orphan")
    users = relationship("User", back_populates="organization", cascade="all, delete-orphan")
    client_roles = relationship("ClientRole", back_populates="organization", cascade="all, delete-orphan")
    leads = relationship("Lead", back_populates="organization", cascade="all, delete-orphan")
    applications = relationship("Application", back_populates="organization", cascade="all, delete-orphan")
    call_sessions = relationship("CallSession", back_populates="organization", cascade="all, delete-orphan")
    appointments = relationship("Appointment", back_populates="organization", cascade="all, delete-orphan")
    agent_configs = relationship("AgentConfig", back_populates="organization", cascade="all, delete-orphan")
    knowledge_documents = relationship("KnowledgeDocument", back_populates="organization", cascade="all, delete-orphan")
    enquiries = relationship("SubscriptionEnquiry", back_populates="organization", cascade="all, delete-orphan")


class ClientRole(Base):
    """A role created by a client's Super Admin inside the client portal.

    permissions JSON shape:
      {"pages": {"dashboard": true, "number-calls": false, ...},
       "projects": "ALL" | ["proj_id", ...]}
    """
    __tablename__ = "client_roles"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    permissions = Column(JSON, default=dict)
    is_system = Column(Boolean, default=False)  # Super Admin role — locked
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    organization = relationship("Organization", back_populates="client_roles")
    users = relationship("User", back_populates="client_role")


class User(Base):
    __tablename__ = "users"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False)
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    role = Column(String(32), default="ADMIN")  # ADMIN (=client Super Admin), SUB_ADMIN, MANAGER, OPERATOR, VIEWER
    phone = Column(String(32), nullable=True)
    status = Column(String(32), default="ACTIVE")  # ACTIVE | INACTIVE
    client_role_id = Column(String(64), ForeignKey("client_roles.id"), nullable=True, index=True)
    # Per-user overrides edited via "Edit Permissions": same shape as ClientRole.permissions.
    # Keys present here win over the role; absent keys inherit the role.
    permission_overrides = Column(JSON, nullable=True)
    avatar_url = Column(String(512), nullable=True)
    password_hash = Column(String(255), nullable=True)
    # Google OAuth identity (stable subject + issuer). Never grant AdminUser via Google.
    google_sub = Column(String(255), nullable=True, index=True)
    google_issuer = Column(String(255), nullable=True)
    must_change_password = Column(Boolean, default=True)
    password_changed_at = Column(DateTime, nullable=True)
    token_version = Column(Integer, default=1)
    mfa_enabled = Column(Boolean, default=False)
    mfa_secret_encrypted = Column(Text, nullable=True)
    mfa_recovery_hashes = Column(JSON, nullable=True)
    last_login = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    organization = relationship("Organization", back_populates="users")
    client_role = relationship("ClientRole", back_populates="users")



class Lead(Base):
    __tablename__ = "leads"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False)
    project_id = Column(String(64), ForeignKey("projects.id"), nullable=True, index=True)
    name = Column(String(255), nullable=False)
    phone = Column(String(32), nullable=False)
    email = Column(String(255), nullable=True)
    company = Column(String(255), nullable=True)
    requirement = Column(Text, nullable=True)
    source = Column(String(64), default="Website Form")  # Website Form, Google Ads, Meta Ads, Referral, CSV Import
    status = Column(String(64), default="NEW")  # NEW, CONTACTED, INTERESTED, QUALIFIED, APPOINTMENT_BOOKED, NOT_INTERESTED, CONVERTED, UNREACHABLE
    preferred_language = Column(String(32), nullable=True)
    custom_fields = Column(JSON, default=dict)
    # Dynamic extracted fields matching qualification_schema without migrations
    extracted_data = Column(JSON, default=dict)
    industry_vertical = Column(String(64), nullable=True)
    idempotency_key = Column(String(128), nullable=True, unique=True, index=True)
    is_dnc = Column(Boolean, default=False, index=True)
    dnc_reason = Column(String(255), nullable=True)
    dnc_at = Column(DateTime, nullable=True)
    consent_text = Column(Text, nullable=True)
    consent_hash = Column(String(64), nullable=True)
    consent_timestamp = Column(DateTime, nullable=True)
    consent_ip_hash = Column(String(64), nullable=True)
    consent_user_agent = Column(String(512), nullable=True)
    last_called_at = Column(DateTime, nullable=True)
    call_status = Column(String(64), default="IDLE")
    call_skip_reason = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    organization = relationship("Organization", back_populates="leads")
    project = relationship("Project", back_populates="leads")
    call_sessions = relationship("CallSession", back_populates="lead", cascade="all, delete-orphan", order_by="CallSession.created_at.desc()")
    appointments = relationship("Appointment", back_populates="lead", cascade="all, delete-orphan")


class CallSession(Base):
    __tablename__ = "call_sessions"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    call_code = Column(String(32), nullable=False, unique=True)  # e.g., CALL-1024
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False)
    project_id = Column(String(64), ForeignKey("projects.id"), nullable=True, index=True)
    lead_id = Column(String(64), ForeignKey("leads.id"), nullable=False)
    provider_call_id = Column(String(128), nullable=True)
    voice_call_id = Column(String(128), nullable=True, unique=True, index=True)
    voice_snapshot = Column(JSON, nullable=True)
    voice_snapshot_at = Column(DateTime, nullable=True)
    direction = Column(String(16), default="OUTBOUND")  # OUTBOUND, INBOUND
    # Original call-flow source retained across all views:
    # NUMBER_CALL (inbound), INSTANT_AUTO (form/webhook), INSTANT_MANUAL (CRM dialer)
    call_source = Column(String(32), default="INSTANT_MANUAL")
    called_number = Column(String(32), nullable=True)  # Company DID for inbound Number Calls
    platform_source = Column(String(128), nullable=True)  # Website / Meta / Google / Manual Dialer
    form_submission_id = Column(String(64), nullable=True)
    idempotency_key = Column(String(128), nullable=True, unique=True, index=True)
    language = Column(String(32), nullable=True)

    started_at = Column(DateTime, default=utc_now)
    answered_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, nullable=True)
    
    duration_seconds = Column(Integer, default=0)
    customer_speaking_seconds = Column(Integer, default=0)
    ai_speaking_seconds = Column(Integer, default=0)

    # Core AI Status System:
    # 🤖 AI Handled, 📅 Appointment Booked, 📞 Callback Scheduled, 📵 No Answer, 📵 Busy, ❌ Call Failed, 🚫 Not Interested
    status = Column(String(64), default="AI_HANDLED")
    outcome = Column(String(64), default="INTERESTED")  # APPOINTMENT_BOOKED, INTERESTED, QUALIFIED, CALLBACK_REQUESTED, NOT_INTERESTED, UNREACHABLE, FAILED

    # Dynamic qualification & vertical-specific fields extracted during the call
    extracted_data = Column(JSON, default=dict)

    recording_id = Column(String(64), nullable=True)
    ai_participated = Column(Boolean, default=True)

    # Retry Tracking (Busy, Not Answered, Call Failed, Connection Issue)
    original_call_id = Column(String(64), nullable=True, index=True)
    retry_attempt = Column(Integer, default=0)
    retry_source = Column(String(32), nullable=True)  # AUTOMATIC | MANUAL
    retry_status = Column(String(32), default="NONE")  # NONE, ELIGIBLE, SCHEDULED, CALLING, COMPLETED, MAX_RETRIES_REACHED
    next_retry_at = Column(DateTime, nullable=True)
    retry_count = Column(Integer, default=0)

    created_at = Column(DateTime, default=utc_now)

    organization = relationship("Organization", back_populates="call_sessions")
    project = relationship("Project", back_populates="call_sessions")
    lead = relationship("Lead", back_populates="call_sessions")
    messages = relationship("ConversationMessage", back_populates="call_session", cascade="all, delete-orphan", order_by="ConversationMessage.start_time.asc()")
    recording = relationship("CallRecording", back_populates="call_session", uselist=False, cascade="all, delete-orphan")
    intelligence = relationship("CallOutcomeIntelligence", back_populates="call_session", uselist=False, cascade="all, delete-orphan")
    appointments = relationship("Appointment", back_populates="call_session")


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    call_session_id = Column(String(64), ForeignKey("call_sessions.id"), nullable=False)
    speaker = Column(String(32), nullable=False)  # AI, LEAD
    text = Column(Text, nullable=False)  # Telugu text
    translation_en = Column(Text, nullable=True)  # English translation/transliteration
    start_time = Column(Float, default=0.0)
    end_time = Column(Float, default=0.0)
    confidence = Column(Float, default=0.98)
    language = Column(String(16), default="te-IN")
    created_at = Column(DateTime, default=utc_now)

    call_session = relationship("CallSession", back_populates="messages")


class CallRecording(Base):
    __tablename__ = "call_recordings"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    call_session_id = Column(String(64), ForeignKey("call_sessions.id"), nullable=False)
    storage_key = Column(String(255), nullable=False)
    duration_seconds = Column(Integer, default=0)
    format = Column(String(16), default="mp3")
    size_bytes = Column(Integer, default=1048576)
    waveform_peaks = Column(JSON, default=list)
    created_at = Column(DateTime, default=utc_now)

    call_session = relationship("CallSession", back_populates="recording")


class CallOutcomeIntelligence(Base):
    __tablename__ = "call_outcome_intelligence"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    call_session_id = Column(String(64), ForeignKey("call_sessions.id"), nullable=False)
    summary = Column(Text, nullable=False)
    customer_intent = Column(String(128), default="Interested")
    lead_quality = Column(String(32), default="High")  # High, Medium, Low
    requirement = Column(String(255), nullable=True)
    budget = Column(String(128), nullable=True)
    timeline = Column(String(128), nullable=True)
    next_action = Column(String(255), nullable=True)
    sentiment = Column(String(32), default="Positive")  # Positive, Neutral, Negative
    key_topics = Column(JSON, default=list)
    objections = Column(JSON, default=list)
    questions_asked = Column(JSON, default=list)
    created_at = Column(DateTime, default=utc_now)

    call_session = relationship("CallSession", back_populates="intelligence")


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False)
    project_id = Column(String(64), ForeignKey("projects.id"), nullable=True, index=True)
    lead_id = Column(String(64), ForeignKey("leads.id"), nullable=False)
    call_session_id = Column(String(64), ForeignKey("call_sessions.id"), nullable=True)
    title = Column(String(255), nullable=False)
    scheduled_at = Column(DateTime, nullable=False)
    status = Column(String(32), default="UPCOMING")  # UPCOMING, COMPLETED, CANCELLED, RESCHEDULED
    # Universal Multi-Industry Appointment Type
    appointment_type = Column(String(64), default="SITE_VISIT")  # SITE_VISIT, TEST_DRIVE, DEMO_CLASS, CONSULTATION, HOME_AUDIT, SALES_CALL, COD_CONFIRMATION
    
    appointment_source = Column(String(64), default="AI_VOICE_AGENT")  # 🤖 AI Booked
    # Mirrors linked call_session.call_source for view filtering (no duplicate records)
    call_flow_source = Column(String(32), nullable=True)  # NUMBER_CALL | INSTANT_AUTO | INSTANT_MANUAL
    notes = Column(Text, nullable=True)
    location_or_link = Column(String(255), default="Google Meet / Telephonic Consultation")
    created_at = Column(DateTime, default=utc_now)

    organization = relationship("Organization", back_populates="appointments")
    project = relationship("Project", back_populates="appointments")
    lead = relationship("Lead", back_populates="appointments")
    call_session = relationship("CallSession", back_populates="appointments")


class AgentConfig(Base):
    __tablename__ = "agent_configs"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False)
    project_id = Column(String(64), ForeignKey("projects.id"), nullable=True, index=True)
    name = Column(String(128), default="Telugu Sales Agent")
    language = Column(String(32), default="Telugu")
    voice_id = Column(String(64), default="te-IN-Standard-A (Female)")
    greeting_text = Column(Text, default="నమస్కారం! నేను Agent నుండి కాల్ చేస్తున్నాను. మీరు మా సేవల గురించి వివరాలు కోరారు, నేను మీకు ఎలా సహాయపడగలను?")
    greeting_text_en = Column(Text, default="Hello! I am calling from Agent. You requested details about our services, how can I help you today?")
    system_instructions = Column(Text, default="You are an empathetic, intelligent Telugu-speaking AI sales assistant. Your goals are: 1. Greet warmly in polite Telugu. 2. Understand customer requirement and budget. 3. Qualify the lead. 4. Offer appointment or consultation. 5. Confirm scheduled date and time.")
    
    max_call_duration_seconds = Column(Integer, default=600)
    max_retries = Column(Integer, default=3)
    retry_interval_minutes = Column(Integer, default=30)
    business_hours_only = Column(Boolean, default=True)
    allowed_start_time = Column(String(10), default="09:30")
    allowed_end_time = Column(String(10), default="19:00")
    
    recording_enabled = Column(Boolean, default=True)
    retention_days = Column(Integer, default=90)
    consent_announcement_enabled = Column(Boolean, default=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    organization = relationship("Organization", back_populates="agent_configs")
    project = relationship("Project", back_populates="agent_configs")


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False)
    project_id = Column(String(64), ForeignKey("projects.id"), nullable=True, index=True)
    title = Column(String(255), nullable=False)
    doc_type = Column(String(32), default="TEXT")  # TEXT, FAQ, PDF, URL
    content = Column(Text, nullable=False)
    source_url = Column(String(512), nullable=True)
    status = Column(String(32), default="INDEXED")  # INDEXED, PROCESSING, FAILED
    created_at = Column(DateTime, default=utc_now)

    organization = relationship("Organization", back_populates="knowledge_documents")
    project = relationship("Project", back_populates="knowledge_documents")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), nullable=True)  # Can be specific client or NULL for platform-wide
    user_id = Column(String(64), nullable=True)
    user_name = Column(String(128), default="Harsha Vardhan")
    action = Column(String(128), nullable=False)
    module = Column(String(64), default="Master")  # Master, Billing, Finance Setup, API & Integrations, Settings
    client_name = Column(String(255), nullable=True)
    previous_value = Column(Text, nullable=True)
    new_value = Column(Text, nullable=True)
    details = Column(JSON, default=dict)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(512), nullable=True)
    resource_id = Column(String(128), nullable=True)
    status = Column(String(32), default="SUCCESS")
    created_at = Column(DateTime, default=utc_now)


class FinanceRate(Base):
    __tablename__ = "finance_rates"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    service_name = Column(String(128), default="AI Voice Calling")
    billing_unit = Column(String(32), default="Per Minute")  # Per Minute, Per Hour, Fixed Charge
    client_rate = Column(Float, default=0.0)  # In INR ₹
    internal_cost = Column(Float, default=0.0)  # In INR ₹
    description = Column(Text, nullable=True)
    effective_from = Column(DateTime, default=utc_now)
    effective_until = Column(DateTime, nullable=True)  # None = Current active rate
    status = Column(String(32), default="ACTIVE")  # ACTIVE, DEACTIVATED, ARCHIVED
    created_by = Column(String(128), default="")
    created_at = Column(DateTime, default=utc_now)


class Invoice(Base):
    __tablename__ = "invoices"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    invoice_number = Column(String(64), unique=True, nullable=False)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False)
    billing_period_start = Column(DateTime, nullable=False)
    billing_period_end = Column(DateTime, nullable=False)
    total_calls = Column(Integer, default=0)
    total_minutes = Column(Float, default=0.0)
    rate_applied = Column(Float, default=4.00)
    usage_charge = Column(Float, default=0.0)
    additional_charges = Column(Float, default=0.0)
    discount = Column(Float, default=0.0)
    tax = Column(Float, default=0.0)  # GST 18%
    final_amount = Column(Float, default=0.0)
    status = Column(String(32), default="PENDING")  # PAID, PENDING, OVERDUE
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    organization = relationship("Organization")


class IntegrationConfig(Base):
    __tablename__ = "integration_configs"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    category = Column(String(64), nullable=False)  # Telephony, Speech-to-Text, LLM, Text-to-Speech, Realtime, Database, Storage, Calendar
    provider = Column(String(128), nullable=False)  # Exotel, Whisper, OpenAI, ElevenLabs, PostgreSQL, etc.
    status = Column(String(32), default="DISCONNECTED")  # CONNECTED, DEGRADED, DISCONNECTED
    config_masked = Column(JSON, default=dict)  # {"api_key": "••••••••••••7F92", "endpoint": "https://..."}
    config_secrets = Column(JSON, default=dict)  # stored credentials (never returned to clients)
    is_enabled = Column(Boolean, default=True)
    last_checked = Column(DateTime, default=utc_now)
    usage_stats = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class AdminUser(Base):
    __tablename__ = "admin_users"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=True)
    role = Column(String(64), default="SUPER_ADMIN")  # SUPER_ADMIN, ADMIN, FINANCE_ADMIN, OPERATIONS_ADMIN
    status = Column(String(32), default="ACTIVE")  # ACTIVE, DEACTIVATED
    token_version = Column(Integer, default=1)
    mfa_enabled = Column(Boolean, default=False)
    mfa_secret_encrypted = Column(Text, nullable=True)
    mfa_recovery_hashes = Column(JSON, nullable=True)
    last_login = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), nullable=True)
    event_type = Column(String(64), nullable=False)
    provider = Column(String(64), default="TELEPHONY")  # TELEPHONY, AI, CALENDAR
    payload = Column(JSON, default=dict)
    status = Column(String(32), default="PROCESSED")
    created_at = Column(DateTime, default=utc_now)


class Application(Base):
    __tablename__ = "applications"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False)
    project_id = Column(String(64), ForeignKey("projects.id"), nullable=True, index=True)
    customer_name = Column(String(255), nullable=False)
    phone = Column(String(32), nullable=False)
    email = Column(String(255), nullable=True)
    form_name = Column(String(128), default="Website Inquiry Form")
    source_url = Column(String(512), nullable=True)
    form_data = Column(JSON, default=dict)
    platform_source = Column(String(128), nullable=True)  # Website, Meta Ads, Google Ads, Zoho, etc.
    event_id = Column(String(128), nullable=True, unique=True, index=True)  # Idempotency for webhook retries
    ai_call_status = Column(String(64), default="COMPLETED")  # TRIGGERED, CALL_IN_PROGRESS, COMPLETED, FAILED
    call_session_id = Column(String(64), ForeignKey("call_sessions.id"), nullable=True)
    call_outcome = Column(String(64), default="APPOINTMENT_BOOKED")
    submitted_at = Column(DateTime, default=utc_now)
    created_at = Column(DateTime, default=utc_now)

    call_session = relationship("CallSession")
    organization = relationship("Organization", back_populates="applications")
    project = relationship("Project", back_populates="applications")


class ClientPaymentPeriod(Base):
    """Server-side payment/billing period status (replaces localStorage payment flags)."""
    __tablename__ = "client_payment_periods"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False, index=True)
    period_mode = Column(String(16), nullable=False)  # monthly | yearly
    period_key = Column(String(32), nullable=False)  # e.g. 2026-09 or 2026
    status = Column(String(16), default="PENDING")  # PAID | PENDING | OVERDUE
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)
    updated_by = Column(String(128), nullable=True)


class FollowUpSettings(Base):
    """Per-tenant post-call follow-up configuration (secrets stay server-side)."""
    __tablename__ = "follow_up_settings"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), unique=True, nullable=False, index=True)

    enabled = Column(Boolean, default=False)
    preferred_channel = Column(String(32), default="WHATSAPP")  # WHATSAPP, SMS, BOTH

    # Content (public)
    brochure_pdf_url = Column(String(1024), nullable=True)
    website_url = Column(String(1024), nullable=True)
    maps_url = Column(String(1024), nullable=True)
    site_visit_address = Column(Text, nullable=True)

    # Rules
    rule_interested_send_brochure = Column(Boolean, default=True)
    rule_appointment_send_confirmation = Column(Boolean, default=True)
    rule_site_visit_send_location = Column(Boolean, default=True)
    require_messaging_consent = Column(Boolean, default=True)

    # Templates (public text / Meta template names)
    templates = Column(JSON, default=dict)
    # e.g. interested_text, appointment_text, site_visit_text,
    # wa_template_interested, wa_template_appointment, wa_template_site_visit

    # Provider connection (non-secret display / IDs)
    whatsapp_phone_number_id = Column(String(128), nullable=True)
    whatsapp_business_account_id = Column(String(128), nullable=True)
    whatsapp_configured = Column(Boolean, default=False)
    sms_provider = Column(String(32), default="MSG91")  # MSG91 | TWILIO
    sms_sender_id = Column(String(64), nullable=True)
    sms_configured = Column(Boolean, default=False)

    # Secrets — never returned to API clients
    secrets = Column(JSON, default=dict)
    # whatsapp_access_token, sms_auth_key, sms_auth_token, twilio_account_sid, etc.

    test_phone = Column(String(32), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    organization = relationship("Organization")


class CallingSettings(Base):
    """Per-client calling & retry configuration."""
    __tablename__ = "calling_settings"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), unique=True, nullable=False, index=True)

    # Platform policy: always auto-retry after 60 minutes (see calling_policy.py).
    # Columns retained for compatibility; runtime code ignores client overrides.
    auto_call_failed_attempts = Column(Boolean, default=True)
    retry_delay_minutes = Column(Integer, default=60)
    max_retry_attempts = Column(Integer, default=3)

    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    organization = relationship("Organization")


class CallJob(Base):
    """Persistent outbound call queue — survives process restarts."""
    __tablename__ = "call_jobs"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False, index=True)
    project_id = Column(String(64), ForeignKey("projects.id"), nullable=True, index=True)
    lead_id = Column(String(64), ForeignKey("leads.id"), nullable=True, index=True)
    phone = Column(String(32), nullable=False)
    name = Column(String(255), nullable=False)
    # QUEUED | RUNNING | COMPLETED | FAILED | CANCELLED | DEAD
    status = Column(String(32), default="QUEUED", index=True)
    idempotency_key = Column(String(191), unique=True, nullable=False, index=True)
    call_source = Column(String(32), default="INSTANT_MANUAL")
    attempts = Column(Integer, default=0)
    max_attempts = Column(Integer, default=3)
    next_attempt_at = Column(DateTime, default=utc_now, index=True)
    last_error = Column(Text, nullable=True)
    call_session_id = Column(String(64), nullable=True)
    payload = Column(JSON, default=dict)
    batch_id = Column(String(64), nullable=True, index=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    organization = relationship("Organization")
    project = relationship("Project", back_populates="call_jobs")
    lead = relationship("Lead")


class RateHistory(Base):
    """Immutable effective-rate ledger when client rates change."""
    __tablename__ = "rate_history"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False, index=True)
    rate_per_minute = Column(Float, nullable=False)
    previous_rate = Column(Float, nullable=True)
    effective_from = Column(DateTime, default=utc_now)
    changed_by = Column(String(128), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)


class PermissionHistory(Base):
    """Immutable ledger when platform permissions change (previous → current)."""
    __tablename__ = "permission_history"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False, index=True)
    previous_permissions = Column(JSON, nullable=True)
    current_permissions = Column(JSON, nullable=False)
    previous_rate = Column(Float, nullable=True)
    current_rate = Column(Float, nullable=True)
    effective_from = Column(DateTime, default=utc_now)
    changed_by = Column(String(128), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)


class FollowUpMessage(Base):
    """Outbound follow-up attempt history with idempotency + delivery tracking."""
    __tablename__ = "follow_up_messages"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False, index=True)
    call_session_id = Column(String(64), ForeignKey("call_sessions.id"), nullable=True, index=True)
    lead_id = Column(String(64), ForeignKey("leads.id"), nullable=True, index=True)

    idempotency_key = Column(String(191), unique=True, nullable=False, index=True)
    channel = Column(String(16), nullable=False)  # WHATSAPP | SMS
    content_type = Column(String(64), default="TEXT")  # TEXT, TEMPLATE, DOCUMENT, LINKS
    rule_type = Column(String(64), nullable=False)  # INTERESTED, APPOINTMENT_BOOKED, SITE_VISIT, TEST, MANUAL
    to_phone = Column(String(32), nullable=False)
    body_preview = Column(Text, nullable=True)
    payload = Column(JSON, default=dict)

    status = Column(String(32), default="QUEUED")  # QUEUED, SENT, DELIVERED, READ, FAILED, SKIPPED
    provider = Column(String(64), nullable=True)
    provider_message_id = Column(String(191), nullable=True, index=True)
    error_detail = Column(Text, nullable=True)
    attempt_count = Column(Integer, default=1)

    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)
    sent_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)

    organization = relationship("Organization")


class SubscriptionEnquiry(Base):
    """Client subscription access request enquiry (PostgreSQL)."""
    __tablename__ = "subscription_enquiries"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=True, index=True)
    user_id = Column(String(64), ForeignKey("users.id"), nullable=True, index=True)

    account_type = Column(String(32), default="COMPANY")  # COMPANY | INDIVIDUAL
    company_name = Column(String(255), nullable=True)
    contact_name = Column(String(255), nullable=True)
    mobile_number = Column(String(32), nullable=False)
    email_address = Column(String(255), nullable=False)
    company_address = Column(Text, nullable=True)

    selected_plan = Column(String(64), default="Growth")  # Starter, Growth, Business
    subscription_amount = Column(String(64), default="₹7,999")
    billing_period = Column(String(32), default="Monthly")
    # [{plan, amount, event, at, by?}] — prior plans when client re-submits / upgrades
    plan_history = Column(JSON, nullable=True)

    status = Column(String(32), default="PENDING")  # PENDING, UNDER_REVIEW, APPROVED, REJECTED
    admin_notes = Column(Text, nullable=True)
    reviewed_by = Column(String(128), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    organization = relationship("Organization", back_populates="enquiries")
    user = relationship("User")


class BusinessEnquiry(Base):
    """Public landing-page 'Book Free Setup Demo' business enquiry."""
    __tablename__ = "business_enquiries"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    company_name = Column(String(255), nullable=False)
    business_address = Column(Text, nullable=False)
    contact_name = Column(String(255), nullable=False)
    mobile_number = Column(String(32), nullable=False)
    email_address = Column(String(255), nullable=False)
    monthly_lead_volume = Column(Integer, nullable=False)

    status = Column(String(32), default="PENDING", index=True)  # PENDING | REJECTED | (ACTIVE/EXPIRED derived)
    admin_notes = Column(Text, nullable=True)
    reviewed_by = Column(String(128), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    converted_organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=True, index=True)
    source_page = Column(String(512), nullable=True)

    created_at = Column(DateTime, default=utc_now, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class BusinessProfile(Base):
    """Working-copy business knowledge pack for the voice agent (per organization)."""
    __tablename__ = "business_profiles"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False, unique=True, index=True)
    business_name_en = Column(String(255), nullable=False, default="")
    business_name_te = Column(String(255), nullable=True)
    about_en = Column(Text, nullable=True)
    service_areas = Column(Text, nullable=True)
    agent_name = Column(String(64), default="మాయ")
    call_goal = Column(String(32), default="both")
    visit_hours_text = Column(Text, nullable=True)
    free_pickup_text = Column(Text, nullable=True)
    qualifying_questions_en = Column(JSON, default=list)
    never_say_en = Column(JSON, default=list)
    share_contact = Column(Boolean, default=False)
    sales_contact_name = Column(String(255), nullable=True)
    sales_contact_phone = Column(String(32), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    projects = relationship(
        "BusinessProfileProject",
        back_populates="profile",
        cascade="all, delete-orphan",
        order_by="BusinessProfileProject.order_index.asc()",
    )


class BusinessProfileProject(Base):
    """Project facts attached to a business profile working copy."""
    __tablename__ = "business_profile_projects"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    profile_id = Column(String(64), ForeignKey("business_profiles.id"), nullable=False, index=True)
    crm_project_id = Column(String(128), nullable=True)
    project_name_en = Column(String(255), nullable=False, default="")
    project_name_te = Column(String(255), nullable=True)
    location_en = Column(Text, nullable=True)
    nearby_places_en = Column(Text, nullable=True)
    unit_types = Column(JSON, default=list)
    price_text_en = Column(Text, nullable=True)
    approvals_text_en = Column(Text, nullable=True)
    possession_text_en = Column(Text, nullable=True)
    amenities_en = Column(Text, nullable=True)
    loan_text_en = Column(Text, nullable=True)
    booking_amount_text_en = Column(Text, nullable=True)
    maintenance_text_en = Column(Text, nullable=True)
    parking_and_power_text_en = Column(Text, nullable=True)
    extra_facts_en = Column(JSON, default=list)
    is_default = Column(Boolean, default=False)
    facts_te = Column(Text, nullable=True)
    english_lines = Column(JSON, default=list)
    order_index = Column(Integer, default=0)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    profile = relationship("BusinessProfile", back_populates="projects")


class CrmProfileVersion(Base):
    """Published snapshot of a business profile pushed to the voice platform."""
    __tablename__ = "crm_profile_versions"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    published_by = Column(String(255), nullable=True)
    published_at = Column(DateTime, default=utc_now)
    project_count = Column(Integer, default=0)
    facts_hash = Column(String(128), nullable=True)
    snapshot = Column(JSON, default=dict)
    status = Column(String(32), default="ACTIVE")  # ACTIVE | SUPERSEDED | ROLLED_BACK
    created_at = Column(DateTime, default=utc_now)


class ApiKey(Base):
    """Scoped API keys for public lead intake / integrations (never store raw key)."""
    __tablename__ = "api_keys"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False, index=True)
    project_id = Column(String(64), ForeignKey("projects.id"), nullable=True, index=True)
    name = Column(String(128), nullable=False)
    key_type = Column(String(32), default="publishable")  # secret | publishable
    key_prefix = Column(String(32), nullable=False, index=True)
    key_hash = Column(String(128), nullable=False)
    encrypted_raw_key = Column(Text, nullable=True)  # Stored only for publishable keys so they stay copyable
    scopes = Column(JSON, default=list)
    allowed_origins = Column(JSON, default=list)
    active = Column(Boolean, default=True)
    created_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    last_used_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)


class DncAuditLog(Base):
    """Audit trail for Do-Not-Call list changes."""
    __tablename__ = "dnc_audit_logs"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False, index=True)
    phone = Column(String(32), nullable=False, index=True)
    action = Column(String(16), nullable=False)  # ADD | REMOVE
    reason = Column(Text, nullable=True)
    actor_type = Column(String(32), default="USER")  # USER | VOICE_PLATFORM | SYSTEM
    actor_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utc_now)


class DeletedCallUsage(Base):
    """Preserves billed/quota call duration seconds when a project and its CallSessions are deleted."""
    __tablename__ = "deleted_call_usages"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    organization_id = Column(String(64), ForeignKey("organizations.id"), nullable=False, index=True)
    project_id = Column(String(64), nullable=True)
    call_session_id = Column(String(64), nullable=True)
    duration_seconds = Column(Integer, nullable=False, default=0)
    started_at = Column(DateTime, nullable=False, default=utc_now, index=True)
    created_at = Column(DateTime, default=utc_now)


class UserSession(Base):
    """Server-side refresh session & revocation family (H-05)."""
    __tablename__ = "user_sessions"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    subject_type = Column(String(16), nullable=False, index=True)  # USER | ADMIN
    subject_id = Column(String(64), nullable=False, index=True)
    organization_id = Column(String(64), nullable=True, index=True)
    family_id = Column(String(64), nullable=False, index=True)
    refresh_token_hash = Column(String(128), nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    replaced_by_id = Column(String(64), nullable=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(512), nullable=True)
    created_at = Column(DateTime, default=utc_now)


class PasswordResetToken(Base):
    """Single-use expiring self-service password reset token (H-03)."""
    __tablename__ = "password_reset_tokens"

    id = Column(String(64), primary_key=True, default=generate_uuid)
    subject_type = Column(String(16), nullable=False)  # USER | ADMIN
    subject_id = Column(String(64), nullable=False, index=True)
    email = Column(String(255), nullable=False, index=True)
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    ip_address = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utc_now)

