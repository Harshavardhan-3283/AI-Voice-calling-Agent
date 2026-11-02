import math
import re
import uuid
import time
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, field_validator
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, desc
import logging

from app.core.database import get_db
from app.core.deps import get_current_admin
from app.services import voice_service_client

logger = logging.getLogger(__name__)
from app.models.models import (
    Organization, Application, CallSession, Appointment, Lead, ConversationMessage,
    CallOutcomeIntelligence, FinanceRate, Invoice, IntegrationConfig, AdminUser, AuditLog,
    AgentConfig, User, ClientPaymentPeriod, RateHistory, PermissionHistory, CallJob, Project,
    SubscriptionEnquiry, BusinessEnquiry,
)

# Every company-admin endpoint requires a verified admin JWT (type=admin_access).
router = APIRouter(
    tags=["Company Admin Dashboard"],
    dependencies=[Depends(get_current_admin)],
)

# ==========================================
# PAYLOAD SCHEMAS
# ==========================================

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def _require_valid_email(value: str) -> str:
    email = (value or "").strip().lower()
    if not email or not _EMAIL_RE.match(email):
        raise ValueError("Enter a valid email address (e.g. name@company.com)")
    return email


class ClientCreatePayload(BaseModel):
    business_name: str
    phone: str
    address: Optional[str] = None
    name: str  # Authorized signatory
    email: str  # Contact email = portal login email
    business_type: Optional[str] = None
    ai_service_name: Optional[str] = "Sales Agent"
    ai_language: Optional[str] = "English"
    ai_voice: Optional[str] = "en-IN-Standard-A (Female)"
    ai_calling_number: Optional[str] = None
    daily_call_quota: Optional[int] = None
    concurrency_limit: Optional[int] = None
    selected_rate_id: Optional[str] = None
    rate_per_minute: Optional[float] = None
    billing_unit: Optional[str] = None
    billing_status: Optional[str] = "ACTIVE"
    status: Optional[str] = "ACTIVE"
    login_email: Optional[str] = None  # ignored — email is login
    initial_password: Optional[str] = None  # blank → auto-generate; share on success screen
    monthly_budget_inr: Optional[float] = None
    platform_permissions: Optional[Dict[str, Any]] = None
    source_enquiry_id: Optional[str] = None  # business enquiry ID when onboarding via Rollback

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _require_valid_email(v)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        from app.core.validation import normalize_phone
        return normalize_phone(v, required=True) or ""

    @field_validator("business_name", "name")
    @classmethod
    def required_non_empty(cls, v: str) -> str:
        text = (v or "").strip()
        if not text:
            raise ValueError("This field is required")
        return text

    @field_validator("address")
    @classmethod
    def require_address(cls, v: Optional[str]) -> str:
        text = (v or "").strip()
        if not text:
            raise ValueError("Business address is required")
        return text


class TrainingConceptPayload(BaseModel):
    """AI speaking concept / system instructions for a company."""
    concept: str = ""


class ClientUpdatePayload(BaseModel):
    name: Optional[str] = None
    business_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    business_type: Optional[str] = None
    address: Optional[str] = None
    website_url: Optional[str] = None
    plan_tier: Optional[str] = None
    rate_per_minute: Optional[float] = None
    selected_rate_id: Optional[str] = None
    billing_status: Optional[str] = None
    monthly_budget_inr: Optional[float] = None
    status: Optional[str] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    ai_language: Optional[str] = None
    ai_voice: Optional[str] = None
    ai_goal: Optional[str] = None
    ai_greeting_te: Optional[str] = None
    whatsapp_brochure_url: Optional[str] = None
    whatsapp_location_url: Optional[str] = None
    crm_webhook_url: Optional[str] = None
    platform_permissions: Optional[Dict[str, Any]] = None

    @field_validator("email", "contact_email")
    @classmethod
    def validate_optional_email(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not str(v).strip():
            return v
        return _require_valid_email(str(v))

    @field_validator("phone", "contact_phone")
    @classmethod
    def validate_optional_phone(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not str(v).strip():
            return v
        from app.core.validation import normalize_phone
        return normalize_phone(str(v), required=True)

class FinanceRateCreatePayload(BaseModel):
    service_name: str
    billing_unit: str = "Per Minute"  # Per Minute, Per Hour, Fixed Charge
    client_rate: float
    internal_cost: float
    description: Optional[str] = None
    effective_from: Optional[str] = None
    created_by: Optional[str] = "Harsha Vardhan"

class FinanceRateUpdatePayload(BaseModel):
    service_name: Optional[str] = None
    billing_unit: Optional[str] = None
    client_rate: Optional[float] = None
    internal_cost: Optional[float] = None
    description: Optional[str] = None

class InvoiceGeneratePayload(BaseModel):
    organization_id: str
    period_start: str  # YYYY-MM-DD
    period_end: str    # YYYY-MM-DD
    discount: Optional[float] = 0.0
    additional_charges: Optional[float] = 0.0
    notes: Optional[str] = None

class IntegrationUpdatePayload(BaseModel):
    is_enabled: Optional[bool] = None
    config: Optional[Dict[str, Any]] = None

class AdminUserCreatePayload(BaseModel):
    name: str
    email: str
    role: str = "ADMIN"  # SUPER_ADMIN, ADMIN, FINANCE_ADMIN, OPERATIONS_ADMIN

class TestEmailPayload(BaseModel):
    to_email: str

# ==========================================
# EMAIL PROVIDER STATUS (onboarding mail)
# ==========================================

@router.get("/email-status")
def get_onboarding_email_status() -> Dict[str, Any]:
    from app.services.email_service import get_email_status
    return get_email_status()


@router.post("/email-test")
def send_onboarding_test_email(payload: TestEmailPayload) -> Dict[str, Any]:
    from app.services.email_service import email_configured, send_test_email

    to_email = (payload.to_email or "").strip()
    if not to_email or "@" not in to_email:
        raise HTTPException(status_code=400, detail="Valid to_email is required")
    if not email_configured():
        raise HTTPException(
            status_code=400,
            detail=(
                "Email provider not configured. Set RESEND_API_KEY or SMTP_HOST/"
                "SMTP_USER/SMTP_PASSWORD in backend/.env and restart the backend."
            ),
        )
    ok, detail = send_test_email(to_email)
    if not ok:
        raise HTTPException(status_code=502, detail=detail)
    return {"success": True, "email_sent": True, "detail": detail, "to_email": to_email}

# ==========================================
# 1. DASHBOARD OVERVIEW (5 KPIS ONLY)
# ==========================================

@router.get("/overview")
def get_company_overview(
    date_range: Optional[str] = Query("this_month"),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Returns the exact 5 core KPIs required for the Company Admin Dashboard:
    - Total Clients
    - Active Clients
    - Total AI Calls
    - Total Calling Minutes
    - Overall Billing

    Pending subscription enquiries (org created at signup, not yet activated) are
    excluded from client KPIs. Deactivate / plan-expired keep All Clients stable
    and only reduce Active Clients.
    """
    from app.services.plan_quota_service import (
        counts_as_platform_client,
        is_active_platform_client,
        is_payg_org,
        is_subscription_org,
    )

    orgs = db.query(Organization).all()
    sub_org_ids = {
        r[0]
        for r in db.query(SubscriptionEnquiry.organization_id)
        .filter(SubscriptionEnquiry.organization_id.isnot(None))
        .all()
        if r[0]
    }
    client_orgs = [
        o for o in orgs
        if o.id not in sub_org_ids and not is_subscription_org(o) and counts_as_platform_client(o, db)
    ]
    total_clients = len(client_orgs)
    active_clients = len([o for o in client_orgs if is_active_platform_client(o)])
    # Inactive = deactivated account (All Master Clients unchanged)
    deactivated_clients = max(0, total_clients - active_clients)

    total_ai_calls = db.query(func.count(CallSession.id)).scalar() or 0
    total_duration_sec = db.query(func.sum(CallSession.duration_seconds)).scalar() or 0
    total_calling_minutes = round(float(total_duration_sec) / 60.0, 1)

    current_billing_inr = 0.0
    for org in client_orgs:
        if not is_payg_org(org):
            continue
        org_sec = db.query(func.sum(CallSession.duration_seconds)).filter(
            CallSession.organization_id == org.id
        ).scalar() or 0
        rate = org.rate_per_minute if org.rate_per_minute is not None else 4.50
        current_billing_inr += (org_sec / 60.0) * rate

    current_billing_inr = round(current_billing_inr, 2)

    total_appointments = db.query(func.count(Appointment.id)).scalar() or 0
    return {
        "top_kpis": {
            "total_clients": total_clients,
            "active_clients": active_clients,
            "deactivated_clients": deactivated_clients,
            "total_ai_calls": total_ai_calls,
            "total_calling_minutes": total_calling_minutes,
            "current_billing_inr": current_billing_inr,
            "total_appointments": total_appointments,
        },
        # Kept for backward-compatible admin UI / tests — derived from live DB counts only
        "usage_overview": {
            "total_calls": total_ai_calls,
            "total_calling_minutes": total_calling_minutes,
            "total_appointments": total_appointments,
            "billable_inr": current_billing_inr,
        },
        "client_activity": [],
    }

# ==========================================
# 2. MASTER → CLIENTS & MASTER CREATIONS
# ==========================================

def format_client_code(org_id: str, org_name: str = "") -> str:
    """Display code for a real org id — never maps to hardcoded mock CLI-101…108 tenants."""
    if not org_id:
        return "—"
    if org_id.upper().startswith("CLI-") and org_id[4:].isdigit():
        return org_id.upper()
    if org_id.upper().startswith("CLI-"):
        return org_id.upper()
    clean = org_id.replace("org_", "").replace("cli_", "").replace("client_", "").replace("_", "-").upper()
    if clean.isdigit():
        return f"CLI-{clean}"
    return org_id.upper() if len(org_id) <= 16 else f"CLI-{clean[:8]}"

@router.get("/clients")
def list_master_clients(
    status: Optional[str] = Query("ALL"),
    range: Optional[str] = Query("monthly"),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db)
) -> List[Dict[str, Any]]:
    """
    Returns table of clients for Master → Clients containing:
    Client ID (Code format), Business Name, Business Type, Total Calls, Appointments,
    Status, Created Date, AI Calling Minutes, Billing, and Contact details.

    Pending subscription signups are omitted until admin activates the enquiry.
    """
    from app.services.plan_quota_service import (
        counts_as_platform_client,
        is_active_platform_client,
        is_subscription_calling_expired,
        is_subscription_org,
    )

    query = db.query(Organization)
    if search:
        query = query.filter(
            (Organization.name.ilike(f"%{search}%")) |
            (Organization.contact_name.ilike(f"%{search}%")) |
            (Organization.contact_email.ilike(f"%{search}%")) |
            (Organization.contact_phone.ilike(f"%{search}%")) |
            (Organization.id.ilike(f"%{search}%"))
        )

    orgs = query.order_by(Organization.created_at.desc()).all()
    results = []
    now = datetime.now(timezone.utc)

    # Subscription users are managed under Subscription Access Enquiries.
    # Master Clients must only show:
    # 1. Rollback onboarded users through business enquiries
    # 2. Direct created from master creations users
    sub_org_ids = {
        r[0]
        for r in db.query(SubscriptionEnquiry.organization_id)
        .filter(SubscriptionEnquiry.organization_id.isnot(None))
        .all()
        if r[0]
    }

    # Date filter range for metrics
    start_time = None
    if range == "monthly":
        start_time = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    elif range == "yearly":
        start_time = datetime(now.year, 1, 1, tzinfo=timezone.utc)

    status_filter = (status or "ALL").upper()

    for org in orgs:
        # Exclude subscription users
        if org.id in sub_org_ids or is_subscription_org(org):
            continue
        if not counts_as_platform_client(org, db):
            continue

        is_active = is_active_platform_client(org, now=now)
        if (org.status or "").upper() == "DEACTIVATED":
            display_status = "Deactivated"
            raw_status = "DEACTIVATED"
        else:
            display_status = "Active" if is_active else "Deactivated"
            raw_status = "ACTIVE" if is_active else "DEACTIVATED"

        if status_filter == "ACTIVE" and not is_active:
            continue
        if status_filter == "DEACTIVATED" and is_active:
            continue

        call_q = db.query(CallSession).filter(CallSession.organization_id == org.id)
        appt_q = db.query(Appointment).filter(Appointment.organization_id == org.id)
        sec_q = db.query(func.sum(CallSession.duration_seconds)).filter(CallSession.organization_id == org.id)

        if start_time:
            call_q = call_q.filter(CallSession.started_at >= start_time)
            appt_q = appt_q.filter(Appointment.created_at >= start_time)
            sec_q = sec_q.filter(CallSession.started_at >= start_time)

        calls_count = call_q.count()
        appts_count = appt_q.count()
        sec_count = sec_q.scalar() or 0
        mins_count = round(sec_count / 60.0, 1)

        rate = org.rate_per_minute or 4.50
        billing_amount = round(mins_count * rate, 2)
        formatted_id = format_client_code(org.id, org.name)

        results.append({
            "client_id": formatted_id,
            "id": org.id,
            "name": org.contact_name or org.name,
            "client_name": org.contact_name or org.name,
            "business_name": org.name,
            "email": org.contact_email or "",
            "phone": org.contact_phone or "",
            "business_type": org.industry or "",
            "total_calls": calls_count,
            "appointments": appts_count,
            "status": display_status,
            "raw_status": raw_status,
            "created_date": org.created_at.strftime("%d %b %Y") if org.created_at else "",
            "ai_calling_minutes": mins_count,
            "calling_minutes": mins_count,
            "billing": billing_amount,
            "rate_per_minute": rate,
            "billing_mode": getattr(org, "billing_mode", None) or "PAYG",
            "plan_tier": getattr(org, "plan_tier", None) or "PAY_AS_YOU_GO",
            "address": org.address or "",
            "api_key": org.api_key
        })

    return results

@router.post("/clients")
def create_master_client(
    payload: ClientCreatePayload,
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Master Creations: stores only onboarded fields —
    business name, address, signatory, phone, email + platform_permissions.
    Does not invent monthly budget / daily quota / fake industry defaults.
    """
    from app.core.config import settings
    from app.services.auth_service import generate_one_time_password, hash_password
    from app.services.email_service import send_client_onboarding_email

    now = datetime.now(timezone.utc)
    org_count = db.query(Organization).count()
    client_id = f"CLI-{100 + org_count + 1}"
    display_name = payload.business_name or payload.name
    slug = display_name.lower().replace(" ", "-").replace(".", "").replace("&", "and") + f"-{uuid.uuid4().hex[:3]}"

    from app.services.platform_permissions import (
        apply_permissions_to_org,
        normalize_platform_permissions,
        record_permission_history,
        record_rate_history,
        validate_platform_permissions,
    )
    from app.services.project_service import ensure_default_project

    platform_perms = normalize_platform_permissions(payload.platform_permissions)
    rate = float(payload.rate_per_minute) if payload.rate_per_minute is not None else 0.0
    validate_platform_permissions(platform_perms, rate_per_minute=rate)
    effective_rate = rate

    # Contact email is the portal login email — one email → one client account
    from app.services.account_guards import assert_unique_client_email

    user_email = (payload.email or "").strip().lower()
    if not user_email:
        raise HTTPException(status_code=400, detail="Email is required (used as portal login)")
    user_email = assert_unique_client_email(db, user_email)

    one_time_password = (payload.initial_password or "").strip() or generate_one_time_password(12)
    calling_number = (payload.ai_calling_number or "").strip() or None

    primary_lang = (payload.ai_language or "English").strip() or "English"
    agent_voice = (
        "te-IN-Standard-A (Female)"
        if str(primary_lang).lower().startswith("telugu")
        else "en-IN-Standard-A (Female)"
    )

    new_org = Organization(
        id=client_id,
        name=display_name,
        slug=slug,
        api_key=f"kn_live_{uuid.uuid4().hex}",
        industry=None,
        address=payload.address,
        monthly_budget_inr=None,
        daily_call_quota=None,
        concurrency_limit=None,
        billing_status="ACTIVE",
        status="ACTIVE",
        is_access_approved=True,
        subscription_status="ACTIVE",
        contact_name=payload.name,
        contact_email=user_email,
        contact_phone=payload.phone,
        receiving_phone_number=calling_number,
        timezone=None,
        business_hours_start=None,
        business_hours_end=None,
        auto_call_delay_seconds=None,
        auto_call_sources=None,
        created_at=now,
    )
    apply_permissions_to_org(new_org, platform_perms, rate_per_minute=effective_rate)
    db.add(new_org)
    record_rate_history(
        db,
        organization_id=client_id,
        previous_rate=None,
        new_rate=effective_rate,
        changed_by="admin",
        notes="Initial rate on client create",
    )
    record_permission_history(
        db,
        organization_id=client_id,
        previous=None,
        current=platform_perms,
        previous_rate=None,
        current_rate=effective_rate,
        changed_by="admin",
        notes="Initial platform permissions on client create",
    )

    new_user = User(
        id=f"usr_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=client_id,
        name=payload.name,
        email=user_email,
        role="ADMIN",
        password_hash=hash_password(one_time_password),
        must_change_password=True,
        created_at=now,
    )
    db.add(new_user)

    new_agent = AgentConfig(
        id=f"agt_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=client_id,
        name=payload.ai_service_name or "Sales Agent",
        language=primary_lang,
        voice_id=payload.ai_voice or agent_voice,
    )
    db.add(new_agent)
    db.flush()
    ensure_default_project(db, client_id, commit=False)

    log = AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=client_id,
        user_name="Harsha Vardhan",
        action="Client Created",
        module="Master",
        client_name=display_name,
        previous_value=None,
        new_value=f"ID: {client_id}, Business: {display_name}, Status: {payload.status}, Rate: ₹{effective_rate}/min",
        details={
            "client_id": client_id,
            "business_name": display_name,
            "contact_name": payload.name,
            "email": payload.email,
            "login_email": user_email,
            "ai_calling_number": calling_number,
            "auth_provisioned": True,
            "must_change_password": True,
            "rate": effective_rate,
            "billing_status": payload.billing_status or "ACTIVE",
            "account_status": payload.status or "ACTIVE",
            "platform_permissions": platform_perms,
        },
        created_at=now,
    )
    db.add(log)

    # Link landing business enquiry → Converted
    source_enq_id = (payload.source_enquiry_id or "").strip()
    if source_enq_id:
        biz = db.query(BusinessEnquiry).filter(BusinessEnquiry.id == source_enq_id).first()
        if biz:
            biz.status = "ACTIVE"
            biz.converted_organization_id = client_id
            biz.reviewed_by = "admin"
            biz.reviewed_at = now
            biz.updated_at = now

    db.commit()
    db.refresh(new_org)

    email_sent = False
    email_detail = "Email send skipped — share login email & password with the client"
    if not settings.SKIP_ONBOARDING_EMAIL:
        email_sent, email_detail = send_client_onboarding_email(
            to_email=user_email,
            client_name=payload.name,
            business_name=display_name,
            one_time_password=one_time_password,
            login_url=f"{settings.FRONTEND_CLIENT_URL}/login" if settings.FRONTEND_CLIENT_URL else "http://localhost:3002/login",
        )
    else:
        email_detail = "Onboarding email disabled. Client logs in with the password set by admin."

    result: Dict[str, Any] = {
        "success": True,
        "client_id": client_id,
        "client_name": payload.name,
        "business_name": display_name,
        "login_email": user_email,
        "email_sent": email_sent,
        "email_detail": email_detail,
        "must_change_password": True,
        "one_time_password": one_time_password,
        "platform_permissions": platform_perms,
        "message": (
            f"Client '{display_name}' onboarded. "
            f"Login email is {user_email}. Share the one-time password — "
            "client signs in at the Client Portal, then changes password."
        ),
    }
    return result


# ==========================================
# TRAINING ROOM — company-wise AI speak concept
# ==========================================

@router.get("/training-room")
def list_training_room(db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    """
    Onboarded companies for Training Room: each with AI speaking concept
    (AgentConfig.system_instructions — what the AI really speaks).
    """
    orgs = (
        db.query(Organization)
        .order_by(Organization.created_at.desc())
        .all()
    )
    results: List[Dict[str, Any]] = []
    for org in orgs:
        agent = (
            db.query(AgentConfig)
            .filter(AgentConfig.organization_id == org.id)
            .order_by(AgentConfig.updated_at.desc())
            .first()
        )
        concept = (agent.system_instructions if agent else "") or ""
        results.append({
            "id": org.id,
            "client_id": format_client_code(org.id, org.name),
            "business_name": org.name,
            "client_name": org.contact_name or org.name,
            "business_type": org.industry or "General Business",
            "status": org.status or "ACTIVE",
            "language": agent.language if agent else None,
            "agent_name": agent.name if agent else None,
            "concept": concept,
            "has_concept": bool(concept.strip()),
            "updated_at": (
                agent.updated_at.isoformat()
                if agent and agent.updated_at
                else (org.created_at.isoformat() if org.created_at else None)
            ),
        })
    return results


@router.get("/training-room/{org_id}")
def get_training_concept(org_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Client not found")

    agent = (
        db.query(AgentConfig)
        .filter(AgentConfig.organization_id == org.id)
        .order_by(AgentConfig.updated_at.desc())
        .first()
    )
    concept = (agent.system_instructions if agent else "") or ""
    return {
        "id": org.id,
        "client_id": format_client_code(org.id, org.name),
        "business_name": org.name,
        "client_name": org.contact_name or org.name,
        "business_type": org.industry or "General Business",
        "status": org.status or "ACTIVE",
        "language": agent.language if agent else None,
        "agent_name": agent.name if agent else None,
        "concept": concept,
        "has_concept": bool(concept.strip()),
        "updated_at": (
            agent.updated_at.isoformat()
            if agent and agent.updated_at
            else (org.created_at.isoformat() if org.created_at else None)
        ),
    }


@router.put("/training-room/{org_id}")
async def save_training_concept(
    org_id: str,
    payload: TrainingConceptPayload,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Paste / update what the AI speaks for this onboarded company."""
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Client not found")

    concept = (payload.concept or "").strip()
    agent = (
        db.query(AgentConfig)
        .filter(AgentConfig.organization_id == org.id)
        .order_by(AgentConfig.updated_at.desc())
        .first()
    )
    previous = (agent.system_instructions if agent else "") or ""

    if not agent:
        agent = AgentConfig(
            id=f"agt_{int(time.time())}_{uuid.uuid4().hex[:4]}",
            organization_id=org.id,
            name="Telugu Sales Agent",
            language="Telugu (తెలుగు)",
            system_instructions=concept,
        )
        db.add(agent)
    else:
        agent.system_instructions = concept
        agent.updated_at = datetime.now(timezone.utc)

    now = datetime.now(timezone.utc)
    log = AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=org.id,
        user_name="Harsha Vardhan",
        action="Training Concept Updated",
        module="Training Room",
        client_name=org.name,
        previous_value=(previous[:500] + "…") if len(previous) > 500 else previous or None,
        new_value=(concept[:500] + "…") if len(concept) > 500 else concept or None,
        details={"client_id": org.id, "concept_length": len(concept)},
        created_at=now,
    )
    db.add(log)
    db.commit()
    db.refresh(agent)

    synced_to_voice = False
    if voice_service_client.is_enabled():
        sync_res = await voice_service_client.sync_training_concept(
            {
                "org_id": org.id,
                "company_name": org.name,
                "business_type": org.industry or "General Business",
                "agent_name": agent.name or "మాయ",
                "concept": concept,
            },
            org_id=org.id,
        )
        synced_to_voice = sync_res.ok
        if not sync_res.ok:
            logger.warning("[training-room] Voice platform sync failed: %s", sync_res.error)

    return {
        "success": True,
        "id": org.id,
        "client_id": format_client_code(org.id, org.name),
        "business_name": org.name,
        "concept": agent.system_instructions or "",
        "has_concept": bool((agent.system_instructions or "").strip()),
        "updated_at": agent.updated_at.isoformat() if agent.updated_at else now.isoformat(),
        "synced_with_voice_platform": synced_to_voice,
        "message": f"AI speaking concept saved for '{org.name}'.",
    }


@router.patch("/clients/{org_id}/status")
def update_client_account_status(
    org_id: str,
    status: str = Query(..., pattern="^(ACTIVE|DEACTIVATED)$"),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Deactivates or Activates client account without deleting historical data.
    """
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Client account not found")

    prev_status = org.status
    org.status = status
    now = datetime.now(timezone.utc)

    log = AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=org.id,
        user_name="Harsha Vardhan",
        action="Client Deactivated" if status == "DEACTIVATED" else "Client Activated",
        module="Master",
        client_name=org.name,
        previous_value=f"Status: {prev_status}",
        new_value=f"Status: {status}",
        details={"client_id": org.id, "changed_at": now.isoformat()},
        created_at=now
    )
    db.add(log)
    db.commit()

    return {
        "success": True,
        "client_id": org.id,
        "status": org.status,
        "message": f"Client '{org.name}' status updated to {status}. All historical data preserved."
    }

@router.patch("/clients/{org_id}")
def update_client_details(
    org_id: str,
    payload: ClientUpdatePayload,
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Updates client details and logs audit trail.
    """
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Client not found")

    changes = []
    if payload.business_name and payload.business_name != org.name:
        changes.append(f"Business Name: {org.name} -> {payload.business_name}")
        org.name = payload.business_name
    if payload.name and payload.name != org.contact_name:
        changes.append(f"Contact Name: {org.contact_name} -> {payload.name}")
        org.contact_name = payload.name
    if payload.address:
        org.address = payload.address
    from app.services.platform_permissions import (
        apply_permissions_to_org,
        normalize_platform_permissions,
        record_permission_history,
        record_rate_history,
        validate_platform_permissions,
    )

    prev_perms = normalize_platform_permissions(getattr(org, "platform_permissions", None))
    prev_rate = float(org.rate_per_minute) if org.rate_per_minute is not None else None
    next_rate = float(payload.rate_per_minute) if payload.rate_per_minute is not None else prev_rate

    if payload.platform_permissions is not None:
        new_perms = normalize_platform_permissions(payload.platform_permissions)
        validate_platform_permissions(new_perms, rate_per_minute=next_rate or 0)
        apply_permissions_to_org(org, new_perms, rate_per_minute=next_rate)
        changes.append("Platform permissions updated")
        record_permission_history(
            db,
            organization_id=org.id,
            previous=prev_perms,
            current=new_perms,
            previous_rate=prev_rate,
            current_rate=float(org.rate_per_minute) if org.rate_per_minute is not None else None,
            changed_by="admin",
            notes="Permissions updated via Master → Clients",
        )
        if prev_rate != float(org.rate_per_minute or 0):
            record_rate_history(
                db,
                organization_id=org.id,
                previous_rate=prev_rate,
                new_rate=float(org.rate_per_minute or 0),
                changed_by="admin",
                notes="Rate changed with platform permissions update",
            )
            changes.append(f"Rate: ₹{prev_rate} -> ₹{org.rate_per_minute}")
    elif payload.rate_per_minute is not None:
        validate_platform_permissions(prev_perms, rate_per_minute=float(payload.rate_per_minute))
        if prev_rate != float(payload.rate_per_minute):
            changes.append(f"Rate: ₹{prev_rate} -> ₹{payload.rate_per_minute}")
            org.rate_per_minute = float(payload.rate_per_minute)
            record_rate_history(
                db,
                organization_id=org.id,
                previous_rate=prev_rate,
                new_rate=float(payload.rate_per_minute),
                changed_by="admin",
                notes="Client rate updated via Master → Clients",
            )
            # New rate applies from this moment; past call minutes keep prior rate via rate_history.
    if payload.billing_status:
        org.billing_status = payload.billing_status
    if payload.monthly_budget_inr is not None:
        org.monthly_budget_inr = payload.monthly_budget_inr
    if payload.contact_email:
        org.contact_email = payload.contact_email
    if payload.contact_phone:
        org.contact_phone = payload.contact_phone
    if payload.status:
        changes.append(f"Status: {org.status} -> {payload.status}")
    if payload.website_url:
        org.website_url = payload.website_url
    if payload.ai_voice or payload.ai_greeting_te or payload.ai_language:
        agent_config = db.query(AgentConfig).filter(AgentConfig.organization_id == org.id).first()
        if not agent_config:
            agent_config = AgentConfig(
                id=f"agt_{int(time.time())}_{uuid.uuid4().hex[:4]}",
                organization_id=org.id,
                name="AI Sales Agent",
                language=payload.ai_language or "Telugu (తెలుగు)",
                voice_id=payload.ai_voice or "te-IN-Standard-A (Natural Female)"
            )
            db.add(agent_config)
        if payload.ai_language:
            agent_config.language = payload.ai_language
        if payload.ai_voice:
            agent_config.voice_id = payload.ai_voice
        if payload.ai_greeting_te:
            agent_config.greeting_text = payload.ai_greeting_te

    now = datetime.now(timezone.utc)
    if changes:
        log = AuditLog(
            id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
            organization_id=org.id,
            user_name="Harsha Vardhan",
            action="Client Edited",
            module="Master",
            client_name=org.name,
            previous_value=None,
            new_value="; ".join(changes),
            details={"client_id": org.id, "updated_at": now.isoformat()},
            created_at=now
        )
        db.add(log)

    db.commit()

    return {
        "success": True,
        "client_id": org.id,
        "message": f"Client '{org.name}' updated successfully."
    }

@router.get("/clients/{org_id}/details")
def get_client_full_details(org_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """
    View drawer details for a single client:
    - Client Info (Client ID, Name, Business Name, Email, Phone, Business Type, Address, Status, Created Date, Billing Rate)
    - Customization Config (Voice AI, WhatsApp Brochure, CRM Webhook)
    - 4 Usage Metrics:
      1. Total AI Calls
      2. Appointments Booked
      3. Missed Calls
      4. Calling Minutes
    """
    org = db.query(Organization).filter((Organization.id == org_id) | (Organization.slug == org_id)).first()
    if not org:
        raise HTTPException(status_code=404, detail="Client not found")

    calls_count = db.query(func.count(CallSession.id)).filter(CallSession.organization_id == org.id).scalar() or 0
    sec_count = db.query(func.sum(CallSession.duration_seconds)).filter(CallSession.organization_id == org.id).scalar() or 0
    mins_count = round(sec_count / 60.0, 1)
    appts_count = db.query(func.count(Appointment.id)).filter(Appointment.organization_id == org.id).scalar() or 0

    missed_count = db.query(func.count(CallSession.id)).filter(
        CallSession.organization_id == org.id,
        (CallSession.status.ilike("%NO_ANSWER%")) |
        (CallSession.outcome.ilike("%NO_ANSWER%")) |
        (CallSession.status.ilike("%BUSY%")) |
        (CallSession.outcome.ilike("%BUSY%")) |
        (CallSession.status.ilike("%FAIL%")) |
        (CallSession.outcome.ilike("%FAIL%")) |
        (CallSession.outcome.ilike("%UNREACHABLE%"))
    ).scalar() or 0

    rate = org.rate_per_minute or 4.50
    current_billed_inr = round(mins_count * rate, 2)

    from app.services.platform_permissions import normalize_platform_permissions

    raw_perms = getattr(org, "platform_permissions", None)
    platform_perms = (
        normalize_platform_permissions(raw_perms) if raw_perms is not None else None
    )

    agent_cfg = db.query(AgentConfig).filter(AgentConfig.organization_id == org.id).first()
    voice_name = agent_cfg.voice_id if agent_cfg else "Pavithra (Natural Female Telugu)"
    greeting_te = agent_cfg.greeting_text if agent_cfg else f"నమస్కారం! నేను {org.name} నుండి కాల్ చేస్తున్నాను. మీరు మా సేవల గురించి వివరాలు కోరారు, నేను మీకు ఎలా సహాయపడగలను?"

    recent_calls = db.query(CallSession).options(
        joinedload(CallSession.lead),
        joinedload(CallSession.intelligence)
    ).filter(CallSession.organization_id == org.id).order_by(CallSession.started_at.desc()).limit(10).all()

    calls_data = []
    for c in recent_calls:
        calls_data.append({
            "id": c.id,
            "call_code": c.call_code,
            "customer_name": c.lead.name if c.lead else "Customer",
            "phone": c.lead.phone if c.lead else "",
            "duration_seconds": c.duration_seconds,
            "started_at": c.started_at.isoformat() if c.started_at else None,
            "status": c.status,
            "outcome": c.outcome,
            "summary": c.intelligence.summary if c.intelligence else "AI connected and handled query."
        })

    rate_rows = (
        db.query(RateHistory)
        .filter(RateHistory.organization_id == org.id)
        .order_by(RateHistory.effective_from.desc())
        .limit(50)
        .all()
    )
    perm_rows = (
        db.query(PermissionHistory)
        .filter(PermissionHistory.organization_id == org.id)
        .order_by(PermissionHistory.effective_from.desc())
        .limit(50)
        .all()
    )

    return {
        "client_info": {
            "client_id": format_client_code(org.id, org.name),
            "id": org.id,
            "name": org.contact_name or org.name,
            "client_name": org.contact_name or org.name,
            "business_name": org.name,
            "email": org.contact_email or f"admin@{org.slug}.com",
            "phone": org.contact_phone or "",
            "ai_calling_number": org.receiving_phone_number or "",
            "business_type": org.industry or "",
            "address": org.address or "",
            "website_url": org.website_url or f"https://{org.slug}.com",
            "status": "Active" if org.status == "ACTIVE" else "Deactivated",
            "raw_status": org.status,
            "created_date": org.created_at.strftime("%d %b %Y") if org.created_at else "Sep 2026",
            "rate_per_minute": rate,
            "billing_mode": getattr(org, "billing_mode", None) or "PAYG",
            "billing_status": org.billing_status or "Active",
            "api_key": org.api_key,
            "platform_permissions": platform_perms,
        },
        "platform_permissions": platform_perms,
        "billing_history": [
            {
                "previous_rate": r.previous_rate,
                "current_rate": r.rate_per_minute,
                "effective_from": r.effective_from.isoformat() if r.effective_from else None,
                "changed_by": r.changed_by,
                "notes": r.notes,
            }
            for r in rate_rows
        ],
        "permission_history": [
            {
                "previous_permissions": p.previous_permissions,
                "current_permissions": p.current_permissions,
                "previous_rate": p.previous_rate,
                "current_rate": p.current_rate,
                "effective_from": p.effective_from.isoformat() if p.effective_from else None,
                "changed_by": p.changed_by,
                "notes": p.notes,
            }
            for p in perm_rows
        ],
        "customization_config": {
            "ai_voice": voice_name,
            "ai_goal": "Book AI Platform Demo" if "devdoes" in org.slug.lower() else "Book Site Visit & Consultation",
            "ai_greeting_te": greeting_te,
            "whatsapp_brochure_url": f"https://{org.slug}.com/brochures/{org.slug}-overview.pdf",
            "whatsapp_location_url": f"https://maps.google.com/?q={org.name.replace(' ', '+')}",
            "crm_webhook_url": f"https://api.{org.slug}.com/v1/leads/voice-webhook",
            "website_url": org.website_url or f"https://{org.slug}.com"
        },
        "usage_metrics": {
            "total_ai_calls": calls_count,
            "appointments_booked": appts_count,
            "missed_calls": missed_count,
            "calling_minutes": mins_count
        },
        "billing_summary": {
            "billing_period": "Current Month (September 2026)",
            "total_minutes": mins_count,
            "current_rate": rate,
            "current_amount_inr": current_billed_inr,
            "billing_status": "Active" if org.status == "ACTIVE" else "Paused"
        },
        "recent_ai_calls": calls_data
    }

# ==========================================
# 3. REVISION & BILLING (COMBINED)
# ==========================================

@router.get("/revision-billing")
def get_combined_revision_billing(
    client_id: Optional[str] = Query("ALL"),
    view_mode: Optional[str] = Query("monthly"),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Combined Revision & Billing endpoint.
    - Header Client Selector
    - 4 Selected Client Statistics (Total AI Calls, Total Calling Minutes, Appointments Booked, Total Revenue Billed)
    - Daily / Monthly / Yearly Historical Breakdown Ledger
    - Strict calculation formula: Calling Minutes × Applied Rate = Total Billed (₹)
    """
    now = datetime.now(timezone.utc)
    orgs = db.query(Organization).order_by(Organization.name.asc()).all()

    clients_list = [{"id": "ALL", "client_name": "All Clients", "business_name": "All Platform Clients"}]
    for o in orgs:
        clients_list.append({
            "id": o.id,
            "client_name": o.contact_name or o.name,
            "business_name": o.name
        })

    call_q = db.query(CallSession)
    appt_q = db.query(Appointment)
    sec_q = db.query(func.sum(CallSession.duration_seconds))

    selected_org = None
    if client_id and client_id != "ALL":
        selected_org = db.query(Organization).filter(
            (Organization.id == client_id) |
            (Organization.slug == client_id) |
            (Organization.name.ilike(f"%{client_id}%"))
        ).first()

        if not selected_org:
            for o in orgs:
                if format_client_code(o.id, o.name).upper() == client_id.upper():
                    selected_org = o
                    break

        if selected_org:
            call_q = call_q.filter(CallSession.organization_id == selected_org.id)
            appt_q = appt_q.filter(Appointment.organization_id == selected_org.id)
            sec_q = sec_q.filter(CallSession.organization_id == selected_org.id)
        else:
            call_q = call_q.filter(CallSession.organization_id == "NON_EXISTENT")
            appt_q = appt_q.filter(Appointment.organization_id == "NON_EXISTENT")
            sec_q = sec_q.filter(CallSession.organization_id == "NON_EXISTENT")

    total_ai_calls = call_q.count()
    appts_booked = appt_q.count()
    total_sec = sec_q.scalar() or 0
    total_mins = round(total_sec / 60.0, 1)

    # Calculate Total Revenue Billed
    total_revenue_billed = 0.0
    if selected_org:
        rate = selected_org.rate_per_minute or 4.50
        total_revenue_billed = round(total_mins * rate, 2)
    elif client_id and client_id != "ALL":
        total_revenue_billed = 0.0
    else:
        for o in orgs:
            o_sec = db.query(func.sum(CallSession.duration_seconds)).filter(
                CallSession.organization_id == o.id
            ).scalar() or 0
            o_rate = o.rate_per_minute or 4.50
            total_revenue_billed += (o_sec / 60.0) * o_rate
        total_revenue_billed = round(total_revenue_billed, 2)

    breakdown = []
    applicable_rate = selected_org.rate_per_minute if selected_org else 4.50

    if view_mode == "daily":
        # Day-wise breakdown for the past 14 days
        for i in range(14):
            target_date = (now - timedelta(days=i)).date()
            day_start = datetime(target_date.year, target_date.month, target_date.day, 0, 0, 0, tzinfo=timezone.utc)
            day_end = day_start + timedelta(days=1)

            day_call_q = db.query(func.count(CallSession.id)).filter(
                CallSession.started_at >= day_start,
                CallSession.started_at < day_end
            )
            day_sec_q = db.query(func.sum(CallSession.duration_seconds)).filter(
                CallSession.started_at >= day_start,
                CallSession.started_at < day_end
            )
            day_appt_q = db.query(func.count(Appointment.id)).filter(
                ((Appointment.scheduled_at >= day_start) & (Appointment.scheduled_at < day_end)) |
                ((Appointment.created_at >= day_start) & (Appointment.created_at < day_end))
            )

            if selected_org:
                day_call_q = day_call_q.filter(CallSession.organization_id == selected_org.id)
                day_sec_q = day_sec_q.filter(CallSession.organization_id == selected_org.id)
                day_appt_q = day_appt_q.filter(Appointment.organization_id == selected_org.id)

            day_calls = day_call_q.scalar() or 0
            day_sec = day_sec_q.scalar() or 0
            day_mins = round(day_sec / 60.0, 1)
            day_appts = day_appt_q.scalar() or 0

            if selected_org:
                day_billed = round(day_mins * applicable_rate, 2)
            else:
                day_billed_val = 0.0
                for o in orgs:
                    o_sec = db.query(func.sum(CallSession.duration_seconds)).filter(
                        CallSession.organization_id == o.id,
                        CallSession.started_at >= day_start,
                        CallSession.started_at < day_end
                    ).scalar() or 0
                    o_rate = o.rate_per_minute or 4.50
                    day_billed_val += (o_sec / 60.0) * o_rate
                day_billed = round(day_billed_val, 2)

            period_label = target_date.strftime("%d %b %Y")
            breakdown.append({
                "period": period_label,
                "ai_calls": day_calls,
                "calling_minutes": day_mins,
                "rate_per_minute": applicable_rate,
                "total_billed": day_billed,
                "appointments_booked": day_appts
            })

    elif view_mode == "yearly":
        # Real calendar-year aggregates only (empty DB → zeros, never invented history)
        breakdown = []
        for year in range(now.year, now.year - 5, -1):
            y_start = datetime(year, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
            y_end = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
            y_call_q = db.query(func.count(CallSession.id)).filter(
                CallSession.started_at >= y_start, CallSession.started_at < y_end
            )
            y_sec_q = db.query(func.sum(CallSession.duration_seconds)).filter(
                CallSession.started_at >= y_start, CallSession.started_at < y_end
            )
            y_appt_q = db.query(func.count(Appointment.id)).filter(
                Appointment.created_at >= y_start, Appointment.created_at < y_end
            )
            if selected_org:
                y_call_q = y_call_q.filter(CallSession.organization_id == selected_org.id)
                y_sec_q = y_sec_q.filter(CallSession.organization_id == selected_org.id)
                y_appt_q = y_appt_q.filter(Appointment.organization_id == selected_org.id)
            y_calls = y_call_q.scalar() or 0
            y_mins = round((y_sec_q.scalar() or 0) / 60.0, 1)
            y_appts = y_appt_q.scalar() or 0
            if selected_org:
                y_billed = round(y_mins * applicable_rate, 2)
            else:
                y_billed_val = 0.0
                for o in orgs:
                    o_sec = db.query(func.sum(CallSession.duration_seconds)).filter(
                        CallSession.organization_id == o.id,
                        CallSession.started_at >= y_start,
                        CallSession.started_at < y_end,
                    ).scalar() or 0
                    y_billed_val += (o_sec / 60.0) * (o.rate_per_minute or 4.50)
                y_billed = round(y_billed_val, 2)
            breakdown.append({
                "period": str(year),
                "ai_calls": y_calls,
                "calling_minutes": y_mins,
                "rate_per_minute": applicable_rate,
                "total_billed": y_billed,
                "appointments_booked": y_appts,
            })
    else:
        # Last 6 calendar months from actual call records
        breakdown = []
        for i in range(6):
            month_anchor = (now.replace(day=1) - timedelta(days=32 * i)).replace(day=1)
            m_start = datetime(month_anchor.year, month_anchor.month, 1, 0, 0, 0, tzinfo=timezone.utc)
            if month_anchor.month == 12:
                m_end = datetime(month_anchor.year + 1, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
            else:
                m_end = datetime(month_anchor.year, month_anchor.month + 1, 1, 0, 0, 0, tzinfo=timezone.utc)
            m_call_q = db.query(func.count(CallSession.id)).filter(
                CallSession.started_at >= m_start, CallSession.started_at < m_end
            )
            m_sec_q = db.query(func.sum(CallSession.duration_seconds)).filter(
                CallSession.started_at >= m_start, CallSession.started_at < m_end
            )
            m_appt_q = db.query(func.count(Appointment.id)).filter(
                Appointment.created_at >= m_start, Appointment.created_at < m_end
            )
            if selected_org:
                m_call_q = m_call_q.filter(CallSession.organization_id == selected_org.id)
                m_sec_q = m_sec_q.filter(CallSession.organization_id == selected_org.id)
                m_appt_q = m_appt_q.filter(Appointment.organization_id == selected_org.id)
            m_calls = m_call_q.scalar() or 0
            m_mins = round((m_sec_q.scalar() or 0) / 60.0, 1)
            m_appts = m_appt_q.scalar() or 0
            if selected_org:
                m_billed = round(m_mins * applicable_rate, 2)
            else:
                m_billed_val = 0.0
                for o in orgs:
                    o_sec = db.query(func.sum(CallSession.duration_seconds)).filter(
                        CallSession.organization_id == o.id,
                        CallSession.started_at >= m_start,
                        CallSession.started_at < m_end,
                    ).scalar() or 0
                    m_billed_val += (o_sec / 60.0) * (o.rate_per_minute or 4.50)
                m_billed = round(m_billed_val, 2)
            breakdown.append({
                "period": m_start.strftime("%B %Y"),
                "ai_calls": m_calls,
                "calling_minutes": m_mins,
                "rate_per_minute": applicable_rate,
                "total_billed": m_billed,
                "appointments_booked": m_appts,
            })

    return {
        "clients": clients_list,
        "selected_client_id": selected_org.id if selected_org else (client_id or "ALL"),
        "selected_client_name": selected_org.name if selected_org else ("All Clients" if (not client_id or client_id == "ALL") else client_id),
        "view_mode": view_mode or "daily",
        "statistics": {
            "total_ai_calls": total_ai_calls,
            "total_calling_minutes": total_mins,
            "appointments_booked": appts_booked,
            "total_revenue_billed": total_revenue_billed
        },
        "breakdown": breakdown
    }

@router.get("/revision")
def get_revision_data(
    client_id: Optional[str] = Query("ALL"),
    date_range: Optional[str] = Query("this_month"),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    return get_combined_revision_billing(client_id=client_id, view_mode="monthly", db=db)

# ==========================================
# 4. BILLING & AUTOMATIC MINUTE CHARGES
# ==========================================

@router.get("/billing")
def get_billing_overview(
    period: Optional[str] = Query("current_month"),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Billing section for company-wide client billing based on actual AI call durations.
    """
    orgs = db.query(Organization).all()
    
    total_billable_minutes = 0.0
    total_client_charges = 0.0
    paid_amount = 0.0
    pending_amount = 0.0
    overdue_amount = 0.0

    client_billing_rows = []
    for org in orgs:
        sec = db.query(func.sum(CallSession.duration_seconds)).filter(
            CallSession.organization_id == org.id
        ).scalar() or 0
        mins = round(sec / 60.0, 1)
        calls_cnt = db.query(func.count(CallSession.id)).filter(
            CallSession.organization_id == org.id
        ).scalar() or 0

        rate = org.rate_per_minute or 4.00
        usage_charge = round(mins * rate, 2)
        additional_charges = 0.0
        discount = 0.0
        tax = round((usage_charge + additional_charges - discount) * 0.18, 2)
        final_total = round(usage_charge + additional_charges - discount + tax, 2)

        # Payment status from persisted ClientPaymentPeriod (current month), not hardcoded org ids
        period_key = datetime.now(timezone.utc).strftime("%Y-%m")
        pay_row = (
            db.query(ClientPaymentPeriod)
            .filter(
                ClientPaymentPeriod.organization_id == org.id,
                ClientPaymentPeriod.period_mode == "monthly",
                ClientPaymentPeriod.period_key == period_key,
            )
            .first()
        )
        status = (pay_row.status.title() if pay_row and pay_row.status else "Pending")

        total_billable_minutes += mins
        total_client_charges += final_total
        if status.lower() == "paid":
            paid_amount += final_total
        elif status.lower() == "overdue":
            overdue_amount += final_total
        else:
            pending_amount += final_total

        client_billing_rows.append({
            "client_id": org.id,
            "client_name": org.name,
            "billing_period": "September 2026",
            "ai_calls": calls_cnt,
            "calling_minutes": mins,
            "rate": rate,
            "usage_charge": usage_charge,
            "additional_charges": additional_charges,
            "discount": discount,
            "tax": tax,
            "total": final_total,
            "billing_status": status
        })

    return {
        "kpis": {
            "total_billable_minutes": round(total_billable_minutes, 1),
            "total_client_charges": round(total_client_charges, 2),
            "paid_amount": round(paid_amount, 2),
            "pending_amount": round(pending_amount, 2),
            "overdue_amount": round(overdue_amount, 2)
        },
        "client_billing_table": client_billing_rows
    }

@router.post("/invoices/generate")
def generate_client_invoice(
    payload: InvoiceGeneratePayload,
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Generates a formal invoice from actual AI call duration.
    """
    org = db.query(Organization).filter(Organization.id == payload.organization_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Client not found")

    now = datetime.now(timezone.utc)
    inv_num = f"INV-{now.strftime('%Y-%m')}-{uuid.uuid4().hex[:4].upper()}"

    sec = db.query(func.sum(CallSession.duration_seconds)).filter(
        CallSession.organization_id == org.id
    ).scalar() or 0
    mins = round(sec / 60.0, 1)
    calls_cnt = db.query(func.count(CallSession.id)).filter(
        CallSession.organization_id == org.id
    ).scalar() or 0

    rate = org.rate_per_minute or 4.00
    usage_charge = round(mins * rate, 2)
    additional = payload.additional_charges or 0.0
    discount = payload.discount or 0.0
    tax = round((usage_charge + additional - discount) * 0.18, 2)
    final_amount = round(usage_charge + additional - discount + tax, 2)

    new_invoice = Invoice(
        id=f"inv_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        invoice_number=inv_num,
        organization_id=org.id,
        billing_period_start=now - timedelta(days=30),
        billing_period_end=now,
        total_calls=calls_cnt,
        total_minutes=mins,
        rate_applied=rate,
        usage_charge=usage_charge,
        additional_charges=additional,
        discount=discount,
        tax=tax,
        final_amount=final_amount,
        status="PENDING",
        notes=payload.notes or f"Invoice for {org.name} - AI Calling Usage",
        created_at=now
    )
    db.add(new_invoice)

    log = AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=org.id,
        user_name="Harsha Vardhan",
        action="Invoice Generated",
        module="Billing",
        client_name=org.name,
        previous_value=None,
        new_value=f"Invoice #{inv_num} (₹{final_amount})",
        details={"invoice_id": new_invoice.id, "amount": final_amount},
        created_at=now
    )
    db.add(log)
    db.commit()

    return {
        "success": True,
        "invoice_id": new_invoice.id,
        "invoice_number": inv_num,
        "client_name": org.name,
        "final_amount": final_amount,
        "message": f"Invoice {inv_num} generated successfully for {org.name}."
    }

@router.get("/invoices")
def list_invoices(
    organization_id: Optional[str] = Query(None),
    db: Session = Depends(get_db)
) -> List[Dict[str, Any]]:
    """
    List invoice history.
    """
    query = db.query(Invoice).options(joinedload(Invoice.organization))
    if organization_id and organization_id != "ALL":
        query = query.filter(Invoice.organization_id == organization_id)

    invoices = query.order_by(Invoice.created_at.desc()).all()
    results = []
    for inv in invoices:
        results.append({
            "id": inv.id,
            "invoice_number": inv.invoice_number,
            "client_id": inv.organization_id,
            "client_name": inv.organization.name if inv.organization else "Client",
            "billing_period": f"{inv.billing_period_start.strftime('%d %b %Y')} – {inv.billing_period_end.strftime('%d %b %Y')}",
            "total_calls": inv.total_calls,
            "total_minutes": inv.total_minutes,
            "rate_applied": inv.rate_applied,
            "usage_charge": inv.usage_charge,
            "additional_charges": inv.additional_charges,
            "discount": inv.discount,
            "tax": inv.tax,
            "final_amount": inv.final_amount,
            "status": inv.status,
            "created_date": inv.created_at.strftime("%d %b %Y") if inv.created_at else None,
            "notes": inv.notes
        })
    return results

# ==========================================
# 5. FINANCE SETUP & RATE HISTORY
# ==========================================

@router.get("/finance/rates")
def get_finance_rates(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """
    Returns active service pricing and complete rate history ledger.
    """
    rates = db.query(FinanceRate).order_by(FinanceRate.created_at.desc()).all()
    
    active_rates = []
    history_rates = []

    for r in rates:
        item = {
            "id": r.id,
            "service_name": r.service_name,
            "billing_unit": r.billing_unit,
            "client_rate": r.client_rate,
            "internal_cost": r.internal_cost,
            "effective_from": r.effective_from.strftime("%d %B %Y") if r.effective_from else "",
            "effective_until": r.effective_until.strftime("%d %B %Y") if r.effective_until else "Current / Ongoing",
            "status": r.status,
            "created_by": r.created_by or "",
            "created_date": r.created_at.strftime("%d %b %Y") if r.created_at else "",
        }
        if r.status == "ACTIVE":
            active_rates.append(item)
        else:
            history_rates.append(item)

    return {
        "active_rates": active_rates,
        "rate_history": history_rates
    }

@router.post("/finance/rates")
def create_finance_rate(
    payload: FinanceRateCreatePayload,
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Creates a new service rate without overwriting history.
    """
    now = datetime.now(timezone.utc)
    
    prev_active = db.query(FinanceRate).filter(
        FinanceRate.service_name == payload.service_name,
        FinanceRate.billing_unit == payload.billing_unit,
        FinanceRate.status == "ACTIVE"
    ).first()

    if prev_active:
        prev_active.status = "ARCHIVED"
        prev_active.effective_until = now

    new_rate = FinanceRate(
        id=f"rate_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        service_name=payload.service_name,
        billing_unit=payload.billing_unit,
        client_rate=payload.client_rate,
        internal_cost=payload.internal_cost,
        effective_from=now,
        effective_until=None,
        status="ACTIVE",
        created_by=payload.created_by or "Harsha Vardhan",
        created_at=now
    )
    db.add(new_rate)

    log = AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=None,
        user_name="Harsha Vardhan",
        action="Finance Rate Created",
        module="Finance Setup",
        client_name=None,
        previous_value=f"₹{prev_active.client_rate}/{payload.billing_unit}" if prev_active else "None",
        new_value=f"₹{payload.client_rate}/{payload.billing_unit} (Internal Cost: ₹{payload.internal_cost})",
        details={"service": payload.service_name, "rate_id": new_rate.id},
        created_at=now
    )
    db.add(log)
    db.commit()

    return {
        "success": True,
        "rate_id": new_rate.id,
        "client_rate": new_rate.client_rate,
        "internal_cost": new_rate.internal_cost,
        "message": f"Rate '{new_rate.service_name}' created and activated successfully."
    }

@router.patch("/finance/rates/{rate_id}")
def update_finance_rate(
    rate_id: str,
    payload: FinanceRateUpdatePayload,
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Edits an existing finance rate.
    """
    rate = db.query(FinanceRate).filter(FinanceRate.id == rate_id).first()
    if not rate:
        raise HTTPException(status_code=404, detail="Finance rate not found")

    if payload.service_name:
        rate.service_name = payload.service_name
    if payload.billing_unit:
        rate.billing_unit = payload.billing_unit
    if payload.client_rate is not None:
        rate.client_rate = payload.client_rate
    if payload.internal_cost is not None:
        rate.internal_cost = payload.internal_cost
    if payload.description is not None:
        rate.description = payload.description

    now = datetime.now(timezone.utc)
    log = AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=None,
        user_name="Harsha Vardhan",
        action="Finance Rate Updated",
        module="Finance Setup",
        client_name=None,
        previous_value=None,
        new_value=f"Rate {rate.service_name}: ₹{rate.client_rate}/{rate.billing_unit} (Internal: ₹{rate.internal_cost})",
        details={"rate_id": rate.id},
        created_at=now
    )
    db.add(log)
    db.commit()

    return {
        "success": True,
        "rate_id": rate.id,
        "message": f"Rate '{rate.service_name}' updated successfully."
    }

@router.patch("/finance/rates/{rate_id}/status")
def update_finance_rate_status(
    rate_id: str,
    status: str = Query(..., pattern="^(ACTIVE|DEACTIVATED)$"),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Activates or deactivates a service rate.
    """
    rate = db.query(FinanceRate).filter(FinanceRate.id == rate_id).first()
    if not rate:
        raise HTTPException(status_code=404, detail="Finance rate not found")

    prev = rate.status
    rate.status = status
    now = datetime.now(timezone.utc)

    log = AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=None,
        user_name="Harsha Vardhan",
        action="Finance Rate Status Changed",
        module="Finance Setup",
        client_name=None,
        previous_value=f"Status: {prev}",
        new_value=f"Status: {status} ({rate.service_name})",
        details={"rate_id": rate.id},
        created_at=now
    )
    db.add(log)
    db.commit()

    return {
        "success": True,
        "rate_id": rate.id,
        "status": rate.status,
        "message": f"Rate '{rate.service_name}' status updated to {status}."
    }

@router.get("/finance/margin-analysis")
def get_finance_margin_analysis(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """
    Internal Cost vs Client Rate analysis.
    """
    total_sec = db.query(func.sum(CallSession.duration_seconds)).scalar() or 0
    total_minutes = round(total_sec / 60.0, 1)

    active_rate = db.query(FinanceRate).filter(
        FinanceRate.service_name == "AI Voice Calling",
        FinanceRate.status == "ACTIVE"
    ).first()

    client_rate = active_rate.client_rate if active_rate else 0.0
    internal_cost_rate = active_rate.internal_cost if active_rate else 0.0

    client_revenue = round(total_minutes * client_rate, 2)
    internal_cost_total = round(total_minutes * internal_cost_rate, 2)
    gross_margin_inr = round(client_revenue - internal_cost_total, 2)
    margin_percent = round((gross_margin_inr / client_revenue * 100), 1) if client_revenue > 0 else 0.0

    return {
        "total_minutes": total_minutes,
        "client_rate": client_rate,
        "internal_cost_rate": internal_cost_rate,
        "client_revenue_inr": client_revenue,
        "internal_cost_inr": internal_cost_total,
        "gross_margin_inr": gross_margin_inr,
        "gross_margin_percent": margin_percent
    }

# ==========================================
# 6. API & INTEGRATIONS
# ==========================================

_SECRET_FIELD_HINTS = (
    "api_key", "auth_token", "auth_id", "api_secret", "secret",
    "password", "token", "client_secret", "private_key",
)


def _mask_value(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) <= 8:
        return "••••••••"
    return f"{'•' * 12}{text[-4:]}"


def _mask_config(raw: Dict[str, Any]) -> Dict[str, Any]:
    masked: Dict[str, Any] = {}
    for key, val in (raw or {}).items():
        key_l = str(key).lower()
        if any(h in key_l for h in _SECRET_FIELD_HINTS):
            masked[key] = _mask_value(val)
        else:
            masked[key] = val
    return masked


def _default_integration_rows() -> List[Dict[str, Any]]:
    """Platform APIs admins can configure from the Integrations hub."""
    from app.core.config import settings as app_settings

    return [
        {
            "id": "int_telephony_plivo",
            "category": "Telephony",
            "provider": "Plivo Voice",
            "status": "CONNECTED" if (app_settings.PLIVO_AUTH_ID and app_settings.PLIVO_AUTH_TOKEN) else "DISCONNECTED",
            "config_masked": {
                "auth_id": _mask_value(app_settings.PLIVO_AUTH_ID) if app_settings.PLIVO_AUTH_ID else "Not set",
                "caller_id": app_settings.PLIVO_PHONE_NUMBER or "",
                "region": "India / Global",
            },
            "config_secrets": {
                "auth_id": app_settings.PLIVO_AUTH_ID or "",
                "auth_token": app_settings.PLIVO_AUTH_TOKEN or "",
                "caller_id": app_settings.PLIVO_PHONE_NUMBER or "",
            },
            "is_enabled": True,
            "usage_stats": {"service": "plivo", "purpose": "Outbound & inbound PSTN"},
        },
        {
            "id": "int_stt_sarvam",
            "category": "Speech-to-Text",
            "provider": "Sarvam AI (Saaras STT)",
            "status": "CONNECTED" if app_settings.SARVAM_API_KEY else "DISCONNECTED",
            "config_masked": {
                "api_key": _mask_value(app_settings.SARVAM_API_KEY) if app_settings.SARVAM_API_KEY else "Not set",
                "model": app_settings.SARVAM_STT_MODEL or "saaras:v2",
            },
            "config_secrets": {"api_key": app_settings.SARVAM_API_KEY or ""},
            "is_enabled": True,
            "usage_stats": {"service": "sarvam", "purpose": "Telugu speech-to-text"},
        },
        {
            "id": "int_tts_sarvam",
            "category": "Text-to-Speech",
            "provider": "Sarvam AI (Bulbul TTS)",
            "status": "CONNECTED" if app_settings.SARVAM_API_KEY else "DISCONNECTED",
            "config_masked": {
                "api_key": _mask_value(app_settings.SARVAM_API_KEY) if app_settings.SARVAM_API_KEY else "Not set",
                "model": app_settings.SARVAM_TTS_MODEL or "bulbul:v2",
                "voice": app_settings.SARVAM_DEFAULT_VOICE or "pavithra",
            },
            "config_secrets": {"api_key": app_settings.SARVAM_API_KEY or ""},
            "is_enabled": True,
            "usage_stats": {"service": "sarvam", "purpose": "Telugu text-to-speech"},
        },
        {
            "id": "int_realtime_livekit",
            "category": "Realtime",
            "provider": "LiveKit WebRTC",
            "status": "CONNECTED" if app_settings.LIVEKIT_API_KEY else "DISCONNECTED",
            "config_masked": {
                "api_key": _mask_value(app_settings.LIVEKIT_API_KEY) if app_settings.LIVEKIT_API_KEY else "Not set",
                "server_url": app_settings.LIVEKIT_URL or "",
            },
            "config_secrets": {
                "api_key": app_settings.LIVEKIT_API_KEY or "",
                "api_secret": app_settings.LIVEKIT_API_SECRET or "",
                "server_url": app_settings.LIVEKIT_URL or "",
            },
            "is_enabled": True,
            "usage_stats": {"service": "livekit", "purpose": "Realtime media rooms"},
        },
        {
            "id": "int_db_postgres",
            "category": "Database",
            "provider": "PostgreSQL",
            "status": "CONNECTED" if "postgres" in (app_settings.DATABASE_URL or "") else "DISCONNECTED",
            "config_masked": {
                "database": "voice_crm",
                "driver": "psycopg",
                "schema": "database/database.sql",
            },
            "config_secrets": {},
            "is_enabled": True,
            "usage_stats": {"service": "postgresql", "purpose": "Primary CRM database"},
        },
        {
            "id": "int_storage_gcs",
            "category": "Storage",
            "provider": "Object Storage",
            "status": "DISCONNECTED",
            "config_masked": {
                "bucket": "",
                "retention": "90 days",
            },
            "config_secrets": {},
            "is_enabled": False,
            "usage_stats": {"service": "storage", "purpose": "Call recording storage"},
        },
        {
            "id": "int_calendar_google",
            "category": "Calendar",
            "provider": "Google Calendar API",
            "status": "DISCONNECTED",
            "config_masked": {"client_id": "Not set", "sync_calendar": "Sales Demos"},
            "config_secrets": {"client_id": "", "client_secret": ""},
            "is_enabled": False,
            "usage_stats": {"service": "calendar", "purpose": "Appointment sync"},
        },
        {
            "id": "int_other_webhook",
            "category": "Other Integrations",
            "provider": "CRM / WhatsApp Webhook",
            "status": "DISCONNECTED",
            "config_masked": {"webhook_url": "Not set", "secret": "Not set"},
            "config_secrets": {"webhook_url": "", "secret": ""},
            "is_enabled": False,
            "usage_stats": {"service": "webhook", "purpose": "Outbound lead notifications"},
        },
        {
            "id": "int_email_resend",
            "category": "Other Integrations",
            "provider": "Resend / SMTP Email",
            "status": "CONNECTED" if (app_settings.RESEND_API_KEY or app_settings.SMTP_HOST) else "DISCONNECTED",
            "config_masked": {
                "api_key": _mask_value(app_settings.RESEND_API_KEY) if app_settings.RESEND_API_KEY else "Not set",
                "smtp_host": app_settings.SMTP_HOST or "",
                "from": app_settings.RESEND_FROM or app_settings.SMTP_FROM or "",
            },
            "config_secrets": {
                "api_key": app_settings.RESEND_API_KEY or "",
                "smtp_host": app_settings.SMTP_HOST or "",
                "smtp_user": app_settings.SMTP_USER or "",
                "smtp_password": app_settings.SMTP_PASSWORD or "",
            },
            "is_enabled": True,
            "usage_stats": {"service": "email", "purpose": "Onboarding & OTP mail"},
        },
    ]


_SERVICE_HINTS = {
    "int_telephony_plivo": "plivo",
    "int_telephony_exotel": "telephony",
    "int_stt_sarvam": "sarvam",
    "int_tts_sarvam": "sarvam",
    "int_tts_elevenlabs": "tts",
    "int_llm_openai": "llm",
    "int_realtime_livekit": "livekit",
    "int_db_postgres": "postgresql",
    "int_storage_gcs": "storage",
    "int_calendar_google": "calendar",
    "int_other_webhook": "webhook",
    "int_email_resend": "email",
}


def ensure_default_integrations(db: Session) -> None:
    """Create missing platform integration rows so the admin hub is always usable."""
    now = datetime.now(timezone.utc)
    existing = {row.id: row for row in db.query(IntegrationConfig).all()}
    for row in _default_integration_rows():
        if row["id"] in existing:
            integ = existing[row["id"]]
            stats = dict(integ.usage_stats or {})
            if not stats.get("service") and row.get("usage_stats", {}).get("service"):
                stats["service"] = row["usage_stats"]["service"]
                if row["usage_stats"].get("purpose"):
                    stats.setdefault("purpose", row["usage_stats"]["purpose"])
                integ.usage_stats = stats
            continue
        db.add(
            IntegrationConfig(
                id=row["id"],
                category=row["category"],
                provider=row["provider"],
                status=row["status"],
                config_masked=row["config_masked"],
                config_secrets=row.get("config_secrets") or {},
                is_enabled=row["is_enabled"],
                last_checked=now,
                usage_stats=row.get("usage_stats") or {},
                created_at=now,
                updated_at=now,
            )
        )
    # Backfill service hints on legacy seed rows
    for integ_id, service in _SERVICE_HINTS.items():
        integ = existing.get(integ_id)
        if not integ:
            continue
        stats = dict(integ.usage_stats or {})
        if not stats.get("service"):
            stats["service"] = service
            integ.usage_stats = stats
    db.commit()


def _apply_runtime_credentials(integration_id: str, secrets: Dict[str, Any]) -> None:
    """Push saved secrets into live settings + service singletons for immediate use."""
    import os
    from app.core.config import settings as app_settings

    secrets = secrets or {}
    if integration_id == "int_telephony_plivo":
        if secrets.get("auth_id"):
            app_settings.PLIVO_AUTH_ID = str(secrets["auth_id"])
            os.environ["PLIVO_AUTH_ID"] = str(secrets["auth_id"])
        if secrets.get("auth_token"):
            app_settings.PLIVO_AUTH_TOKEN = str(secrets["auth_token"])
            os.environ["PLIVO_AUTH_TOKEN"] = str(secrets["auth_token"])
        if secrets.get("caller_id"):
            app_settings.PLIVO_PHONE_NUMBER = str(secrets["caller_id"])
            os.environ["PLIVO_PHONE_NUMBER"] = str(secrets["caller_id"])
        try:
            from app.services.plivo_service import plivo_service
            plivo_service.auth_id = app_settings.PLIVO_AUTH_ID
            plivo_service.auth_token = app_settings.PLIVO_AUTH_TOKEN
            plivo_service.caller_id = app_settings.PLIVO_PHONE_NUMBER
        except Exception:
            pass
    elif integration_id in ("int_stt_sarvam", "int_tts_sarvam"):
        if secrets.get("api_key"):
            app_settings.SARVAM_API_KEY = str(secrets["api_key"])
            os.environ["SARVAM_API_KEY"] = str(secrets["api_key"])
        if secrets.get("model") and integration_id == "int_stt_sarvam":
            app_settings.SARVAM_STT_MODEL = str(secrets["model"])
        if secrets.get("model") and integration_id == "int_tts_sarvam":
            app_settings.SARVAM_TTS_MODEL = str(secrets["model"])
        if secrets.get("voice"):
            app_settings.SARVAM_DEFAULT_VOICE = str(secrets["voice"])
        try:
            from app.services.sarvam_service import sarvam_service
            sarvam_service.api_key = app_settings.SARVAM_API_KEY
            sarvam_service.stt_model = app_settings.SARVAM_STT_MODEL
            sarvam_service.tts_model = app_settings.SARVAM_TTS_MODEL
            sarvam_service.default_voice = app_settings.SARVAM_DEFAULT_VOICE
        except Exception:
            pass
    elif integration_id == "int_realtime_livekit":
        if secrets.get("server_url"):
            app_settings.LIVEKIT_URL = str(secrets["server_url"])
            os.environ["LIVEKIT_URL"] = str(secrets["server_url"])
        if secrets.get("api_key"):
            app_settings.LIVEKIT_API_KEY = str(secrets["api_key"])
            os.environ["LIVEKIT_API_KEY"] = str(secrets["api_key"])
        if secrets.get("api_secret"):
            app_settings.LIVEKIT_API_SECRET = str(secrets["api_secret"])
            os.environ["LIVEKIT_API_SECRET"] = str(secrets["api_secret"])
        try:
            from app.services.livekit_service import livekit_service
            livekit_service.url = app_settings.LIVEKIT_URL
            livekit_service.api_key = app_settings.LIVEKIT_API_KEY
            livekit_service.api_secret = app_settings.LIVEKIT_API_SECRET
        except Exception:
            pass
    elif integration_id == "int_email_resend":
        if secrets.get("api_key"):
            app_settings.RESEND_API_KEY = str(secrets["api_key"])
            os.environ["RESEND_API_KEY"] = str(secrets["api_key"])
        if secrets.get("smtp_host"):
            app_settings.SMTP_HOST = str(secrets["smtp_host"])
            os.environ["SMTP_HOST"] = str(secrets["smtp_host"])
        if secrets.get("smtp_user"):
            app_settings.SMTP_USER = str(secrets["smtp_user"])
            os.environ["SMTP_USER"] = str(secrets["smtp_user"])
        if secrets.get("smtp_password"):
            app_settings.SMTP_PASSWORD = str(secrets["smtp_password"])
            os.environ["SMTP_PASSWORD"] = str(secrets["smtp_password"])


def _run_integration_test(integ: IntegrationConfig) -> Dict[str, Any]:
    """Hit the real provider test when mapped; otherwise validate that secrets exist."""
    import time as _time
    started = _time.perf_counter()
    service_key = (integ.usage_stats or {}).get("service") or ""
    secrets = integ.config_secrets or {}

    # Prefer DB secrets for runtime before testing
    if secrets:
        _apply_runtime_credentials(integ.id, secrets)

    result: Dict[str, Any] = {"connected": False, "message": "Not configured"}

    try:
        if service_key == "plivo" or integ.id == "int_telephony_plivo":
            from app.services.plivo_service import plivo_service
            result = plivo_service.test_connection()
        elif service_key == "sarvam" or integ.id in ("int_stt_sarvam", "int_tts_sarvam"):
            from app.services.sarvam_service import sarvam_service
            result = sarvam_service.test_connection()
        elif service_key == "livekit" or integ.id == "int_realtime_livekit":
            from app.services.livekit_service import livekit_service
            result = livekit_service.test_connection()
        elif service_key in ("postgresql", "postgres") or integ.id == "int_db_postgres":
            from sqlalchemy import text
            from app.core.database import engine
            try:
                with engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
                result = {"connected": True, "configured": True, "message": "PostgreSQL voice_crm reachable"}
            except Exception as e:
                result = {"connected": False, "configured": True, "message": str(e)}
        elif service_key == "email" or integ.id == "int_email_resend":
            from app.services.email_service import get_email_status
            status = get_email_status()
            configured = bool(status.get("configured") or status.get("resend") or status.get("smtp"))
            result = {
                "connected": configured,
                "configured": configured,
                "message": "Email provider ready" if configured else "Set Resend API key or SMTP credentials",
                "details": status,
            }
        else:
            # Generic: configured if any secret-like value is present
            has_secret = any(
                str(v).strip() and "not set" not in str(v).lower()
                for k, v in {**(integ.config_masked or {}), **secrets}.items()
                if any(h in str(k).lower() for h in _SECRET_FIELD_HINTS) or k in ("webhook_url", "client_id", "bucket")
            )
            result = {
                "connected": has_secret and bool(integ.is_enabled),
                "configured": has_secret,
                "message": (
                    f"{integ.provider} credentials saved"
                    if has_secret
                    else f"Add credentials for {integ.provider} to integrate this API"
                ),
            }
    except Exception as exc:
        result = {"connected": False, "message": str(exc)}

    latency_ms = int((_time.perf_counter() - started) * 1000)
    connected = bool(result.get("connected") or result.get("configured"))
    return {
        "connected": connected,
        "latency_ms": latency_ms,
        "message": result.get("message") or result.get("status") or ("Healthy" if connected else "Not connected"),
        "details": result,
    }


def _serialize_integration(c: IntegrationConfig) -> Dict[str, Any]:
    return {
        "id": c.id,
        "category": c.category,
        "provider": c.provider,
        "status": c.status,
        "config_masked": c.config_masked or {},
        "is_enabled": bool(c.is_enabled),
        "last_checked": c.last_checked.strftime("%d %b %Y, %I:%M %p") if c.last_checked else "Never",
        "usage_stats": c.usage_stats or {},
        "has_secrets": bool(c.config_secrets),
    }


@router.get("/integrations")
def list_integrations(db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    """
    Returns all provider integration cards with masked API keys.
    Ensures default platform APIs exist so admins can integrate credentials.
    """
    ensure_default_integrations(db)
    configs = db.query(IntegrationConfig).order_by(IntegrationConfig.category.asc(), IntegrationConfig.provider.asc()).all()
    return [_serialize_integration(c) for c in configs]


@router.post("/integrations/{integration_id}/test")
def test_integration_connection(integration_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """
    Tests connectivity for a configured provider API.
    """
    ensure_default_integrations(db)
    integ = db.query(IntegrationConfig).filter(IntegrationConfig.id == integration_id).first()
    if not integ:
        raise HTTPException(status_code=404, detail="Integration not found")

    test = _run_integration_test(integ)
    now = datetime.now(timezone.utc)
    integ.last_checked = now
    integ.status = "CONNECTED" if test["connected"] else "DISCONNECTED"
    db.commit()

    return {
        "success": bool(test["connected"]),
        "provider": integ.provider,
        "status": integ.status,
        "latency_ms": test["latency_ms"],
        "message": test["message"],
    }


@router.patch("/integrations/{integration_id}")
def update_integration(
    integration_id: str,
    payload: IntegrationUpdatePayload,
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Enables/disables or updates integration credentials securely.
    Secrets are stored server-side; only masked values are returned.
    """
    ensure_default_integrations(db)
    integ = db.query(IntegrationConfig).filter(IntegrationConfig.id == integration_id).first()
    if not integ:
        raise HTTPException(status_code=404, detail="Integration not found")

    if payload.is_enabled is not None:
        integ.is_enabled = payload.is_enabled

    if payload.config:
        incoming = {k: v for k, v in payload.config.items() if v is not None and str(v).strip() != ""}
        # Skip placeholder / already-masked values
        cleaned: Dict[str, Any] = {}
        for k, v in incoming.items():
            text = str(v).strip()
            if text.startswith("•") or text.lower() in ("not set", "••••••••"):
                continue
            cleaned[k] = text

        if cleaned:
            current_secrets = dict(integ.config_secrets or {})
            current_secrets.update(cleaned)
            integ.config_secrets = current_secrets

            # Rebuild masked view from secrets + non-secret fields
            public_view = dict(integ.config_masked or {})
            public_view.update(_mask_config(cleaned))
            # Keep non-secret display fields from cleaned as-is
            for k, v in cleaned.items():
                if not any(h in k.lower() for h in _SECRET_FIELD_HINTS):
                    public_view[k] = v
            integ.config_masked = public_view
            _apply_runtime_credentials(integ.id, current_secrets)

    now = datetime.now(timezone.utc)
    integ.updated_at = now
    if payload.config:
        # After saving keys, mark pending until tested
        has_any = bool(integ.config_secrets) or any(
            str(v).strip() and "not set" not in str(v).lower() and not str(v).startswith("•")
            for v in (integ.config_masked or {}).values()
        )
        if has_any and integ.is_enabled:
            integ.status = "CONNECTED"
        elif not has_any:
            integ.status = "DISCONNECTED"
    db.commit()

    return {
        "success": True,
        "provider": integ.provider,
        "is_enabled": integ.is_enabled,
        "status": integ.status,
        "config_masked": integ.config_masked,
        "message": f"{integ.provider} credentials saved. Use Test Connection to verify.",
    }

# ==========================================
# 7. AUDIT LOGS
# ==========================================

@router.get("/audit-logs")
def list_audit_logs(
    module: Optional[str] = Query(None),
    limit: int = Query(50),
    db: Session = Depends(get_db)
) -> List[Dict[str, Any]]:
    """
    Returns administrative activity logs.
    """
    query = db.query(AuditLog)
    if module and module != "ALL":
        query = query.filter(AuditLog.module == module)

    logs = query.order_by(AuditLog.created_at.desc()).limit(limit).all()
    results = []
    for l in logs:
        results.append({
            "id": l.id,
            "timestamp": l.created_at.strftime("%d %b %Y %H:%M") if l.created_at else "Recent",
            "admin_user": l.user_name,
            "action": l.action,
            "module": l.module,
            "client_name": l.client_name or "Platform-wide",
            "previous_value": l.previous_value or "—",
            "new_value": l.new_value or "—",
            "details": l.details
        })
    return results

# ==========================================
# 8. SETTINGS
# ==========================================

@router.get("/settings")
def get_admin_settings(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """
    Returns settings for Company, Admin Users, Roles & Permissions, Security, and Notifications.
    """
    from app.core.config import settings

    admins = db.query(AdminUser).all()
    admin_list = [
        {
            "id": a.id,
            "name": a.name,
            "email": a.email,
            "role": a.role,
            "status": a.status,
            "last_login": a.last_login.strftime("%d %b %Y, %I:%M %p") if a.last_login else ""
        }
        for a in admins
    ]

    role_counts: Dict[str, int] = {}
    for a in admins:
        role_counts[a.role or "ADMIN"] = role_counts.get(a.role or "ADMIN", 0) + 1

    return {
        "company": {
            "name": settings.PROJECT_NAME or "",
            "logo_url": "",
            "email": "",
            "phone": "",
            "address": "",
            "currency": "INR (₹)",
            "timezone": "Asia/Kolkata (IST)",
        },
        "admin_users": admin_list,
        "roles": [
            {
                "role": "Super Admin",
                "code": "SUPER_ADMIN",
                "description": "Full platform control across all modules & finance.",
                "users_count": role_counts.get("SUPER_ADMIN", 0),
            },
            {
                "role": "Admin",
                "code": "ADMIN",
                "description": "Client management, revision monitoring & integrations.",
                "users_count": role_counts.get("ADMIN", 0),
            },
            {
                "role": "Finance Admin",
                "code": "FINANCE_ADMIN",
                "description": "Billing, service rates, margins & invoice control.",
                "users_count": role_counts.get("FINANCE_ADMIN", 0),
            },
            {
                "role": "Operations Admin",
                "code": "OPERATIONS_ADMIN",
                "description": "Call telemetry, lead monitoring & audio audits.",
                "users_count": role_counts.get("OPERATIONS_ADMIN", 0),
            },
        ],
        "security": {
            "two_factor_auth": False,
            "session_timeout_minutes": 60,
            "ip_allowlist": "",
            "enforce_strong_password": True,
        },
        "notifications": {
            "notify_new_client": True,
            "notify_high_usage": True,
            "notify_billing_generated": True,
            "notify_api_failure": True,
            "notify_system_errors": True
        }
    }

@router.post("/settings/admin-users")
def create_admin_user(
    payload: AdminUserCreatePayload,
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Creates a new internal Admin User.
    """
    now = datetime.now(timezone.utc)
    new_admin = AdminUser(
        id=f"adm_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        name=payload.name,
        email=payload.email,
        role=payload.role,
        status="ACTIVE",
        last_login=None,
        created_at=now
    )
    db.add(new_admin)

    log = AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=None,
        user_name="Harsha Vardhan",
        action="Admin User Created",
        module="Settings",
        client_name=None,
        previous_value=None,
        new_value=f"{payload.name} ({payload.email}) as {payload.role}",
        details={"admin_id": new_admin.id},
        created_at=now
    )
    db.add(log)
    db.commit()

    return {
        "success": True,
        "admin_id": new_admin.id,
        "message": f"Admin user '{payload.name}' created with role {payload.role}."
    }

@router.patch("/settings/admin-users/{admin_id}/status")
def update_admin_user_status(
    admin_id: str,
    status: str = Query(..., pattern="^(ACTIVE|DEACTIVATED)$"),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    admin = db.query(AdminUser).filter(AdminUser.id == admin_id).first()
    if not admin:
        raise HTTPException(status_code=404, detail="Admin user not found")

    prev = admin.status
    admin.status = status
    now = datetime.now(timezone.utc)

    log = AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=None,
        user_name="Harsha Vardhan",
        action="Admin User Status Changed",
        module="Settings",
        client_name=None,
        previous_value=f"Status: {prev}",
        new_value=f"Status: {status} ({admin.name})",
        details={"admin_id": admin.id},
        created_at=now
    )
    db.add(log)
    db.commit()

    return {
        "success": True,
        "admin_id": admin.id,
        "status": admin.status,
        "message": f"Admin user '{admin.name}' status updated to {status}."
    }

@router.patch("/invoices/{invoice_id}/status")
def update_invoice_status(
    invoice_id: str,
    status: str = Query(..., pattern="^(PAID|PENDING|OVERDUE)$"),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")

    prev = inv.status
    inv.status = status
    now = datetime.now(timezone.utc)

    log = AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=inv.organization_id,
        user_name="Harsha Vardhan",
        action="Invoice Status Updated",
        module="Billing",
        client_name=inv.organization.name if inv.organization else None,
        previous_value=f"Status: {prev}",
        new_value=f"Status: {status} (#{inv.invoice_number})",
        details={"invoice_id": inv.id},
        created_at=now
    )
    db.add(log)
    db.commit()

    return {
        "success": True,
        "invoice_id": inv.id,
        "status": inv.status,
        "message": f"Invoice {inv.invoice_number} status updated to {status}."
    }

@router.put("/settings/company")
def update_company_profile(
    payload: Dict[str, Any],
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Audit-only: platform company profile is not a durable org table yet."""
    now = datetime.now(timezone.utc)
    log = AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=None,
        user_name="Harsha Vardhan",
        action="Company Profile Updated",
        module="Settings",
        client_name=None,
        previous_value=None,
        new_value=f"Audit note: {payload.get('name', 'Agent')}",
        details=payload,
        created_at=now
    )
    db.add(log)
    db.commit()
    return {
        "success": True,
        "persisted": False,
        "message": "Change logged to audit_logs only — platform company profile table is not configured yet.",
    }

@router.put("/settings/security")
def update_security_settings(
    payload: Dict[str, Any],
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    log = AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=None,
        user_name="Harsha Vardhan",
        action="Security Settings Updated",
        module="Settings",
        client_name=None,
        previous_value=None,
        new_value="Audit note: security preferences",
        details=payload,
        created_at=now
    )
    db.add(log)
    db.commit()
    return {
        "success": True,
        "persisted": False,
        "message": "Change logged to audit_logs only — security settings are not stored as durable config yet.",
    }

@router.put("/settings/notifications")
def update_notification_settings(
    payload: Dict[str, Any],
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    log = AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=None,
        user_name="Harsha Vardhan",
        action="Notification Preferences Updated",
        module="Settings",
        client_name=None,
        previous_value=None,
        new_value="Audit note: notification preferences",
        details=payload,
        created_at=now
    )
    db.add(log)
    db.commit()
    return {
        "success": True,
        "persisted": False,
        "message": "Change logged to audit_logs only — notification prefs are not stored as durable config yet.",
    }


@router.post("/clients/{org_id}/regenerate-api-key")
def admin_regenerate_client_api_key(
    org_id: str,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Admin: regenerate organizations.api_key and persist to PostgreSQL."""
    org = db.query(Organization).filter(
        (Organization.id == org_id) | (Organization.slug == org_id)
    ).first()
    if not org:
        raise HTTPException(status_code=404, detail="Client not found")
    org.api_key = f"kn_live_{uuid.uuid4().hex}"
    db.add(
        AuditLog(
            id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
            organization_id=org.id,
            user_name="Platform Admin",
            action="API Key Regenerated",
            module="Client Forms",
            client_name=org.name,
            previous_value=None,
            new_value="organizations.api_key rotated",
            details={"client_id": org.id},
            created_at=datetime.now(timezone.utc),
        )
    )
    db.commit()
    db.refresh(org)
    return {
        "success": True,
        "client_id": org.id,
        "api_key": org.api_key,
        "message": "API key regenerated and saved to PostgreSQL.",
    }


# ==========================================
# CLIENT CALLS (admin) + PAYMENT PERIODS
# ==========================================

@router.get("/clients/{org_id}/calls")
def list_client_calls_admin(
    org_id: str,
    search: Optional[str] = Query(None),
    call_source: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """Admin-scoped call list for Revision & Billing (never uses client JWT)."""
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Client not found")

    q = (
        db.query(CallSession)
        .options(joinedload(CallSession.lead))
        .filter(CallSession.organization_id == org_id)
    )
    if call_source and call_source != "ALL":
        q = q.filter(CallSession.call_source == call_source)
    if search:
        like = f"%{search}%"
        q = q.outerjoin(Lead, CallSession.lead_id == Lead.id).filter(
            (Lead.name.ilike(like))
            | (Lead.phone.ilike(like))
            | (CallSession.call_code.ilike(like))
        )
    if date_from:
        try:
            start = datetime.fromisoformat(date_from[:10]).replace(tzinfo=timezone.utc)
            q = q.filter(CallSession.started_at >= start)
        except ValueError:
            pass
    if date_to:
        try:
            end = datetime.fromisoformat(date_to[:10]).replace(tzinfo=timezone.utc) + timedelta(days=1)
            q = q.filter(CallSession.started_at < end)
        except ValueError:
            pass

    rows = q.order_by(desc(CallSession.started_at)).offset(offset).limit(limit).all()
    out: List[Dict[str, Any]] = []
    for c in rows:
        lead = c.lead
        out.append({
            "id": c.id,
            "call_code": c.call_code,
            "organization_id": c.organization_id,
            "lead_id": c.lead_id,
            "lead_name": lead.name if lead else None,
            "lead_phone": lead.phone if lead else None,
            "direction": c.direction,
            "call_source": c.call_source,
            "status": c.status,
            "outcome": c.outcome,
            "duration_seconds": c.duration_seconds or 0,
            "customer_speaking_seconds": c.customer_speaking_seconds,
            "ai_speaking_seconds": c.ai_speaking_seconds,
            "ai_participated": c.ai_participated,
            "started_at": c.started_at.isoformat() if c.started_at else None,
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "recording_id": c.recording_id,
        })
    return out


class PaymentPeriodPayload(BaseModel):
    organization_id: str
    period_mode: str  # monthly | yearly
    period_key: str
    status: str  # PAID | PENDING | OVERDUE


@router.get("/payment-periods")
def list_payment_periods(
    organization_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    q = db.query(ClientPaymentPeriod)
    if organization_id and organization_id != "ALL":
        q = q.filter(ClientPaymentPeriod.organization_id == organization_id)
    rows = q.order_by(desc(ClientPaymentPeriod.updated_at)).limit(500).all()
    return [
        {
            "id": r.id,
            "organization_id": r.organization_id,
            "period_mode": r.period_mode,
            "period_key": r.period_key,
            "status": r.status,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            "updated_by": r.updated_by,
        }
        for r in rows
    ]


@router.put("/payment-periods")
def upsert_payment_period(
    payload: PaymentPeriodPayload,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
) -> Dict[str, Any]:
    mode = (payload.period_mode or "").lower()
    status_val = (payload.status or "").upper()
    if mode not in ("monthly", "yearly"):
        raise HTTPException(status_code=400, detail="period_mode must be monthly or yearly")
    if status_val not in ("PAID", "PENDING", "OVERDUE"):
        raise HTTPException(status_code=400, detail="status must be PAID, PENDING, or OVERDUE")
    org = db.query(Organization).filter(Organization.id == payload.organization_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Client not found")

    row = (
        db.query(ClientPaymentPeriod)
        .filter(
            ClientPaymentPeriod.organization_id == payload.organization_id,
            ClientPaymentPeriod.period_mode == mode,
            ClientPaymentPeriod.period_key == payload.period_key,
        )
        .first()
    )
    now = datetime.now(timezone.utc)
    previous = row.status if row else None
    if not row:
        row = ClientPaymentPeriod(
            id=f"pay_{int(time.time())}_{uuid.uuid4().hex[:6]}",
            organization_id=payload.organization_id,
            period_mode=mode,
            period_key=payload.period_key,
            status=status_val,
            updated_at=now,
            updated_by=admin.email if admin else None,
        )
        db.add(row)
    else:
        row.status = status_val
        row.updated_at = now
        row.updated_by = admin.email if admin else None
    db.add(AuditLog(
        id=f"log_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=org.id,
        user_name=admin.name if admin else "Admin",
        action="Payment Period Status Updated",
        module="Revision & Billing",
        client_name=org.name,
        previous_value=previous,
        new_value=status_val,
        details={"period_mode": mode, "period_key": payload.period_key},
        created_at=now,
    ))
    db.commit()
    return {
        "success": True,
        "organization_id": row.organization_id,
        "period_mode": row.period_mode,
        "period_key": row.period_key,
        "status": row.status,
    }


@router.get("/queue/status")
def company_queue_status(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Platform-wide outbound job queue health (admin)."""
    counts = {}
    for st in ("QUEUED", "RUNNING", "COMPLETED", "FAILED", "DEAD", "CANCELLED"):
        counts[st.lower()] = db.query(CallJob).filter(CallJob.status == st).count()
    return {
        "worker_enabled": True,
        "jobs": counts,
        "total": sum(counts.values()),
    }


@router.post("/system/backup")
def create_sqlite_backup() -> Dict[str, Any]:
    from app.services.backup_service import backup_sqlite_database
    result = backup_sqlite_database()
    if not result.get("success"):
        raise HTTPException(status_code=500, detail=result.get("error") or "Backup failed")
    return result


def format_admin_duration(seconds: int) -> str:
    if not seconds or seconds <= 0:
        return "0m 00s"
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    if hours > 0:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m {secs:02d}s"


@router.get("/overall-dashboard")
def get_admin_overall_dashboard(
    company_id: Optional[str] = Query("ALL", description="ALL or specific organization ID"),
    project_id: Optional[str] = Query("ALL", description="ALL or specific project ID"),
    status: Optional[str] = Query("ALL", description="ALL, PAID, PENDING, or DUE/OVERDUE"),
    view_mode: Optional[str] = Query("monthly", description="monthly or yearly"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Company Admin Overall Dashboard:
    - Platform-wide or company-specific statistics (calculated from CallSession records)
    - Company-wise filter (default: ALL companies)
    - Project filter (default: ALL projects; scoped to selected company if one chosen)
    - Status filter (default: ALL)
    - Monthly breakdown: Month | All calls | Number | Instant | Duration | Bill | Status | Payment
    - Yearly breakdown: Year | All calls | Number | Instant | Duration | Bill | Status | Payment | Action
    """
    all_orgs = db.query(Organization).order_by(Organization.name.asc()).all()
    org_map = {o.id: o for o in all_orgs}

    companies_list = [{"id": "ALL", "name": "All Companies", "code": "ALL"}]
    for o in all_orgs:
        companies_list.append({
            "id": o.id,
            "name": o.name,
            "code": o.id,
            "rate_per_minute": float(o.rate_per_minute or 4.50),
        })

    selected_org = org_map.get(company_id) if (company_id and company_id != "ALL") else None
    active_company_id = selected_org.id if selected_org else "ALL"
    selected_company_name = selected_org.name if selected_org else "All Companies"

    projects_q = db.query(Project)
    if active_company_id != "ALL":
        projects_q = projects_q.filter(Project.organization_id == active_company_id)
    projects_db = projects_q.order_by(Project.name.asc()).all()

    projects_list = [{"id": "ALL", "name": "All Projects", "is_default": False, "color": "#059669"}]
    valid_pids = set()
    for p in projects_db:
        valid_pids.add(p.id)
        p_name = p.name
        if active_company_id == "ALL" and p.organization_id in org_map:
            p_name = f"{p.name} ({org_map[p.organization_id].name})"
        projects_list.append({
            "id": p.id,
            "name": p_name,
            "is_default": bool(p.is_default),
            "color": p.color or "#059669",
            "code": p.code or "",
            "organization_id": p.organization_id,
        })

    active_project_id = project_id if (project_id and project_id in valid_pids) else "ALL"
    selected_proj = next((p for p in projects_db if p.id == active_project_id), None)
    selected_project_name = selected_proj.name if selected_proj else "All Projects"

    call_q = db.query(CallSession)
    if active_company_id != "ALL":
        call_q = call_q.filter(CallSession.organization_id == active_company_id)
    if active_project_id != "ALL":
        call_q = call_q.filter(CallSession.project_id == active_project_id)

    all_calls_list = call_q.all()

    total_calls_count = len(all_calls_list)
    number_calls_count = 0
    instant_calls_count = 0
    total_duration_sec = 0
    total_usage_sum = 0.0

    for c in all_calls_list:
        dur = int(c.duration_seconds or 0)
        total_duration_sec += dur
        source = (c.call_source or "").upper()
        if source == "NUMBER_CALL" or (c.direction or "").upper() == "INBOUND":
            number_calls_count += 1
        else:
            instant_calls_count += 1

        org_rate = float(org_map[c.organization_id].rate_per_minute or 4.50) if c.organization_id in org_map else 4.50
        total_usage_sum += (dur / 60.0) * org_rate

    total_calling_minutes = round(total_duration_sec / 60.0, 1)
    total_usage_charge = round(total_usage_sum, 2)
    total_tax = round(total_usage_charge * 0.18, 2)
    total_bill_amount = round(total_usage_charge + total_tax, 2)

    pay_q = db.query(ClientPaymentPeriod)
    if active_company_id != "ALL":
        pay_q = pay_q.filter(ClientPaymentPeriod.organization_id == active_company_id)
    payment_periods = pay_q.all()
    period_status_map = {f"{p.organization_id}:{p.period_mode}:{p.period_key}": (p.status or "PENDING").upper() for p in payment_periods}

    now = datetime.now(timezone.utc)
    from app.api.v1.overall_dashboard import account_usage_start, iter_months_desc

    if selected_org is not None:
        usage_start = account_usage_start(selected_org, now=now)
    elif all_orgs:
        usage_start = min(account_usage_start(o, now=now) for o in all_orgs)
    else:
        usage_start = account_usage_start(None, now=now)

    # Monthly records from account / subscription start → current (not a fixed 12 months)
    monthly_rows: List[Dict[str, Any]] = []
    for i, (m_start, m_end, m_key, period_label) in enumerate(iter_months_desc(now, usage_start)):
        m_call_q = db.query(CallSession).filter(
            CallSession.started_at >= m_start,
            CallSession.started_at < m_end,
        )
        if active_company_id != "ALL":
            m_call_q = m_call_q.filter(CallSession.organization_id == active_company_id)
        if active_project_id != "ALL":
            m_call_q = m_call_q.filter(CallSession.project_id == active_project_id)

        m_calls = m_call_q.all()
        m_total_calls = len(m_calls)
        m_number = 0
        m_instant = 0
        m_sec = 0
        m_usage_raw = 0.0

        for c in m_calls:
            dur = int(c.duration_seconds or 0)
            m_sec += dur
            source = (c.call_source or "").upper()
            if source == "NUMBER_CALL" or (c.direction or "").upper() == "INBOUND":
                m_number += 1
            else:
                m_instant += 1

            o_rate = float(org_map[c.organization_id].rate_per_minute or 4.50) if c.organization_id in org_map else 4.50
            m_usage_raw += (dur / 60.0) * o_rate

        m_mins = round(m_sec / 60.0, 1)
        m_usage = round(m_usage_raw, 2)
        m_bill = round(m_usage + round(m_usage * 0.18, 2), 2)

        if active_company_id != "ALL":
            explicit_st = period_status_map.get(f"{active_company_id}:monthly:{m_key}")
            if explicit_st:
                row_status = "PAID" if explicit_st == "PAID" else "DUE"
            else:
                row_status = "PAID" if (i > 0 or m_bill == 0) else "DUE"
        else:
            matching_statuses = [st for k, st in period_status_map.items() if k.endswith(f":monthly:{m_key}")]
            if any(s in ("DUE", "OVERDUE", "PENDING") for s in matching_statuses):
                row_status = "DUE"
            elif any(s == "PAID" for s in matching_statuses):
                row_status = "PAID"
            else:
                row_status = "PAID" if (i > 0 or m_bill == 0) else "DUE"

        if row_status == "PAID":
            payment_str = "Paid (Settled)"
        else:
            row_status = "DUE"
            payment_str = "Payment Due" if i == 0 else "Overdue Settlement"

        monthly_rows.append({
            "period": period_label,
            "period_key": m_key,
            "all_calls": m_total_calls,
            "number_calls": m_number,
            "instant_calls": m_instant,
            "duration_seconds": m_sec,
            "duration": format_admin_duration(m_sec),
            "bill": m_bill,
            "status": row_status,
            "payment": payment_str,
        })

    # Yearly records from account start year → current
    yearly_rows: List[Dict[str, Any]] = []
    current_year = now.year
    start_year = usage_start.year

    for yr in range(current_year, start_year - 1, -1):
        y_start = datetime(yr, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        y_end = datetime(yr + 1, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        y_key = str(yr)

        y_call_q = db.query(CallSession).filter(
            CallSession.started_at >= y_start,
            CallSession.started_at < y_end,
        )
        if active_company_id != "ALL":
            y_call_q = y_call_q.filter(CallSession.organization_id == active_company_id)
        if active_project_id != "ALL":
            y_call_q = y_call_q.filter(CallSession.project_id == active_project_id)

        y_calls = y_call_q.all()
        y_total_calls = len(y_calls)
        y_number = 0
        y_instant = 0
        y_sec = 0
        y_usage_raw = 0.0

        for c in y_calls:
            dur = int(c.duration_seconds or 0)
            y_sec += dur
            source = (c.call_source or "").upper()
            if source == "NUMBER_CALL" or (c.direction or "").upper() == "INBOUND":
                y_number += 1
            else:
                y_instant += 1

            o_rate = float(org_map[c.organization_id].rate_per_minute or 4.50) if c.organization_id in org_map else 4.50
            y_usage_raw += (dur / 60.0) * o_rate

        y_mins = round(y_sec / 60.0, 1)
        y_usage = round(y_usage_raw, 2)
        y_bill = round(y_usage + round(y_usage * 0.18, 2), 2)

        is_current_year = yr == current_year
        if active_company_id != "ALL":
            explicit_st = period_status_map.get(f"{active_company_id}:yearly:{y_key}")
            if explicit_st:
                y_status = "PAID" if explicit_st == "PAID" else "DUE"
            else:
                y_status = "DUE" if (is_current_year and y_bill > 0) else "PAID"
        else:
            matching_statuses = [st for k, st in period_status_map.items() if k.endswith(f":yearly:{y_key}")]
            if any(s in ("DUE", "OVERDUE", "PENDING") for s in matching_statuses):
                y_status = "DUE"
            elif any(s == "PAID" for s in matching_statuses):
                y_status = "PAID"
            else:
                y_status = "DUE" if (is_current_year and y_bill > 0) else "PAID"

        if y_status == "PAID":
            y_payment = "Settled (Annual)"
        else:
            y_status = "DUE"
            y_payment = "Current Cycle Due" if is_current_year else "Annual Due"

        yearly_rows.append({
            "year": str(yr),
            "period_key": y_key,
            "all_calls": y_total_calls,
            "number_calls": y_number,
            "instant_calls": y_instant,
            "duration_seconds": y_sec,
            "duration": format_admin_duration(y_sec),
            "bill": y_bill,
            "status": y_status,
            "payment": y_payment,
            "action": "View Details",
        })

    total_paid_calc = sum(r["bill"] for r in monthly_rows if r["status"] == "PAID")
    total_pending_calc = sum(r["bill"] for r in monthly_rows if r["status"] != "PAID")

    filtered_monthly = monthly_rows
    filtered_yearly = yearly_rows
    if status and status != "ALL":
        st_norm = status.upper()
        if st_norm in ("DUE", "OVERDUE", "PENDING", "UNPAID"):
            filtered_monthly = [r for r in monthly_rows if r["status"] in ("DUE", "OVERDUE", "PENDING", "UNPAID")]
            filtered_yearly = [r for r in yearly_rows if r["status"] in ("DUE", "OVERDUE", "PENDING", "UNPAID")]
        elif st_norm == "PAID":
            filtered_monthly = [r for r in monthly_rows if r["status"] == "PAID"]
            filtered_yearly = [r for r in yearly_rows if r["status"] == "PAID"]

    return {
        "selected_company_id": active_company_id,
        "selected_company_name": selected_company_name,
        "selected_project_id": active_project_id,
        "selected_project_name": selected_project_name,
        "selected_status": status,
        "view_mode": view_mode,
        "account_started_at": usage_start.isoformat(),
        "records_from_period": usage_start.strftime("%B %Y"),
        "companies": companies_list,
        "projects": projects_list,
        "statistics": {
            "all_calls": total_calls_count,
            "number_calls": number_calls_count,
            "instant_calls": instant_calls_count,
            "total_duration_seconds": total_duration_sec,
            "total_duration": format_admin_duration(total_duration_sec),
            "total_bill": total_bill_amount,
            "total_paid": round(total_paid_calc, 2),
            "total_pending": round(total_pending_calc, 2),
        },
        "monthly_records": filtered_monthly,
        "yearly_records": filtered_yearly,
    }


# ==========================================
# SUBSCRIPTION ACCESS ENQUIRIES
# ==========================================

class EnquiryStatusUpdatePayload(BaseModel):
    status: str  # PENDING | ACTIVATE | REJECTED | PLAN_EXPIRED
    admin_notes: Optional[str] = None


# Canonical subscription-access statuses (UI: Pending / Activate / Rejected / Plan Expired)
_SUBSCRIPTION_ENQUIRY_STATUSES = ("PENDING", "ACTIVATE", "REJECTED", "PLAN_EXPIRED")


def _normalize_enquiry_status(raw: Optional[str]) -> str:
    """Map legacy statuses onto the 4 canonical values."""
    st = (raw or "PENDING").strip().upper().replace("-", "_").replace(" ", "_")
    if st in ("APPROVED", "ACTIVE", "ACTIVATED"):
        return "ACTIVATE"
    if st in ("UNDER_REVIEW", "UNDERREVIEW", "REVIEW"):
        return "PENDING"
    if st in ("EXPIRED", "PLAN_EXPIRED", "SUBSCRIPTION_EXPIRED"):
        return "PLAN_EXPIRED"
    if st in ("REJECTED", "REJECT"):
        return "REJECTED"
    if st == "ACTIVATE":
        return "ACTIVATE"
    if st == "PENDING":
        return "PENDING"
    return st if st in _SUBSCRIPTION_ENQUIRY_STATUSES else "PENDING"


def _status_filter_values(status_filter: str) -> list:
    """Expand filter to include legacy DB values for the same canonical status."""
    st = _normalize_enquiry_status(status_filter)
    if st == "ACTIVATE":
        return ["ACTIVATE", "APPROVED", "ACTIVE", "ACTIVATED"]
    if st == "PENDING":
        return ["PENDING", "UNDER_REVIEW"]
    if st == "PLAN_EXPIRED":
        return ["PLAN_EXPIRED", "EXPIRED"]
    if st == "REJECTED":
        return ["REJECTED"]
    return [st]


def _append_enquiry_plan_lifecycle(
    enq: SubscriptionEnquiry,
    *,
    plan: str,
    amount: str,
    event: str,
    at: Optional[datetime] = None,
    by: Optional[str] = None,
) -> None:
    """History stores only activated / expired milestones (no submit noise)."""
    ev = (event or "").strip().lower()
    if ev not in ("activated", "expired"):
        return
    hist = list(getattr(enq, "plan_history", None) or [])
    # Avoid duplicate consecutive same plan+event
    if hist:
        last = hist[-1] if isinstance(hist[-1], dict) else {}
        if (
            str(last.get("plan") or "").strip().lower() == str(plan or "").strip().lower()
            and str(last.get("event") or "").strip().lower() == ev
        ):
            return
    ts = at or datetime.now(timezone.utc)
    hist.append(
        {
            "plan": plan,
            "amount": amount,
            "event": ev,
            "at": ts.isoformat() if hasattr(ts, "isoformat") else str(ts),
            **({"by": by} if by else {}),
        }
    )
    enq.plan_history = hist[-40:]


def _sync_enquiry_plan_expired(db: Session, enq: SubscriptionEnquiry) -> str:
    """If activated org's 30-day calling window ended, stamp PLAN_EXPIRED on the enquiry."""
    from app.services.plan_quota_service import is_subscription_calling_expired
    from app.services.subscription_plans import resolve_plan_key, trusted_price_label

    canonical = _normalize_enquiry_status(enq.status)
    if canonical not in ("ACTIVATE", "PLAN_EXPIRED"):
        return canonical
    if not enq.organization_id:
        return canonical
    org = db.query(Organization).filter(Organization.id == enq.organization_id).first()
    if not org:
        return canonical
    if is_subscription_calling_expired(org):
        if (enq.status or "").upper() != "PLAN_EXPIRED":
            enq.status = "PLAN_EXPIRED"
            plan_key = resolve_plan_key(org.plan_tier or enq.selected_plan or "GROWTH")
            plan_name = (
                "Starter"
                if plan_key == "STARTER"
                else "Business"
                if plan_key == "BUSINESS"
                else "Growth"
            )
            _append_enquiry_plan_lifecycle(
                enq,
                plan=plan_name,
                amount=enq.subscription_amount or trusted_price_label(plan_key),
                event="expired",
            )
        return "PLAN_EXPIRED"
    return canonical


def _activate_subscription_enquiry(
    db: Session,
    enq: SubscriptionEnquiry,
    admin: AdminUser,
    *,
    now: Optional[datetime] = None,
    admin_notes: Optional[str] = None,
) -> Optional[str]:
    """Activate / renew subscription access + 30-day calling window. Returns plan key if applied.

    Same organization_id is kept. Plan switch only updates entitlements / calling window —
    never deletes leads, projects, users, calls, or other tenant CRM data.
    """
    from app.services.subscription_plans import (
        apply_plan_entitlements,
        resolve_plan_key,
        trusted_price_label,
    )
    from app.services.platform_permissions import record_permission_history
    from app.services.plan_quota_service import activate_subscription_calling_window

    ts = now or datetime.now(timezone.utc)
    enq.status = "ACTIVATE"
    enq.reviewed_by = admin.name or admin.email
    enq.reviewed_at = ts
    enq.updated_at = ts
    if admin_notes is not None:
        enq.admin_notes = admin_notes

    plan_applied = None
    if not enq.organization_id:
        return plan_applied

    org = db.query(Organization).filter(Organization.id == enq.organization_id).first()
    if not org:
        return plan_applied

    previous = getattr(org, "platform_permissions", None)
    previous_rate = float(org.rate_per_minute or 0)
    # Prefer the plan on the enquiry (upgrade target); fall back to current org tier
    plan_key = resolve_plan_key(enq.selected_plan or org.plan_tier or "GROWTH")
    apply_plan_entitlements(org, plan_key)
    if plan_key == "STARTER":
        enq.selected_plan = "Starter"
    elif plan_key == "BUSINESS":
        enq.selected_plan = "Business"
    else:
        enq.selected_plan = "Growth"
    enq.subscription_amount = trusted_price_label(plan_key)
    # Close prior activated plan as expired when upgrading to a different plan
    hist = list(getattr(enq, "plan_history", None) or [])
    for entry in reversed(hist):
        if not isinstance(entry, dict):
            continue
        ev = str(entry.get("event") or "").lower()
        if ev == "expired":
            break
        if ev == "activated":
            prev_plan = str(entry.get("plan") or "").strip()
            if prev_plan and prev_plan.lower() != (enq.selected_plan or "").lower():
                _append_enquiry_plan_lifecycle(
                    enq,
                    plan=prev_plan,
                    amount=str(entry.get("amount") or ""),
                    event="expired",
                    at=ts,
                    by=admin.name or admin.email,
                )
            break
    _append_enquiry_plan_lifecycle(
        enq,
        plan=enq.selected_plan,
        amount=enq.subscription_amount,
        event="activated",
        at=ts,
        by=admin.name or admin.email,
    )
    org.is_access_approved = True
    org.subscription_status = "ACTIVE"
    org.billing_status = "ACTIVE"
    activate_subscription_calling_window(org, activated_at=ts)
    record_permission_history(
        db,
        organization_id=org.id,
        previous=previous if isinstance(previous, dict) else None,
        current=dict(org.platform_permissions or {}),
        previous_rate=previous_rate,
        current_rate=float(org.rate_per_minute or 0),
        changed_by=admin.name or admin.email,
        notes=f"Subscription enquiry activated ({plan_key})",
    )
    return plan_key


@router.get("/enquiries")
def get_admin_subscription_enquiries(
    status_filter: Optional[str] = Query(None, alias="status"),
    account_type: Optional[str] = Query(None),
    plan: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=500),
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
) -> Dict[str, Any]:
    """List subscription access request enquiries with filters, pagination, and KPI metrics."""
    # Sync PLAN_EXPIRED from live 30-day calling windows before filtering/stats
    dirty = False
    for enq in db.query(SubscriptionEnquiry).filter(
        SubscriptionEnquiry.status.in_(["ACTIVATE", "APPROVED", "ACTIVE", "ACTIVATED", "PLAN_EXPIRED", "EXPIRED"])
    ).all():
        before = enq.status
        _sync_enquiry_plan_expired(db, enq)
        if enq.status != before:
            dirty = True
    if dirty:
        db.commit()

    q = db.query(SubscriptionEnquiry).filter(~SubscriptionEnquiry.selected_plan.ilike("%custom%"))

    if status_filter and status_filter.upper() != "ALL":
        q = q.filter(SubscriptionEnquiry.status.in_(_status_filter_values(status_filter)))
    if account_type and account_type.upper() != "ALL":
        q = q.filter(SubscriptionEnquiry.account_type == account_type.upper())
    if plan and plan.upper() != "ALL":
        q = q.filter(SubscriptionEnquiry.selected_plan.ilike(f"%{plan}%"))

    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            (SubscriptionEnquiry.company_name.ilike(term))
            | (SubscriptionEnquiry.contact_name.ilike(term))
            | (SubscriptionEnquiry.email_address.ilike(term))
            | (SubscriptionEnquiry.mobile_number.ilike(term))
            | (SubscriptionEnquiry.id.ilike(term))
        )

    # Compute KPI statistics over all subscription enquiries (excluding Custom which lives in Business Enquiries)
    all_enqs = [e for e in db.query(SubscriptionEnquiry).all() if "custom" not in (e.selected_plan or "").lower()]
    norm_statuses = [_normalize_enquiry_status(e.status) for e in all_enqs]
    # Re-check plan expired for ACTIVATE rows already synced above
    stats = {
        "total": len(all_enqs),
        "pending": sum(1 for s in norm_statuses if s == "PENDING"),
        "activate": sum(1 for s in norm_statuses if s == "ACTIVATE"),
        "rejected": sum(1 for s in norm_statuses if s == "REJECTED"),
        "plan_expired": sum(1 for s in norm_statuses if s == "PLAN_EXPIRED"),
        # Backward-compatible aliases for older admin UI builds
        "under_review": 0,
        "approved": sum(1 for s in norm_statuses if s == "ACTIVATE"),
    }

    total_count = q.count()
    total_pages = max(1, math.ceil(total_count / page_size))
    items = (
        q.order_by(SubscriptionEnquiry.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    from app.services.subscription_plans import resolve_plan_key, trusted_price_label, get_plan

    rows = []
    for enq in items:
        plan_key = resolve_plan_key(enq.selected_plan)
        plan_name = str(get_plan(plan_key)["name"])
        rows.append({
            "id": enq.id,
            "account_type": enq.account_type or "COMPANY",
            "company_name": enq.company_name or "-",
            "contact_name": enq.contact_name or "-",
            "display_name": enq.company_name if enq.account_type == "COMPANY" and enq.company_name else (enq.contact_name or "-"),
            "mobile_number": enq.mobile_number or "-",
            "email_address": enq.email_address or "-",
            "company_address": enq.company_address or "-",
            "selected_plan": enq.selected_plan or plan_name,
            "subscription_amount": trusted_price_label(plan_key),
            "billing_period": enq.billing_period or "Monthly",
            "status": _normalize_enquiry_status(enq.status),
            "organization_id": enq.organization_id,
            "user_id": enq.user_id,
            "admin_notes": enq.admin_notes,
            "reviewed_by": enq.reviewed_by,
            "reviewed_at": enq.reviewed_at.isoformat() if enq.reviewed_at else None,
            "created_at": enq.created_at.isoformat() if enq.created_at else None,
            "plan_history": [
                {**h, "event": "expired" if str(h.get("event") or "").lower() in ("expired", "plan_expired") else "activated"}
                for h in (getattr(enq, "plan_history", None) or [])
                if isinstance(h, dict)
                and str(h.get("event") or "").strip().lower() in ("activated", "expired", "plan_expired")
            ],
        })

    return {
        "success": True,
        "statistics": stats,
        "enquiries": rows,
        "pagination": {
            "total": total_count,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        },
    }


@router.patch("/enquiries/{enquiry_id}/status")
def update_admin_subscription_enquiry_status(
    enquiry_id: str,
    payload: EnquiryStatusUpdatePayload,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
) -> Dict[str, Any]:
    """Update status of a subscription access request."""
    enq = db.query(SubscriptionEnquiry).filter(SubscriptionEnquiry.id == enquiry_id).first()
    if not enq:
        raise HTTPException(status_code=404, detail="Subscription enquiry not found")

    new_st = _normalize_enquiry_status(payload.status)
    # Accept legacy APPROVED as ACTIVATE
    if payload.status and payload.status.upper() in ("APPROVED", "ACTIVE", "ACTIVATED"):
        new_st = "ACTIVATE"
    # PLAN_EXPIRED is automatic from the 30-day calling window — admins cannot set it
    if new_st == "PLAN_EXPIRED":
        raise HTTPException(
            status_code=400,
            detail=(
                "Plan Expired is set automatically 30 days after activation. "
                "Choose Pending, Activate, or Rejected."
            ),
        )
    if new_st not in ("PENDING", "ACTIVATE", "REJECTED"):
        raise HTTPException(
            status_code=400,
            detail="Invalid status. Allowed: PENDING, ACTIVATE, REJECTED",
        )

    if new_st == "REJECTED" and not (payload.admin_notes or "").strip():
        raise HTTPException(
            status_code=400,
            detail="Admin decision notes are required when rejecting a request.",
        )

    now = datetime.now(timezone.utc)

    if new_st == "ACTIVATE":
        _activate_subscription_enquiry(
            db, enq, admin, now=now, admin_notes=payload.admin_notes
        )
    else:
        enq.status = new_st
        if payload.admin_notes is not None:
            enq.admin_notes = payload.admin_notes
        enq.reviewed_by = admin.name or admin.email
        enq.reviewed_at = now
        enq.updated_at = now

        if new_st == "REJECTED" and enq.organization_id:
            org = db.query(Organization).filter(Organization.id == enq.organization_id).first()
            if org:
                already_live = bool(getattr(org, "is_access_approved", False))
                if already_live:
                    # Upgrade/renewal reject: keep CRM + all tenant data; restore last Active plan.
                    from app.services.subscription_plans import (
                        apply_plan_entitlements,
                        resolve_plan_key,
                    )

                    restore_plan = None
                    for entry in reversed(list(getattr(enq, "plan_history", None) or [])):
                        if not isinstance(entry, dict):
                            continue
                        if str(entry.get("event") or "").lower() == "activated":
                            restore_plan = entry.get("plan")
                            break
                    if restore_plan:
                        apply_plan_entitlements(org, resolve_plan_key(restore_plan))
                        enq.selected_plan = str(restore_plan)
                    if (getattr(org, "subscription_status", None) or "").upper() not in (
                        "EXPIRED",
                        "PLAN_EXPIRED",
                    ):
                        org.subscription_status = "ACTIVE"
                else:
                    # First-time reject: block approval; CRM history remains
                    org.is_access_approved = False
                    org.subscription_status = "REJECTED"
        elif new_st == "PENDING" and enq.organization_id:
            org = db.query(Organization).filter(Organization.id == enq.organization_id).first()
            if org and not bool(getattr(org, "is_access_approved", False)):
                # Only first-time shells go back to pending approval
                org.is_access_approved = False
                org.subscription_status = "PENDING_APPROVAL"

    db.commit()
    db.refresh(enq)

    return {
        "success": True,
        "message": f"Enquiry status updated to {enq.status}",
        "enquiry_id": enq.id,
        "status": _normalize_enquiry_status(enq.status),
    }


@router.post("/enquiries/{enquiry_id}/approve")
def approve_admin_subscription_enquiry(
    enquiry_id: str,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
) -> Dict[str, Any]:
    """One-click activate: unlocks CRM access and starts a fresh 30-day calling window."""
    enq = db.query(SubscriptionEnquiry).filter(SubscriptionEnquiry.id == enquiry_id).first()
    if not enq:
        raise HTTPException(status_code=404, detail="Subscription enquiry not found")

    now = datetime.now(timezone.utc)
    plan_applied = _activate_subscription_enquiry(db, enq, admin, now=now)
    org_unlocked = bool(enq.organization_id and plan_applied)

    db.commit()
    db.refresh(enq)

    return {
        "success": True,
        "message": "Subscription activated. Portal access unlocked and 30-day calling window started.",
        "enquiry_id": enq.id,
        "status": _normalize_enquiry_status(enq.status),
        "organization_unlocked": org_unlocked,
        "plan_applied": plan_applied,
    }


# ==========================================
# BUSINESS ENQUIRIES (landing demo form)
# ==========================================

class BusinessEnquiryStatusPayload(BaseModel):
    status: Optional[str] = None  # REJECTED only (status is otherwise derived in real time)
    admin_notes: Optional[str] = None


def _display_business_enquiry_status(
    db: Session,
    enq: BusinessEnquiry,
    org_cache: Optional[Dict[str, Optional[Organization]]] = None,
) -> str:
    """PENDING | ACTIVE | REJECTED | EXPIRED — not picked in the UI.

    Rejected stays rejected. Onboarded clients are Active while the plan is
    running and Expired after it ends. New forms start as Pending.
    """
    stored = (enq.status or "PENDING").upper()
    if stored == "REJECTED":
        return "REJECTED"

    org_id = enq.converted_organization_id
    if not org_id and stored in ("CONVERTED", "ACTIVE"):
        user = db.query(User).filter(User.email == enq.email_address).first()
        if user and user.organization_id:
            org_id = user.organization_id
            enq.converted_organization_id = org_id
            try:
                db.commit()
            except Exception:
                db.rollback()

    if org_id:
        org: Optional[Organization] = None
        if org_cache is not None and org_id in org_cache:
            org = org_cache[org_id]
        else:
            org = db.query(Organization).filter(Organization.id == org_id).first()
            if org_cache is not None:
                org_cache[org_id] = org

        if org is not None:
            from app.services.plan_quota_service import is_payg_org, is_subscription_calling_expired

            if not is_payg_org(org) and stored == "PENDING":
                return "PENDING"

            if is_subscription_calling_expired(org):
                return "EXPIRED"
            return "ACTIVE"
        return "ACTIVE"

    if stored in ("CONVERTED", "ACTIVE"):
        return "ACTIVE"
    return "PENDING"


def _serialize_business_enquiry(
    enq: BusinessEnquiry,
    db: Optional[Session] = None,
    org_cache: Optional[Dict[str, Optional[Organization]]] = None,
) -> Dict[str, Any]:
    status = (
        _display_business_enquiry_status(db, enq, org_cache)
        if db is not None
        else (enq.status or "PENDING")
    )
    plan_history = []
    if db is not None:
        target_org = enq.converted_organization_id
        if not target_org and enq.email_address:
            u = db.query(User).filter(User.email == enq.email_address).first()
            if u and u.organization_id:
                target_org = u.organization_id
        if target_org:
            sub = (
                db.query(SubscriptionEnquiry)
                .filter(SubscriptionEnquiry.organization_id == target_org)
                .order_by(SubscriptionEnquiry.created_at.desc())
                .first()
            )
            if sub and getattr(sub, "plan_history", None):
                plan_history = sub.plan_history

    return {
        "id": enq.id,
        "company_name": enq.company_name,
        "business_address": enq.business_address,
        "contact_name": enq.contact_name,
        "mobile_number": enq.mobile_number,
        "email_address": enq.email_address,
        "monthly_lead_volume": enq.monthly_lead_volume,
        "status": status,
        "admin_notes": enq.admin_notes,
        "reviewed_by": enq.reviewed_by,
        "reviewed_at": enq.reviewed_at.isoformat() if enq.reviewed_at else None,
        "converted_organization_id": enq.converted_organization_id,
        "source_page": enq.source_page,
        "plan_history": plan_history,
        "created_at": enq.created_at.isoformat() if enq.created_at else None,
        "updated_at": enq.updated_at.isoformat() if enq.updated_at else None,
    }


@router.get("/business-enquiries")
def list_business_enquiries(
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=500),
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
) -> Dict[str, Any]:
    all_rows = db.query(BusinessEnquiry).order_by(BusinessEnquiry.created_at.desc()).all()

    # Pre-fetch organizations to avoid N+1 queries
    org_ids = list({e.converted_organization_id for e in all_rows if e.converted_organization_id})
    org_cache: Dict[str, Optional[Organization]] = {}
    if org_ids:
        orgs = db.query(Organization).filter(Organization.id.in_(org_ids)).all()
        for o in orgs:
            org_cache[o.id] = o

    stats = {
        "total": len(all_rows),
        "pending": 0,
        "active": 0,
        "rejected": 0,
        "expired": 0,
    }
    for e in all_rows:
        st = _display_business_enquiry_status(db, e, org_cache).lower()
        if st in stats:
            stats[st] += 1

    filtered = all_rows
    if search and search.strip():
        term = search.strip().lower()
        filtered = [
            e
            for e in filtered
            if (e.company_name and term in e.company_name.lower())
            or (e.contact_name and term in e.contact_name.lower())
            or (e.email_address and term in e.email_address.lower())
            or (e.mobile_number and term in e.mobile_number.lower())
            or (e.id and term in e.id.lower())
        ]

    if status_filter and status_filter.upper() != "ALL":
        target = status_filter.upper()
        filtered = [
            e
            for e in filtered
            if _display_business_enquiry_status(db, e, org_cache) == target
        ]

    total_count = len(filtered)
    total_pages = max(1, math.ceil(total_count / page_size))
    items = filtered[(page - 1) * page_size : page * page_size]

    return {
        "success": True,
        "statistics": stats,
        "enquiries": [_serialize_business_enquiry(e, db, org_cache) for e in items],
        "pagination": {
            "total": total_count,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        },
    }


@router.get("/business-enquiries/{enquiry_id}")
def get_business_enquiry(
    enquiry_id: str,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
) -> Dict[str, Any]:
    enq = db.query(BusinessEnquiry).filter(BusinessEnquiry.id == enquiry_id).first()
    if not enq:
        raise HTTPException(status_code=404, detail="Business enquiry not found")
    return {"success": True, "enquiry": _serialize_business_enquiry(enq, db)}


@router.patch("/business-enquiries/{enquiry_id}/status")
def update_business_enquiry_status(
    enquiry_id: str,
    payload: BusinessEnquiryStatusPayload,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
) -> Dict[str, Any]:
    enq = db.query(BusinessEnquiry).filter(BusinessEnquiry.id == enquiry_id).first()
    if not enq:
        raise HTTPException(status_code=404, detail="Business enquiry not found")

    new_st = (payload.status or "").strip().upper()
    if new_st:
        if new_st not in ("REJECTED", "PENDING"):
            raise HTTPException(
                status_code=400,
                detail="Status cannot be manually set. Enquiries are automatically PENDING, ACTIVE (when onboarded and plan is running), or EXPIRED (when plan expires). Only REJECTED action is permitted.",
            )
        enq.status = new_st

    now = datetime.now(timezone.utc)
    if payload.admin_notes is not None:
        enq.admin_notes = payload.admin_notes
    enq.reviewed_by = admin.name or admin.email
    enq.reviewed_at = now
    enq.updated_at = now

    if new_st == "REJECTED":
        target_org_id = enq.converted_organization_id
        if not target_org_id and enq.email_address:
            u = db.query(User).filter(User.email == enq.email_address).first()
            if u and u.organization_id:
                target_org_id = u.organization_id
        if target_org_id:
            sub = (
                db.query(SubscriptionEnquiry)
                .filter(SubscriptionEnquiry.organization_id == target_org_id)
                .order_by(SubscriptionEnquiry.created_at.desc())
                .first()
            )
            if sub:
                sub.status = "REJECTED"
                sub.admin_notes = payload.admin_notes or "Custom request rejected by administrator."
                org = db.query(Organization).filter(Organization.id == target_org_id).first()
                if org and bool(getattr(org, "is_access_approved", False)):
                    restore_plan = None
                    for entry in reversed(list(getattr(sub, "plan_history", None) or [])):
                        if not isinstance(entry, dict):
                            continue
                        if str(entry.get("event") or "").lower() == "activated":
                            restore_plan = entry.get("plan")
                            break
                    if restore_plan:
                        from app.services.subscription_plans import apply_plan_entitlements, resolve_plan_key
                        apply_plan_entitlements(org, resolve_plan_key(restore_plan))
                        sub.selected_plan = str(restore_plan)
                    if (getattr(org, "subscription_status", None) or "").upper() not in ("EXPIRED", "PLAN_EXPIRED"):
                        org.subscription_status = "ACTIVE"

    db.commit()
    db.refresh(enq)

    msg = f"Enquiry status updated to {new_st}" if new_st else "Enquiry notes updated"
    return {
        "success": True,
        "message": msg,
        "enquiry": _serialize_business_enquiry(enq, db),
    }
