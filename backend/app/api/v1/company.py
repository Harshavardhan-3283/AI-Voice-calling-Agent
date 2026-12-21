import re
import uuid
import time
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, field_validator
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, desc
import logging

from app.core.database import get_db
from app.core.deps import get_current_admin
from app.services.duration_utils import call_talk_seconds
from app.services.plan_quota_service import total_duration_seconds
from app.services.project_service import scope_calls_to_projects

logger = logging.getLogger(__name__)
from app.models.models import (
    Organization, CallSession, Appointment, Lead, FinanceRate, Invoice, IntegrationConfig, AdminUser, AuditLog,
    AgentConfig, User, ClientPaymentPeriod, RateHistory, PermissionHistory, Project,
    SubscriptionEnquiry,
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
    total_duration_sec = total_duration_seconds(db)
    total_calling_minutes = round(float(total_duration_sec) / 60.0, 1)

    current_billing_inr = 0.0
    for org in client_orgs:
        if not is_payg_org(org):
            continue
        org_sec = total_duration_seconds(db, org.id)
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

        if start_time:
            call_q = call_q.filter(CallSession.started_at >= start_time)
            appt_q = appt_q.filter(Appointment.created_at >= start_time)

        calls_count = call_q.count()
        appts_count = appt_q.count()
        sec_count = total_duration_seconds(db, org.id, start=start_time)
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
        assert_phase1_raw_permissions,
        normalize_platform_permissions,
        record_permission_history,
        record_rate_history,
        validate_platform_permissions,
    )
    from app.services.project_service import ensure_default_project

    if (payload.source_enquiry_id or "").strip():
        raise HTTPException(
            status_code=400,
            detail="Creating clients from enquiries is removed in Phase 1. Use manual client creation.",
        )

    assert_phase1_raw_permissions(payload.platform_permissions)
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
        industry=(payload.business_type or "").strip() or None,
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



@router.patch("/clients/{org_id}/status")
def update_client_account_status(
    org_id: str,
    request: Request,
    status: str = Query(..., pattern="^(ACTIVE|DEACTIVATED)$"),
    db: Session = Depends(get_db),
    current_admin: AdminUser = Depends(get_current_admin),
) -> Dict[str, Any]:
    """
    Deactivates or Activates client account without deleting historical data.
    """
    from app.api.websocket import notify_ws_revocation
    from app.services.audit_service import log_audit_event
    from app.services.auth_service import revoke_subject_sessions

    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Client account not found")

    prev_status = org.status
    org.status = status
    now = datetime.now(timezone.utc)

    if status == "DEACTIVATED":
        org_users = db.query(User).filter(User.organization_id == org.id).all()
        for u in org_users:
            u.token_version = (getattr(u, "token_version", 1) or 1) + 1
            revoke_subject_sessions(db, subject_type="user", subject_id=u.id)

    log_audit_event(
        db,
        action="Client Deactivated" if status == "DEACTIVATED" else "Client Activated",
        module="Master",
        organization_id=org.id,
        user_id=current_admin.id,
        user_name=current_admin.name,
        client_name=org.name,
        resource_id=org.id,
        request=request,
        previous_value=f"Status: {prev_status}",
        new_value=f"Status: {status}",
        details={"client_id": org.id, "changed_at": now.isoformat()},
        auto_commit=False,
    )
    db.commit()

    if status == "DEACTIVATED":
        notify_ws_revocation(organization_id=org.id, reason="Organization deactivated")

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
    request: Request,
    db: Session = Depends(get_db),
    current_admin: AdminUser = Depends(get_current_admin),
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
    if payload.business_type is not None and payload.business_type.strip():
        org.industry = payload.business_type.strip()
    from app.services.platform_permissions import (
        apply_permissions_to_org,
        assert_phase1_raw_permissions,
        normalize_platform_permissions,
        record_permission_history,
        record_rate_history,
        validate_platform_permissions,
    )
    from app.services.subscription_plans import assert_payg_plan_only

    if payload.plan_tier is not None and str(payload.plan_tier).strip():
        assert_payg_plan_only(payload.plan_tier)
    if (payload.whatsapp_brochure_url or "").strip() or (payload.whatsapp_location_url or "").strip():
        raise HTTPException(
            status_code=400,
            detail="WhatsApp settings are removed in Phase 1.",
        )
    if payload.platform_permissions is not None:
        assert_phase1_raw_permissions(payload.platform_permissions)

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
        from app.services.audit_service import log_audit_event

        log_audit_event(
            db,
            action="Client Edited",
            module="Master",
            organization_id=org.id,
            user_id=current_admin.id,
            user_name=current_admin.name,
            client_name=org.name,
            resource_id=org.id,
            request=request,
            new_value="; ".join(changes),
            details={"client_id": org.id, "updated_at": now.isoformat()},
            auto_commit=False,
        )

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
    sec_count = total_duration_seconds(db, org.id)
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
            "ai_goal": "Book Site Visit & Consultation",
            "ai_greeting_te": greeting_te,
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

@router.get("/billing")
def get_billing_overview(
    period: Optional[str] = Query("current_month"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Billing overview from stored calls, rates, and payment periods."""
    now = datetime.now(timezone.utc)
    month_start = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    rows = []
    total_minutes = 0.0
    total_charges = 0.0
    paid_amount = 0.0
    pending_amount = 0.0
    overdue_amount = 0.0
    period_key = now.strftime("%Y-%m")
    for org in db.query(Organization).order_by(Organization.name.asc()).all():
        call_q = db.query(CallSession).filter(CallSession.organization_id == org.id)
        if period != "all":
            call_q = call_q.filter(CallSession.started_at >= month_start)
        calls = call_q.all()
        seconds = sum(int(c.duration_seconds or 0) for c in calls)
        minutes = round(seconds / 60.0, 2)
        rate = float(org.rate_per_minute or 4.5)
        usage = round(minutes * rate, 2)
        payment = (
            db.query(ClientPaymentPeriod)
            .filter(
                ClientPaymentPeriod.organization_id == org.id,
                ClientPaymentPeriod.period_key == period_key,
            )
            .first()
        )
        status = (payment.status if payment else "PENDING").upper()
        label = {"PAID": "Paid", "PENDING": "Pending", "OVERDUE": "Overdue"}.get(status, status.title())
        if label == "Paid":
            paid_amount += usage
        elif label == "Overdue":
            overdue_amount += usage
        else:
            pending_amount += usage
        total_minutes += minutes
        total_charges += usage
        rows.append({
            "client_id": org.id,
            "client_name": org.name,
            "billing_period": period_key,
            "ai_calls": len(calls),
            "calling_minutes": minutes,
            "rate": rate,
            "usage_charge": usage,
            "additional_charges": 0.0,
            "discount": 0.0,
            "tax": 0.0,
            "total": usage,
            "billing_status": label,
        })
    return {
        "kpis": {
            "total_billable_minutes": round(total_minutes, 2),
            "total_client_charges": round(total_charges, 2),
            "paid_amount": round(paid_amount, 2),
            "pending_amount": round(pending_amount, 2),
            "overdue_amount": round(overdue_amount, 2),
        },
        "client_billing_table": rows,
    }


class InvoiceGeneratePayload(BaseModel):
    organization_id: str
    period_start: str
    period_end: str
    discount: float = 0.0
    additional_charges: float = 0.0
    notes: Optional[str] = None


@router.post("/invoices/generate")
def generate_invoice(payload: InvoiceGeneratePayload, db: Session = Depends(get_db)) -> Dict[str, Any]:
    org = db.query(Organization).filter(Organization.id == payload.organization_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Client not found")
    try:
        start = datetime.fromisoformat(payload.period_start).replace(tzinfo=timezone.utc)
        end = datetime.fromisoformat(payload.period_end).replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="period_start and period_end must be dates") from exc
    calls = (
        db.query(CallSession)
        .filter(
            CallSession.organization_id == org.id,
            CallSession.started_at >= start,
            CallSession.started_at < end + timedelta(days=1),
        )
        .all()
    )
    minutes = round(sum(int(c.duration_seconds or 0) for c in calls) / 60.0, 2)
    rate = float(org.rate_per_minute or 4.5)
    usage = round(minutes * rate, 2)
    discount = float(payload.discount or 0.0)
    extra = float(payload.additional_charges or 0.0)
    taxable = max(0.0, usage + extra - discount)
    tax = round(taxable * 0.18, 2)
    invoice = Invoice(
        invoice_number=f"INV-{int(time.time())}-{uuid.uuid4().hex[:4].upper()}",
        organization_id=org.id,
        billing_period_start=start,
        billing_period_end=end,
        total_calls=len(calls),
        total_minutes=minutes,
        rate_applied=rate,
        usage_charge=usage,
        additional_charges=extra,
        discount=discount,
        tax=tax,
        final_amount=round(taxable + tax, 2),
        status="PENDING",
        notes=payload.notes,
    )
    db.add(invoice)
    db.commit()
    db.refresh(invoice)
    return {
        "success": True,
        "invoice_number": invoice.invoice_number,
        "invoice": {
            "id": invoice.id,
            "invoice_number": invoice.invoice_number,
            "client_id": org.id,
            "final_amount": invoice.final_amount,
            "status": invoice.status,
        },
    }


@router.get("/finance/rates")
def list_finance_rates(db: Session = Depends(get_db)) -> Dict[str, Any]:
    rates = db.query(FinanceRate).order_by(FinanceRate.created_at.desc()).all()
    return {
        "active_rates": [
            {
                "id": r.id,
                "service_name": r.service_name,
                "billing_unit": r.billing_unit,
                "client_rate": r.client_rate,
                "internal_cost": r.internal_cost,
                "description": r.description,
                "effective_from": r.effective_from.isoformat() if r.effective_from else None,
                "effective_until": r.effective_until.isoformat() if r.effective_until else None,
                "status": r.status,
                "created_by": r.created_by,
            }
            for r in rates
        ]
    }


@router.get("/finance/margin-analysis")
def finance_margin_analysis(db: Session = Depends(get_db)) -> Dict[str, Any]:
    rates = db.query(FinanceRate).filter(FinanceRate.status == "ACTIVE").all()
    items = []
    for r in rates:
        margin = round(float(r.client_rate or 0) - float(r.internal_cost or 0), 2)
        items.append({
            "id": r.id,
            "service_name": r.service_name,
            "client_rate": r.client_rate,
            "internal_cost": r.internal_cost,
            "margin": margin,
        })
    return {"items": items, "count": len(items)}


@router.get("/integrations")
def list_integrations(db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    rows = db.query(IntegrationConfig).order_by(IntegrationConfig.category.asc()).all()
    return [
        {
            "id": r.id,
            "category": r.category,
            "provider": r.provider,
            "status": r.status,
            "is_enabled": r.is_enabled,
            "config_masked": r.config_masked or {},
        }
        for r in rows
    ]


@router.get("/audit-logs")
def list_audit_logs(db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    rows = db.query(AuditLog).order_by(desc(AuditLog.created_at)).limit(200).all()
    return [
        {
            "id": r.id,
            "organization_id": r.organization_id,
            "user_name": r.user_name,
            "action": r.action,
            "module": r.module,
            "client_name": r.client_name,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.get("/settings")
def get_company_settings(db: Session = Depends(get_db)) -> Dict[str, Any]:
    admins = db.query(AdminUser).order_by(AdminUser.email.asc()).all()
    return {
        "company": {"name": "Voice CRM"},
        "admin_users": [
            {"id": a.id, "name": a.name, "email": a.email, "role": a.role, "status": a.status}
            for a in admins
        ],
    }


@router.get("/revision")
def get_revision_data(
    client_id: Optional[str] = Query("ALL"),
    date_range: Optional[str] = Query("this_month"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Admin revision view. The combined billing page uses /revision-billing; this path stays available."""
    view_mode = "yearly" if date_range in ("this_year", "yearly") else "monthly"
    return get_combined_revision_billing(client_id=client_id, view_mode=view_mode, db=db)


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


# ==========================================
# CLIENT CALLS (admin) + PAYMENT PERIODS
# ==========================================

def _billing_month_status(saved: Optional[str], index: int, bill: float = 0.0) -> str:
    """Same strict resolution as the client portal overall dashboard."""
    from app.api.v1.overall_dashboard import resolve_period_status

    return resolve_period_status(saved, index, bill)


def _billing_months_for_project(db: Session, org: Organization, project: Project) -> List[Dict[str, Any]]:
    from app.api.v1.overall_dashboard import account_usage_start, iter_months_desc, _call_time, _naive_utc
    from app.services.duration_utils import format_duration_mmss

    rate = float(org.rate_per_minute or 4.50)
    now = datetime.now(timezone.utc)
    usage_start = account_usage_start(org, now=now)
    payment_periods = (
        db.query(ClientPaymentPeriod)
        .filter(
            ClientPaymentPeriod.organization_id == org.id,
            ClientPaymentPeriod.period_mode == "monthly",
        )
        .all()
    )
    period_status_map = {p.period_key: (p.status or "PENDING").upper() for p in payment_periods}
    rows: List[Dict[str, Any]] = []
    for index, (m_start, m_end, m_key, period_label) in enumerate(iter_months_desc(now, usage_start)):
        month_q = db.query(CallSession).filter(
            CallSession.organization_id == org.id,
            _call_time() >= _naive_utc(m_start),
            _call_time() < _naive_utc(m_end),
        )
        month_q = scope_calls_to_projects(month_q, db, org.id, project_id=project.id)
        calls = month_q.all()
        seconds = sum(call_talk_seconds(c) for c in calls)
        minutes = round(seconds / 60.0, 1)
        usage = round(minutes * rate, 2)
        bill = round(usage + round(usage * 0.18, 2), 2)
        status = _billing_month_status(period_status_map.get(m_key), index, bill)
        rows.append({
            "period": period_label,
            "period_key": m_key,
            "all_calls": len(calls),
            "duration_seconds": seconds,
            "duration": format_duration_mmss(seconds),
            "bill": bill,
            "status": status,
        })
    return rows


@router.get("/billing-clients")
def list_billing_clients(db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    """Client groups for Revision & Billing."""
    orgs = db.query(Organization).order_by(Organization.name.asc()).all()
    out: List[Dict[str, Any]] = []
    for org in orgs:
        project_count = db.query(Project).filter(Project.organization_id == org.id).count()
        out.append({
            "id": org.id,
            "business_name": org.name,
            "client_name": org.contact_name or org.name,
            "email": org.contact_email or "",
            "status": org.status or "ACTIVE",
            "project_count": project_count,
        })
    return out


@router.get("/clients/{org_id}/billing")
def get_client_billing_projects(org_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Projects for one client, each with monthly billing rows."""
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Client not found")
    from app.api.v1.overall_dashboard import account_usage_start

    usage_start = account_usage_start(org)
    projects = (
        db.query(Project)
        .filter(Project.organization_id == org.id)
        .order_by(Project.name.asc())
        .all()
    )
    return {
        "organization_id": org.id,
        "business_name": org.name,
        "client_name": org.contact_name or org.name,
        "records_from_period": usage_start.strftime("%B %Y"),
        "projects": [
            {
                "id": project.id,
                "name": project.name,
                "color": project.color or "#059669",
                "avatar": project.avatar or "",
                "status": project.status or "ACTIVE",
                "monthly_records": _billing_months_for_project(db, org, project),
            }
            for project in projects
        ],
    }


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
    status: str  # ONGOING | PAID | PENDING | OVERDUE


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
    if status_val not in ("ONGOING", "PAID", "PENDING", "OVERDUE"):
        raise HTTPException(status_code=400, detail="status must be ONGOING, PAID, PENDING, or OVERDUE")
    now_utc = datetime.now(timezone.utc)
    current_period_key = now_utc.strftime("%Y-%m") if mode == "monthly" else str(now_utc.year)
    if status_val == "ONGOING" and (payload.period_key or "") < current_period_key:
        raise HTTPException(
            status_code=400,
            detail="Completed past periods cannot be marked as ONGOING. Use PENDING, PAID, or OVERDUE.",
        )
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
            "avatar": p.avatar or "",
            "code": p.code or "",
            "organization_id": p.organization_id,
        })

    active_project_id = project_id if (project_id and project_id in valid_pids) else "ALL"
    selected_proj = next((p for p in projects_db if p.id == active_project_id), None)
    selected_project_name = selected_proj.name if selected_proj else "All Projects"

    call_q = db.query(CallSession)
    if active_company_id != "ALL":
        call_q = call_q.filter(CallSession.organization_id == active_company_id)
    if active_project_id != "ALL" and selected_proj is not None:
        call_q = scope_calls_to_projects(
            call_q, db, selected_proj.organization_id, project_id=active_project_id
        )

    all_calls_list = call_q.all()

    total_calls_count = len(all_calls_list)
    number_calls_count = 0
    instant_calls_count = 0
    total_duration_sec = 0
    total_usage_sum = 0.0

    for c in all_calls_list:
        dur = call_talk_seconds(c)
        total_duration_sec += dur
        source = (c.call_source or "").upper()
        if source == "NUMBER_CALL" or (c.direction or "").upper() == "INBOUND":
            number_calls_count += 1
        else:
            instant_calls_count += 1

        org_rate = float(org_map[c.organization_id].rate_per_minute or 4.50) if c.organization_id in org_map else 4.50
        total_usage_sum += (dur / 60.0) * org_rate

    total_usage_charge = round(total_usage_sum, 2)
    total_tax = round(total_usage_charge * 0.18, 2)
    total_bill_amount = round(total_usage_charge + total_tax, 2)

    pay_q = db.query(ClientPaymentPeriod)
    if active_company_id != "ALL":
        pay_q = pay_q.filter(ClientPaymentPeriod.organization_id == active_company_id)
    payment_periods = pay_q.all()
    period_status_map = {f"{p.organization_id}:{p.period_mode}:{p.period_key}": (p.status or "PENDING").upper() for p in payment_periods}

    now = datetime.now(timezone.utc)
    from app.api.v1.overall_dashboard import account_usage_start, iter_months_desc, _call_time, _naive_utc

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
            _call_time() >= _naive_utc(m_start),
            _call_time() < _naive_utc(m_end),
        )
        if active_company_id != "ALL":
            m_call_q = m_call_q.filter(CallSession.organization_id == active_company_id)
        if active_project_id != "ALL":
            m_call_q = scope_calls_to_projects(
                m_call_q, db, selected_proj.organization_id, project_id=active_project_id
            ) if selected_proj is not None else m_call_q.filter(CallSession.project_id == active_project_id)

        m_calls = m_call_q.all()
        m_total_calls = len(m_calls)
        m_number = 0
        m_instant = 0
        m_sec = 0
        m_usage_raw = 0.0

        for c in m_calls:
            dur = call_talk_seconds(c)
            m_sec += dur
            source = (c.call_source or "").upper()
            if source == "NUMBER_CALL" or (c.direction or "").upper() == "INBOUND":
                m_number += 1
            else:
                m_instant += 1

            o_rate = float(org_map[c.organization_id].rate_per_minute or 4.50) if c.organization_id in org_map else 4.50
            m_usage_raw += (dur / 60.0) * o_rate

        m_usage = round(m_usage_raw, 2)
        m_bill = round(m_usage + round(m_usage * 0.18, 2), 2)

        from app.api.v1.overall_dashboard import resolve_period_status

        if active_company_id != "ALL":
            explicit_st = period_status_map.get(f"{active_company_id}:monthly:{m_key}")
            row_status = resolve_period_status(explicit_st, i, m_bill)
        else:
            matching_statuses = [
                ("OVERDUE" if st == "DUE" else st)
                for k, st in period_status_map.items()
                if k.endswith(f":monthly:{m_key}")
            ]
            if "OVERDUE" in matching_statuses and m_bill > 0:
                row_status = "OVERDUE"
            elif "PENDING" in matching_statuses and m_bill > 0:
                row_status = "PENDING"
            else:
                row_status = resolve_period_status(None, i, m_bill)

        if row_status == "ONGOING":
            payment_str = "Ongoing Cycle"
        elif row_status == "PAID":
            payment_str = "No Dues" if m_bill <= 0 else "Paid (Settled)"
        elif row_status == "OVERDUE":
            payment_str = "Overdue Settlement"
        else:
            payment_str = "Pending Settlement"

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
            _call_time() >= _naive_utc(y_start),
            _call_time() < _naive_utc(y_end),
        )
        if active_company_id != "ALL":
            y_call_q = y_call_q.filter(CallSession.organization_id == active_company_id)
        if active_project_id != "ALL":
            y_call_q = scope_calls_to_projects(
                y_call_q, db, selected_proj.organization_id, project_id=active_project_id
            ) if selected_proj is not None else y_call_q.filter(CallSession.project_id == active_project_id)

        y_calls = y_call_q.all()
        y_total_calls = len(y_calls)
        y_number = 0
        y_instant = 0
        y_sec = 0
        y_usage_raw = 0.0

        for c in y_calls:
            dur = call_talk_seconds(c)
            y_sec += dur
            source = (c.call_source or "").upper()
            if source == "NUMBER_CALL" or (c.direction or "").upper() == "INBOUND":
                y_number += 1
            else:
                y_instant += 1

            o_rate = float(org_map[c.organization_id].rate_per_minute or 4.50) if c.organization_id in org_map else 4.50
            y_usage_raw += (dur / 60.0) * o_rate

        y_usage = round(y_usage_raw, 2)
        y_bill = round(y_usage + round(y_usage * 0.18, 2), 2)

        if active_company_id != "ALL":
            explicit_st = period_status_map.get(f"{active_company_id}:yearly:{y_key}")
            y_status = resolve_period_status(explicit_st, current_year - yr, y_bill)
        else:
            matching_statuses = [
                ("OVERDUE" if st == "DUE" else st)
                for k, st in period_status_map.items()
                if k.endswith(f":yearly:{y_key}")
            ]
            if "OVERDUE" in matching_statuses and y_bill > 0:
                y_status = "OVERDUE"
            elif "PENDING" in matching_statuses and y_bill > 0:
                y_status = "PENDING"
            else:
                y_status = resolve_period_status(None, current_year - yr, y_bill)

        if y_status == "ONGOING":
            y_payment = "Ongoing Cycle"
        elif y_status == "PAID":
            y_payment = "No Dues" if y_bill <= 0 else "Settled (Annual)"
        elif y_status == "OVERDUE":
            y_payment = "Overdue Settlement"
        else:
            y_payment = "Pending Settlement"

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
    total_pending_calc = sum(r["bill"] for r in monthly_rows if r["status"] in ("PENDING", "DUE", "OVERDUE"))

    filtered_monthly = monthly_rows
    filtered_yearly = yearly_rows
    if status and status != "ALL":
        st_norm = status.upper()
        if st_norm == "DUE":
            filtered_monthly = [r for r in monthly_rows if r["status"] in ("DUE", "OVERDUE", "PENDING", "UNPAID")]
            filtered_yearly = [r for r in yearly_rows if r["status"] in ("DUE", "OVERDUE", "PENDING", "UNPAID")]
        elif st_norm in ("OVERDUE", "PENDING", "PAID", "ONGOING"):
            filtered_monthly = [r for r in monthly_rows if r["status"] == st_norm]
            filtered_yearly = [r for r in yearly_rows if r["status"] == st_norm]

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


