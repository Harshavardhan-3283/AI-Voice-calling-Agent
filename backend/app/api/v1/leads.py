from datetime import datetime, timezone
import re
import time
import uuid
from typing import List, Optional, Dict, Any
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from app.core.database import get_db
from app.core.deps import get_current_user, get_current_user_optional, require_client_org_id
from app.models.models import Lead, CallSession, Appointment, Application, User
from app.schemas.schemas import LeadOut, LeadCreate, LeadUpdate, LeadTimelineOut, LeadTimelineEvent

router = APIRouter()

@router.get("", response_model=List[LeadOut])
def list_leads(
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    project_id: Optional[str] = Query(None, description="Project filter; ALL/empty = all projects"),
    limit: int = Query(50),
    offset: int = Query(0),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Lead).options(
        joinedload(Lead.call_sessions),
        joinedload(Lead.appointments)
    ).filter(Lead.organization_id == org_id).order_by(Lead.created_at.desc())

    from app.services.project_service import validate_project_id
    from app.services.team_service import allowed_when_unscoped

    try:
        pid = validate_project_id(db, org_id, project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found for this client")
    allowed = allowed_when_unscoped(db, current_user, pid)
    if pid:
        query = query.filter(Lead.project_id == pid)
    elif allowed is not None:
        query = query.filter(Lead.project_id.in_(allowed or ["__no_project_access__"]))

    if status and status != "ALL":
        query = query.filter(Lead.status == status)
        
    if search:
        search_pat = f"%{search}%"
        query = query.filter(
            (Lead.name.ilike(search_pat)) |
            (Lead.phone.ilike(search_pat)) |
            (Lead.company.ilike(search_pat))
        )
        
    leads = query.offset(offset).limit(limit).all()
    
    result = []
    for ld in leads:
        item = LeadOut.model_validate(ld)
        item.total_calls_count = len(ld.call_sessions)
        if ld.call_sessions:
            item.last_call_status = ld.call_sessions[0].status
            item.last_call_at = ld.call_sessions[0].started_at
        item.has_appointment = len(ld.appointments) > 0
        result.append(item)
        
    return result

@router.post("", response_model=LeadOut)
def create_lead(
    payload: LeadCreate,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    from app.services.project_service import resolve_write_project_id

    try:
        pid = resolve_write_project_id(db, org_id, payload.project_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    lead = Lead(
        organization_id=org_id,
        project_id=pid,
        name=payload.name,
        phone=payload.phone,
        email=payload.email,
        company=payload.company,
        requirement=payload.requirement,
        source=payload.source,
        status=payload.status,
        preferred_language=payload.preferred_language,
        custom_fields=payload.custom_fields
    )
    db.add(lead)
    db.commit()
    db.refresh(lead)
    
    out = LeadOut.model_validate(lead)
    out.total_calls_count = 0
    out.has_appointment = False
    return out

@router.get("/memory-by-phone")
def get_lead_memory_by_phone(
    phone: str = Query(..., description="Phone number of caller"),
    organization_id: Optional[str] = Query(None, description="Optional organization ID scope"),
    project_id: Optional[str] = Query(None, description="Optional project ID scope"),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    """Retrieve historical lead memory, previous call summaries, and extracted facts by phone number."""
    if not phone or not phone.strip():
        raise HTTPException(status_code=400, detail="Phone parameter is required")

    clean_digits = re.sub(r"\D", "", phone.strip())
    if len(clean_digits) >= 10:
        match_digits = clean_digits[-10:]
    else:
        match_digits = clean_digits

    effective_org_id = organization_id
    if not effective_org_id and current_user:
        effective_org_id = current_user.organization_id

    query = db.query(Lead).filter(
        (Lead.phone.ilike(f"%{match_digits}")) | (Lead.phone == phone.strip())
    )
    if effective_org_id and effective_org_id not in ("ALL", ""):
        query = query.filter(Lead.organization_id == effective_org_id)
    if project_id and project_id not in ("ALL", ""):
        query = query.filter(Lead.project_id == project_id)

    lead = query.order_by(Lead.created_at.desc()).first()

    if not lead:
        return {
            "found": False,
            "lead_id": None,
            "lead_name": None,
            "project_id": None,
            "industry_vertical": None,
            "last_called_at": None,
            "call_count": 0,
            "previous_summary": None,
            "extracted_data": {},
            "last_outcome": None,
            "appointment": None,
        }

    call_sessions = (
        db.query(CallSession)
        .options(joinedload(CallSession.intelligence))
        .filter(CallSession.lead_id == lead.id)
        .order_by(CallSession.created_at.desc())
        .limit(3)
        .all()
    )

    call_count = len(lead.call_sessions) if lead.call_sessions else len(call_sessions)
    last_called_at = lead.last_called_at or (call_sessions[0].started_at if call_sessions else None)

    previous_summary = None
    for cs in call_sessions:
        if cs.intelligence and cs.intelligence.summary:
            previous_summary = cs.intelligence.summary
            break
    if not previous_summary:
        previous_summary = lead.requirement

    extracted_data = {}
    if lead.extracted_data and isinstance(lead.extracted_data, dict):
        extracted_data.update(lead.extracted_data)
    elif lead.custom_fields and isinstance(lead.custom_fields, dict):
        extracted_data.update(lead.custom_fields)

    for cs in reversed(call_sessions):
        if cs.extracted_data and isinstance(cs.extracted_data, dict):
            extracted_data.update(cs.extracted_data)

    last_outcome = call_sessions[0].outcome or call_sessions[0].status if call_sessions else lead.status

    apt = (
        db.query(Appointment)
        .filter(Appointment.lead_id == lead.id)
        .order_by(Appointment.scheduled_at.desc())
        .first()
    )
    apt_data = None
    if apt:
        apt_data = {
            "id": apt.id,
            "title": apt.title,
            "scheduled_at": apt.scheduled_at.isoformat() if apt.scheduled_at else None,
            "status": apt.status,
            "appointment_type": getattr(apt, "appointment_type", None) or "SITE_VISIT",
            "notes": apt.notes,
        }

    industry_vertical = (
        lead.industry_vertical
        or (lead.project.industry_vertical if lead.project else None)
        or "REAL_ESTATE"
    )

    return {
        "found": True,
        "lead_id": lead.id,
        "lead_name": lead.name,
        "phone": lead.phone,
        "project_id": lead.project_id,
        "industry_vertical": industry_vertical,
        "last_called_at": last_called_at.isoformat() if hasattr(last_called_at, "isoformat") else str(last_called_at) if last_called_at else None,
        "call_count": call_count,
        "previous_summary": previous_summary,
        "extracted_data": extracted_data,
        "last_outcome": last_outcome,
        "appointment": apt_data,
    }


@router.get("/{lead_id}", response_model=LeadOut)
def get_lead(
    lead_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    lead = db.query(Lead).options(
        joinedload(Lead.call_sessions),
        joinedload(Lead.appointments)
    ).filter(Lead.id == lead_id, Lead.organization_id == org_id).first()
    
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    from app.services.team_service import allowed_when_unscoped

    if lead.project_id:
        allowed_when_unscoped(db, current_user, lead.project_id)
        
    out = LeadOut.model_validate(lead)
    out.total_calls_count = len(lead.call_sessions)
    if lead.call_sessions:
        out.last_call_status = lead.call_sessions[0].status
        out.last_call_at = lead.call_sessions[0].started_at
    out.has_appointment = len(lead.appointments) > 0
    return out

@router.get("/{lead_id}/timeline", response_model=LeadTimelineOut)
def get_lead_timeline(
    lead_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    lead = db.query(Lead).options(
        joinedload(Lead.call_sessions).joinedload(CallSession.intelligence),
        joinedload(Lead.appointments)
    ).filter(Lead.id == lead_id, Lead.organization_id == org_id).first()
    
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    from app.services.team_service import allowed_when_unscoped

    if lead.project_id:
        allowed_when_unscoped(db, current_user, lead.project_id)
        
    events: List[LeadTimelineEvent] = []
    
    # 1. Lead Created Event
    events.append(LeadTimelineEvent(
        id=f"ev_create_{lead.id}",
        event_type="LEAD_CREATED",
        title="Lead Captured",
        description=f"Inquired via {lead.source} for '{lead.requirement or 'Services'}'",
        timestamp=lead.created_at,
        actor="SYSTEM",
        metadata={"source": lead.source, "company": lead.company}
    ))
    
    # 2. Call sessions & attempts
    for call in lead.call_sessions:
        # Call start event
        events.append(LeadTimelineEvent(
            id=f"ev_call_start_{call.id}",
            event_type="CALL_ATTEMPT",
            title=f"AI Outbound Call ({call.call_code})",
            description=f"AI voice agent called {lead.phone}. Status: {call.status}",
            timestamp=call.started_at,
            actor="AI",
            metadata={"call_code": call.call_code, "status": call.status, "duration": call.duration_seconds}
        ))
        
        # Intelligence / Qualification event
        if call.intelligence:
            events.append(LeadTimelineEvent(
                id=f"ev_intel_{call.id}",
                event_type="QUALIFICATION",
                title="AI Qualification & Requirements Captured",
                description=f"Budget: {call.intelligence.budget or 'N/A'}, Timeline: {call.intelligence.timeline or 'N/A'}. Sentiment: {call.intelligence.sentiment}",
                timestamp=call.started_at,
                actor="AI",
                metadata={"quality": call.intelligence.lead_quality, "intent": call.intelligence.customer_intent}
            ))

        if (call.status or "").upper() in {"COMPLETED", "FAILED", "BUSY", "NO_ANSWER", "NO-ANSWER", "BLOCKED", "CANCELLED"}:
            events.append(LeadTimelineEvent(
                id=f"ev_call_completed_{call.id}",
                event_type="CONVERSATION",
                title="AI call completed",
                description=f"Outcome: {call.outcome or 'Unknown'}. Duration: {call.duration_seconds or 0} seconds.",
                timestamp=call.ended_at or call.started_at,
                actor="AI",
                metadata={"call_code": call.call_code, "outcome": call.outcome, "duration": call.duration_seconds},
            ))
            
    # 3. Appointments
    for apt in lead.appointments:
        events.append(LeadTimelineEvent(
            id=f"ev_apt_{apt.id}",
            event_type="APPOINTMENT",
            title="Appointment Confirmed",
            description=f"{apt.title} scheduled for {apt.scheduled_at.strftime('%d %b %Y, %I:%M %p')}. Booked autonomously by AI Voice Agent.",
            timestamp=apt.created_at,
            actor="AI",
            metadata={"link": apt.location_or_link}
        ))
        
    # Sort chronological
    events.sort(key=lambda x: x.timestamp)
    
    lead_out = LeadOut.model_validate(lead)
    lead_out.total_calls_count = len(lead.call_sessions)
    if lead.call_sessions:
        lead_out.last_call_status = lead.call_sessions[0].status
        lead_out.last_call_at = lead.call_sessions[0].started_at
    lead_out.has_appointment = len(lead.appointments) > 0
    
    return LeadTimelineOut(lead=lead_out, timeline=events)

class InstantCallPayload(BaseModel):
    name: str
    phone: str
    project_id: Optional[str] = None
    email: Optional[str] = None
    city: Optional[str] = "Hyderabad"
    lead_context: Optional[str] = "3BHK Flat Inquiry"
    target_goal: Optional[str] = "Book Site Visit"
    voice_speaker: Optional[str] = "pavithra"
    dialect: Optional[str] = "Telugu (Standard)"
    organization_id: Optional[str] = None
    call_source: Optional[str] = "INSTANT_MANUAL"  # INSTANT_MANUAL | INSTANT_AUTO
    call_type: Optional[str] = None  # form_submission | manual_entry | bulk_call
    platform_source: Optional[str] = "Manual Dialer"
    event_id: Optional[str] = None  # Client-side idempotency for double-submit
    preferred_language: Optional[str] = None
    language: Optional[str] = None
    language_mode: Optional[str] = None
    consent_given: bool = False
    consent_text: Optional[str] = None
    consent_captured_by: Optional[str] = None
    form_fields: Optional[Dict[str, Any]] = None  # extra website-form fields, kept on the form submission


def assert_org_can_call(db: Session, org_id: str) -> None:
    """Subscription approval, 30-day calling window and minute quota (as the simulator path enforces)."""
    from app.models.models import Organization
    from app.services.plan_quota_service import assert_org_can_place_calls

    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        return
    if not getattr(org, "is_access_approved", True):
        raise HTTPException(
            status_code=403,
            detail="Subscription access pending administrator approval. Operational calling is locked until approved.",
        )
    assert_org_can_place_calls(db, org)


def _resolve_call_type(payload: InstantCallPayload, call_source: str) -> str:
    explicit = (payload.call_type or "").strip().lower()
    if explicit in ("form_submission", "manual_entry", "bulk_call"):
        return explicit
    src = (payload.platform_source or "").strip().lower()
    if any(k in src for k in ("bulk", "excel", "csv")):
        return "bulk_call"
    if any(k in src for k in ("manual", "dialer", "retry")):
        return "manual_entry"
    if any(k in src for k in ("website", "form", "api", "meta", "facebook", "google", "zoho", "hubspot")):
        return "form_submission"
    return "bulk_call" if call_source == "INSTANT_MANUAL" else "form_submission"


def _normalise_indian_mobile(phone: str) -> Optional[str]:
    """Accept only 10-digit Indian mobiles, optionally prefixed with +91."""
    cleaned = re.sub(r"[\s-]", "", phone or "")
    match = re.fullmatch(r"(?:\+91)?([6-9]\d{9})", cleaned)
    return f"+91{match.group(1)}" if match else None


async def _trigger_voice_service_call(
    payload: InstantCallPayload,
    db: Session,
    org_id: str,
    retry_of: Optional[Any] = None,
    retry_attempt: int = 0,
) -> Dict[str, Any]:
    """Create the CRM row first, then submit its idempotent /service request.

    retry_of: the CallSession this call automatically retries (call queue worker).
    The new call joins that call's retry chain and reuses its form submission.
    """
    from app.models.models import Lead, CallSession, Organization
    from app.services import voice_service_client as voice_service

    if not payload.consent_given:
        raise HTTPException(status_code=422, detail=voice_service.blocked_message("no_consent"))
    phone = _normalise_indian_mobile(payload.phone)
    if not phone:
        raise HTTPException(status_code=422, detail=voice_service.blocked_message("invalid_number"))

    idem = (payload.event_id or "").strip()
    if idem:
        existing = db.query(CallSession).filter(
            CallSession.organization_id == org_id,
            CallSession.idempotency_key == idem,
        ).first()
        if existing:
            return {
                "success": True,
                "duplicate": True,
                "call_id": existing.id,
                "voice_call_id": existing.voice_call_id,
                "status": existing.status,
                "outcome": existing.outcome,
            }

    assert_org_can_call(db, org_id)

    from app.services.project_service import resolve_write_project_id

    project_id = resolve_write_project_id(db, org_id, payload.project_id)

    now = datetime.now(timezone.utc)
    lead_q = db.query(Lead).filter(Lead.organization_id == org_id, Lead.phone == phone)
    if project_id:
        lead_q = lead_q.filter(Lead.project_id == project_id)
    else:
        lead_q = lead_q.filter(Lead.project_id.is_(None))
    lead = lead_q.first()
    if not lead:
        lead = Lead(
            id=f"lead_{int(time.time())}_{uuid.uuid4().hex[:6]}",
            organization_id=org_id,
            project_id=project_id,
            name=payload.name.strip(),
            phone=phone,
            email=payload.email,
            company=payload.city or "Self",
            requirement=payload.lead_context,
            source=payload.platform_source or "Manual Dialer",
            status="PENDING_CALL",
            custom_fields={
                "messaging_consent": True,
                "consent_text": (payload.consent_text or "")[:2000],
                "inquiry": payload.lead_context,
                "target_goal": payload.target_goal,
                "city": payload.city,
            },
            created_at=now,
            updated_at=now,
        )
        db.add(lead)
        db.flush()
    else:
        # Update existing lead with latest details submitted in this form
        lead.name = payload.name.strip()
        if project_id and not lead.project_id:
            lead.project_id = project_id
        if payload.email:
            lead.email = payload.email.strip()
        if payload.city:
            lead.company = payload.city.strip()
        if payload.lead_context:
            lead.requirement = payload.lead_context.strip()
        custom = dict(lead.custom_fields or {})
        custom["inquiry"] = payload.lead_context
        custom["target_goal"] = payload.target_goal
        custom["city"] = payload.city
        # This call's consent (which covers post-call WhatsApp messages) applies to an existing lead too.
        custom["messaging_consent"] = True
        custom["consent_text"] = (payload.consent_text or "")[:2000]
        lead.custom_fields = custom
        lead.updated_at = now
        db.flush()

    call_source = (payload.call_source or "INSTANT_MANUAL").upper()
    if call_source not in ("INSTANT_MANUAL", "INSTANT_AUTO"):
        call_source = "INSTANT_MANUAL"
    call_id = f"call_{int(time.time())}_{uuid.uuid4().hex[:8]}"
    app_id = retry_of.form_submission_id if retry_of is not None else f"app_{int(time.time())}_{uuid.uuid4().hex[:6]}"

    chosen_lang = payload.preferred_language or payload.language or payload.language_mode or lead.preferred_language
    if chosen_lang:
        lead.preferred_language = chosen_lang

    # Insert CallSession before Application (FK call_sessions.id).
    call = CallSession(
        id=call_id,
        call_code=f"MAN-{int(time.time()) % 9000 + 1000}-{uuid.uuid4().hex[:4].upper()}",
        organization_id=org_id,
        project_id=project_id,
        lead_id=lead.id,
        direction="OUTBOUND",
        call_source=call_source,
        platform_source=payload.platform_source or "Manual Dialer",
        form_submission_id=app_id,
        idempotency_key=idem or None,
        language=chosen_lang or "te-IN",
        started_at=now,
        duration_seconds=0,
        customer_speaking_seconds=0,
        ai_speaking_seconds=0,
        status="QUEUED",
        outcome="PENDING",
        ai_participated=True,
        created_at=now,
    )
    if retry_of is not None:
        call.original_call_id = retry_of.original_call_id or retry_of.id
        call.retry_attempt = retry_attempt
        call.retry_count = retry_attempt
        call.retry_source = "AUTOMATIC"
        call.retry_status = "NONE"
    db.add(call)
    db.flush()
    if retry_of is not None or call.original_call_id:
        from app.services.lead_orchestrator import lead_orchestrator
        lead_orchestrator.purge_prior_unanswered_attempts(db, call)

    app = None if retry_of is not None else Application(
        id=app_id,
        organization_id=org_id,
        project_id=project_id,
        customer_name=payload.name.strip(),
        phone=phone,
        email=payload.email,
        form_name="Manual Lead Entry" if call_source == "INSTANT_MANUAL" else (payload.platform_source or "Website Form"),
        platform_source=payload.platform_source or "Manual Dialer",
        form_data={
            **(payload.form_fields or {}),
            "lead_name": payload.name.strip(),
            "customer_name": payload.name.strip(),
            "phone": phone,
            "email": payload.email,
            "city": payload.city,
            "requirement": payload.lead_context,
            "inquiry": payload.lead_context,
            "target_goal": payload.target_goal,
        },
        call_session_id=call_id,
        submitted_at=now,
        created_at=now,
    )
    if app is not None:
        db.add(app)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Could not save instant call: {type(exc).__name__}",
        ) from exc

    from app.services.training_context import resolve_call_training

    org = db.query(Organization).filter(Organization.id == org_id).first()
    training = resolve_call_training(db, org_id, project_id)
    from app.services.training_context import is_platform_brand

    company_name = (training.get("company_name") or "").strip() or None
    if not company_name and org and not is_platform_brand(org.name):
        company_name = org.name
    resolved_lang = chosen_lang or "te-IN"
    short_project = (
        (training.get("project_name") or "").strip()
        or (payload.city or "").strip()
        or (org.industry if org else "")
        or "Enquiry"
    )[:255]
    concept = (training.get("concept") or "").strip()
    call_type = _resolve_call_type(payload, call_source)
    enquiry = (payload.lead_context or "").strip()
    if enquiry:
        note_label = "Submitted form enquiry" if call_type == "form_submission" else "Operator call notes"
        concept = (
            f"{concept}\n\n{note_label}:\n{enquiry}".strip()
            if concept
            else f"{note_label}:\n{enquiry}"
        )
    identity_header = ""
    if company_name and "Company Name:" not in concept:
        identity_header += f"Company Name: {company_name}\n"
    if short_project and not is_platform_brand(short_project) and "Project Name:" not in concept:
        identity_header += f"Project Name: {short_project}\n"
    if identity_header:
        concept = f"{identity_header}{concept}".strip()
    concept = concept[:32000]
    welcome = (training.get("welcome_message") or "")[:2000] or None
    agent_name = (training.get("agent_name") or "")[:255] or None

    result = await voice_service.create_instant_call({
        "crm_call_id": call.id,
        "crm_lead_id": lead.id,
        "crm_project_id": project_id,
        "org_id": org_id,
        "name": payload.name.strip(),
        "phone": phone,
        "project_name": short_project,
        "company_name": company_name,
        "concept": concept or None,
        "welcome_message": welcome,
        "agent_name": agent_name,
        "language_mode": resolved_lang,
        "source": payload.platform_source or "Manual Dialer",
        "call_type": call_type,
        "consent": {
            "given": True,
            "text": (payload.consent_text or "I confirm this person agreed to receive a call, including from an AI voice agent, and post-call WhatsApp messages if requested.")[:2000],
            "captured_by": (payload.consent_captured_by or "CRM user")[:255],
        },
    })
    if result.ok:
        call.voice_call_id = str(result.data.get("voice_call_id") or "") or None
        call.provider_call_id = call.voice_call_id
        call.status = str(result.data.get("status") or "queued").upper()
        db.commit()
        return {"success": True, "call_id": call.id, "voice_call_id": call.voice_call_id, "status": call.status, "outcome": call.outcome}

    reason = result.data.get("reason")
    message = result.error or result.data.get("message") or "Voice service unavailable"
    if result.status_code in (409, 422) and reason:
        call.status = "BLOCKED"
        call.outcome = f"BLOCKED_{str(reason).upper()}"
        call.ended_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=422, detail=voice_service.blocked_message(str(reason)))

    # Unknown org / not linked on the voice platform
    if result.status_code == 404 or "Unknown organization" in str(message):
        call.status = "FAILED"
        call.outcome = "VOICE_ORG_NOT_LINKED"
        call.ended_at = datetime.now(timezone.utc)
        db.commit()
        # 503, not 502: the portal shows every 502 as "backend not running" and would hide this message
        raise HTTPException(
            status_code=503,
            detail="This CRM organization is not linked to the voice platform. Ask an admin to run crm-link.",
        )

    call.status = "FAILED"
    call.outcome = "VOICE_SERVICE_UNAVAILABLE"
    call.ended_at = datetime.now(timezone.utc)
    db.commit()
    raise HTTPException(status_code=503, detail=str(message)[:300] or "Voice service unavailable")

@router.post("/instant-call")
async def trigger_instant_lead_call(
    payload: InstantCallPayload,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    """
    Manual Instant Call: validates lead, saves to PostgreSQL, triggers outgoing AI call.
    Organization is always taken from the JWT — body organization_id is ignored if spoofed.
    """
    from app.core.validation import normalize_email, normalize_phone, require_non_empty
    from app.services.project_service import resolve_write_project_id
    from app.services.team_service import allowed_when_unscoped, page_allowed_for_project

    if payload.organization_id and payload.organization_id not in ("", org_id):
        raise HTTPException(status_code=403, detail="Cannot place calls for another organization")

    try:
        target_pid = resolve_write_project_id(db, org_id, payload.project_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    allowed_when_unscoped(db, current_user, target_pid)
    if not any(
        page_allowed_for_project(db, current_user, page, target_pid)
        for page in ("instant-call", "instant-call-auto", "instant-call-manual")
    ):
        raise HTTPException(status_code=403, detail="You do not have permission to place Instant Calls.")

    try:
        require_non_empty(payload.name, "Lead name")
        normalize_phone(payload.phone, required=True)
        if payload.email and str(payload.email).strip():
            normalize_email(payload.email, required=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await place_instant_call(payload, db, org_id)


async def place_instant_call(payload: InstantCallPayload, db: Session, org_id: str) -> Dict[str, Any]:
    """Place an Instant Call for an already-authorised organization (CRM dialer, website API leads)."""
    from app.services.lead_orchestrator import lead_orchestrator
    from app.services import voice_service_client as voice_service

    # New /service calls are opt-in.  With the flag off the simulation and the
    # pre-existing /crm/v1 integration below are intentionally untouched.
    if voice_service.is_enabled():
        return await _trigger_voice_service_call(payload, db, org_id)

    call_source = (payload.call_source or "INSTANT_MANUAL").upper()
    if call_source not in ("INSTANT_MANUAL", "INSTANT_AUTO"):
        call_source = "INSTANT_MANUAL"

    idem = payload.event_id or f"manual_{org_id}_{payload.phone.strip()}_{int(datetime.now(timezone.utc).timestamp())}"

    result = await lead_orchestrator.execute_instant_lead_call(
        db_sql=db,
        name=payload.name.strip(),
        phone=payload.phone.strip(),
        project_id=payload.project_id,
        email=payload.email,
        city=payload.city,
        lead_context=payload.lead_context,
        target_goal=payload.target_goal,
        voice_speaker=payload.voice_speaker,
        dialect=payload.dialect,
        organization_id=org_id,
        source=payload.platform_source or "Manual Dialer",
        call_source=call_source,
        direction="OUTBOUND",
        platform_source=payload.platform_source or "Manual Dialer",
        idempotency_key=idem,
        book_appointment=True,
    )
    if result.get("success") is False and "voice_platform_status" in result:
        status = 409 if result.get("voice_platform_status") in (403, 409) else 503
        raise HTTPException(status_code=status, detail=result.get("error"))
    return result

class BulkImportPayload(BaseModel):
    leads: List[dict]
    queue_calls: bool = False  # when true, mark leads for outbound (respect concurrency)
    batch_id: Optional[str] = None
    project_id: Optional[str] = None
    language: Optional[str] = None  # Batch language: e.g. "te-IN", "hi-IN", "kn-IN", etc.

@router.post("/bulk-import")
def bulk_import_leads(
    payload: BulkImportPayload,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    """
    Bulk imports leads into PostgreSQL.
    When queue_calls=True, creates persistent CallJob rows; the backend worker
    enforces Organization.concurrency_limit — never the frontend.
    """
    import uuid, time, re
    from app.models.models import Organization, CallJob
    from app.services.call_queue_service import enqueue_outbound_call

    MAX_ROWS = 500
    if not payload.leads:
        raise HTTPException(status_code=400, detail="leads array is required")
    if len(payload.leads) > MAX_ROWS:
        raise HTTPException(status_code=400, detail=f"Maximum {MAX_ROWS} leads per upload")

    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    if (org.status or "").upper() == "DEACTIVATED":
        raise HTTPException(status_code=403, detail="Client account is deactivated — bulk calling disabled")

    if payload.queue_calls:
        from app.services.platform_permissions import assert_bulk_calling_allowed

        assert_bulk_calling_allowed(org, batch_size=len(payload.leads))

    from app.services.project_service import resolve_write_project_id
    from app.services.team_service import allowed_when_unscoped, page_allowed_for_project

    try:
        bulk_project_id = resolve_write_project_id(db, org_id, payload.project_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    allowed_when_unscoped(db, current_user, bulk_project_id)
    if not any(
        page_allowed_for_project(db, current_user, page, bulk_project_id)
        for page in ("instant-call", "instant-call-manual")
    ):
        raise HTTPException(status_code=403, detail="You do not have permission for Bulk Instant Calls.")

    now = datetime.now(timezone.utc)
    batch_id = payload.batch_id or f"batch_{org_id}_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    concurrency = max(1, int(org.concurrency_limit or 5))
    in_flight = (
        db.query(CallJob)
        .filter(CallJob.organization_id == org_id, CallJob.status.in_(["QUEUED", "RUNNING"]))
        .count()
    )

    created_count = 0
    reused_existing = 0
    skipped_dup = 0
    invalid = 0
    queued_for_call = 0
    queue_failed = 0
    invalid_rows: List[dict] = []
    seen_phones_in_batch: set = set()

    for idx, item in enumerate(payload.leads):
        name = (item.get("name") or "").strip() or "Prospective Customer"
        phone = (item.get("phone") or "").strip()
        if not phone:
            invalid += 1
            invalid_rows.append({"row": idx + 1, "reason": "missing_phone"})
            continue
        digits = re.sub(r"\D", "", phone)
        if len(digits) < 10:
            invalid += 1
            invalid_rows.append({"row": idx + 1, "reason": "invalid_phone", "phone": phone})
            continue
        if not phone.startswith("+") and len(digits) == 10:
            phone = f"+91{digits}"
        elif not phone.startswith("+"):
            phone = f"+{digits}" if digits.startswith("91") else f"+91{digits[-10:]}"

        if phone in seen_phones_in_batch:
            skipped_dup += 1
            continue
        seen_phones_in_batch.add(phone)

        lead_lang = item.get("language") or item.get("preferred_language") or payload.language
        existing = db.query(Lead).filter(
            Lead.phone == phone, Lead.organization_id == org_id, Lead.project_id == bulk_project_id
        ).first()
        if existing:
            if not payload.queue_calls:
                skipped_dup += 1
                continue
            reused_existing += 1
            lead_for_queue = existing
            if lead_lang and not lead_for_queue.preferred_language:
                lead_for_queue.preferred_language = lead_lang
        else:
            lead_id = f"lead_{int(time.time())}_{uuid.uuid4().hex[:4]}"
            lead_for_queue = Lead(
                id=lead_id,
                organization_id=org_id,
                project_id=bulk_project_id,
                name=name,
                phone=phone,
                email=item.get("email") or f"{name.lower().replace(' ', '.')}@example.com",
                company=item.get("company") or "Self",
                requirement=item.get("requirement") or item.get("notes") or "General Inquiry",
                source=item.get("source") or "CSV_BULK_IMPORT",
                status="PENDING_CALL" if payload.queue_calls else "NEW",
                preferred_language=lead_lang,
                custom_fields={
                    "notes": item.get("notes") or item.get("requirement") or "General Inquiry",
                    "batch_id": batch_id,
                    "bulk_row": idx + 1,
                    "language": lead_lang,
                },
                created_at=now,
                updated_at=now,
            )
            db.add(lead_for_queue)
            created_count += 1

        if payload.queue_calls:
            db.flush()
            effective_lang = lead_lang or lead_for_queue.preferred_language
            try:
                res = enqueue_outbound_call(
                    db,
                    organization_id=org_id,
                    project_id=bulk_project_id,
                    name=lead_for_queue.name,
                    phone=lead_for_queue.phone,
                    lead_id=lead_for_queue.id,
                    call_source="INSTANT_MANUAL",
                    idempotency_key=f"bulk_{batch_id}_{lead_for_queue.phone}",
                    batch_id=batch_id,
                    payload={
                        "email": lead_for_queue.email,
                        "lead_context": lead_for_queue.requirement,
                        "source": "Bulk Upload",
                        "platform_source": "Bulk Excel",
                        "book_appointment": True,
                        "preferred_language": effective_lang,
                        "language_mode": effective_lang,
                        "instant_call": {
                            "name": lead_for_queue.name,
                            "phone": lead_for_queue.phone,
                            "project_id": bulk_project_id,
                            "email": lead_for_queue.email,
                            "city": item.get("city") or "Hyderabad",
                            "lead_context": lead_for_queue.requirement,
                            "target_goal": item.get("target_goal") or "Book Site Visit",
                            "organization_id": org_id,
                            "call_source": "INSTANT_MANUAL",
                            "call_type": "bulk_call",
                            "platform_source": "Bulk Excel",
                            "preferred_language": effective_lang,
                            "language": effective_lang,
                            "language_mode": effective_lang,
                            "consent_given": True,
                            "consent_text": "I confirm this person agreed to receive a call, including from an AI voice agent, and post-call WhatsApp messages if requested.",
                            "consent_captured_by": "Bulk Excel Import",
                        },
                    },
                )
            except HTTPException as he:
                queue_failed += 1
                invalid_rows.append({"row": idx + 1, "reason": str(he.detail), "phone": phone})
                continue

            if res.get("duplicate"):
                skipped_dup += 1
            elif res.get("success"):
                queued_for_call += 1
            else:
                queue_failed += 1
                invalid_rows.append({"row": idx + 1, "reason": res.get("error") or "queue_failed", "phone": phone})

    db.commit()
    return {
        "success": True,
        "batch_id": batch_id,
        "imported_count": created_count,
        "existing_leads_count": reused_existing,
        "skipped_duplicates": skipped_dup,
        "invalid_count": invalid,
        "queue_failed_count": queue_failed,
        "invalid_rows": invalid_rows[:50],
        "queued_for_call": queued_for_call,
        "concurrency_limit": concurrency,
        "in_flight_jobs": in_flight,
        "total_submitted": len(payload.leads),
        "message": (
            f"Imported {created_count} new leads ({reused_existing} existing reused, batch {batch_id}). "
            f"Duplicates skipped: {skipped_dup}. Invalid: {invalid}. "
            f"Jobs queued: {queued_for_call}, failed: {queue_failed} (worker concurrency={concurrency})."
        ),
    }


@router.get("/bulk-batches/{batch_id}")
def get_bulk_batch_status(
    batch_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    """Return batch-scoped CallJob + linked CallSession status for live bulk upload tracking."""
    from app.models.models import CallJob, CallSession
    from app.services.team_service import allowed_project_ids

    jobs = (
        db.query(CallJob)
        .filter(CallJob.organization_id == org_id, CallJob.batch_id == batch_id)
        .order_by(CallJob.created_at.asc())
        .all()
    )
    allowed = allowed_project_ids(db, current_user)
    if allowed is not None:
        jobs = [j for j in jobs if j.project_id in allowed]

    session_ids = [j.call_session_id for j in jobs if j.call_session_id]
    idem_keys = [j.idempotency_key for j in jobs if j.idempotency_key]
    sessions_by_id = {}
    sessions_by_idem = {}
    if session_ids or idem_keys:
        conds = []
        if session_ids:
            conds.append(CallSession.id.in_(session_ids))
        if idem_keys:
            conds.append(CallSession.idempotency_key.in_(idem_keys))
        from sqlalchemy import or_
        for s in db.query(CallSession).filter(CallSession.organization_id == org_id, or_(*conds)).all():
            sessions_by_id[s.id] = s
            if s.idempotency_key:
                sessions_by_idem[s.idempotency_key] = s

    rows = []
    for j in jobs:
        sess = sessions_by_id.get(j.call_session_id) or sessions_by_idem.get(j.idempotency_key)
        rows.append(
            {
                "job_id": j.id,
                "name": j.name,
                "phone": j.phone,
                "job_status": (j.status or "QUEUED").upper(),
                "call_session_id": sess.id if sess else j.call_session_id,
                "call_status": (sess.status if sess else None),
                "outcome": (sess.outcome if sess else None),
                "last_error": j.last_error,
            }
        )
    return {"batch_id": batch_id, "jobs": rows}

