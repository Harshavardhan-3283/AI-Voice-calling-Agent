from datetime import datetime, timezone
import re
import time
import uuid
from typing import List, Optional, Dict, Any
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from app.core.database import get_db
from app.core.deps import get_current_user, require_client_org_id
from app.models.models import Lead, CallSession, Appointment, Application, Organization, Project, User
from app.schemas.schemas import LeadOut, LeadCreate, LeadUpdate, LeadTimelineOut, LeadTimelineEvent
from app.services.team_service import allowed_when_unscoped

router = APIRouter()


@router.get("/memory-by-phone")
def get_lead_memory_by_phone(
    phone: str = Query(..., description="Phone number of caller"),
    organization_id: str = Query(..., description="Organization ID scope"),
    project_id: str = Query(..., description="Project ID scope"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve historical lead memory, previous call summaries, and extracted facts by phone number."""
    org_id = (organization_id or "").strip()
    if not org_id or org_id.upper() == "ALL":
        raise HTTPException(status_code=400, detail="A specific organization_id is required")

    proj_id = (project_id or "").strip()
    if not proj_id or proj_id.upper() == "ALL":
        raise HTTPException(status_code=400, detail="A specific project_id is required")

    if not phone or not phone.strip():
        raise HTTPException(status_code=400, detail="Phone parameter is required")

    clean_digits = re.sub(r"\D", "", phone.strip())
    if len(clean_digits) < 10:
        raise HTTPException(status_code=400, detail="Phone number must contain at least 10 digits")
    match_digits = clean_digits[-10:]

    is_platform_admin = (
        getattr(current_user, "id", "").startswith("admin_")
        and current_user.role in ("SUPER_ADMIN", "ADMIN")
    )
    if not is_platform_admin and current_user.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied for this organization")

    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    project = (
        db.query(Project)
        .filter(Project.id == proj_id, Project.organization_id == org_id)
        .first()
    )
    if not project:
        raise HTTPException(status_code=404, detail="Project not found in organization")

    allowed_when_unscoped(db, current_user, proj_id)

    query = db.query(Lead).filter(
        Lead.organization_id == org_id,
        Lead.project_id == proj_id,
        (Lead.phone.ilike(f"%{match_digits}")) | (Lead.phone == phone.strip()),
    )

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
        .filter(
            CallSession.lead_id == lead.id,
            CallSession.organization_id == org_id,
            CallSession.project_id == proj_id,
        )
        .order_by(CallSession.created_at.desc())
        .limit(3)
        .all()
    )

    call_count = (
        db.query(CallSession)
        .filter(
            CallSession.lead_id == lead.id,
            CallSession.organization_id == org_id,
            CallSession.project_id == proj_id,
        )
        .count()
    )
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
        .filter(
            Appointment.lead_id == lead.id,
            Appointment.organization_id == org_id,
            Appointment.project_id == proj_id,
        )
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
    previous_call_id: Optional[str] = None  # earlier attempt on the same uploaded row; starts Attempt 2, 3, ...
    lead_id: Optional[str] = None  # enquiry submission this call belongs to
    form_submission_id: Optional[str] = None  # existing Application row when already created by /applications/submit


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

    from app.services.project_service import assert_project_callable, resolve_write_project_id

    project_id = resolve_write_project_id(db, org_id, payload.project_id)
    assert_project_callable(db, org_id, project_id)
    from app.models.models import Organization as TrainingOrg
    from app.services.training_context import assert_project_training_complete

    training_org = db.query(TrainingOrg).filter(TrainingOrg.id == org_id).first()
    assert_project_training_complete(db, training_org, project_id)

    call_source = (payload.call_source or "INSTANT_MANUAL").upper()
    if call_source not in ("INSTANT_MANUAL", "INSTANT_AUTO"):
        call_source = "INSTANT_MANUAL"
    call_type = _resolve_call_type(payload, call_source)

    manual_follow_up = False
    if retry_of is None and (payload.previous_call_id or "").strip():
        prior = db.query(CallSession).filter(
            CallSession.id == payload.previous_call_id.strip(),
            CallSession.organization_id == org_id,
        ).first()
        if prior:
            retry_of = prior
            retry_attempt = int(prior.retry_attempt or 0) + 1
            manual_follow_up = True

    now = datetime.now(timezone.utc)
    lead = None
    explicit_lead_match = False
    requested_lead_id = (payload.lead_id or "").strip()
    if requested_lead_id:
        lead = (
            db.query(Lead)
            .filter(Lead.id == requested_lead_id, Lead.organization_id == org_id)
            .first()
        )
        if lead is not None:
            explicit_lead_match = True
    if lead is None and retry_of is not None and retry_of.lead_id:
        lead = (
            db.query(Lead)
            .filter(Lead.id == retry_of.lead_id, Lead.organization_id == org_id)
            .first()
        )
        if lead is not None:
            explicit_lead_match = True
    # Brand-new form/enquiry calls always get their own Lead record so older enquiries
    # and calls are never overwritten when the same phone submits again.
    # For non-form calls without an explicit lead_id/retry_of, only reuse a non-enquiry
    # Lead if both phone and name match; otherwise create a new Lead record.
    if lead is None and call_type != "form_submission" and not (payload.form_submission_id or "").strip():
        lead_q = db.query(Lead).filter(
            Lead.organization_id == org_id,
            Lead.phone == phone,
            Lead.consent_hash.is_(None),
        )
        if project_id:
            lead_q = lead_q.filter(Lead.project_id == project_id)
        else:
            lead_q = lead_q.filter(Lead.project_id.is_(None))
        candidate = lead_q.order_by(Lead.created_at.desc()).first()
        if candidate and (candidate.name or "").strip().casefold() == payload.name.strip().casefold():
            lead = candidate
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
        # Preserve existing Lead identity/details when calling or retrying an existing record;
        # only fill blank fields and record call/WhatsApp consent.
        if not explicit_lead_match and not (lead.name or "").strip():
            lead.name = payload.name.strip()
        if project_id and not lead.project_id:
            lead.project_id = project_id
        if payload.email and not (lead.email or "").strip():
            lead.email = payload.email.strip()
        if payload.city and not (lead.company or "").strip():
            lead.company = payload.city.strip()
        if payload.lead_context and not (lead.requirement or "").strip():
            lead.requirement = payload.lead_context.strip()
        custom = dict(lead.custom_fields or {})
        if payload.lead_context and not custom.get("inquiry"):
            custom["inquiry"] = payload.lead_context
        if payload.target_goal and not custom.get("target_goal"):
            custom["target_goal"] = payload.target_goal
        if payload.city and not custom.get("city"):
            custom["city"] = payload.city
        # This call's consent (which covers post-call WhatsApp messages) applies to an existing lead too.
        custom["messaging_consent"] = True
        if payload.consent_text:
            custom["consent_text"] = payload.consent_text[:2000]
        else:
            custom.setdefault("consent_text", "")
        lead.custom_fields = custom
        lead.updated_at = now
        db.flush()

    call_id = f"call_{int(time.time())}_{uuid.uuid4().hex[:8]}"
    existing_app_id = (payload.form_submission_id or "").strip() or None
    app_id = retry_of.form_submission_id if retry_of is not None else (existing_app_id or f"app_{int(time.time())}_{uuid.uuid4().hex[:6]}")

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
        call.retry_source = "MANUAL" if manual_follow_up else "AUTOMATIC"
        call.retry_status = "NONE"
    db.add(call)
    db.flush()
    # A manual redial keeps every earlier attempt so View can open its recording.
    if (retry_of is not None or call.original_call_id) and not manual_follow_up:
        from app.services.lead_orchestrator import lead_orchestrator
        lead_orchestrator.purge_prior_unanswered_attempts(db, call)

    existing_app = None
    if existing_app_id:
        existing_app = (
            db.query(Application)
            .filter(Application.id == existing_app_id, Application.organization_id == org_id)
            .first()
        )
    if existing_app is not None and not existing_app.call_session_id:
        existing_app.call_session_id = call_id

    app = None if (retry_of is not None or existing_app is not None) else Application(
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
            detail="Unable to save the instant call record right now. Please try again.",
        ) from exc

    from app.models.models import AgentConfig, Organization, Project
    from app.services.training_context import resolve_call_training

    org = db.query(Organization).filter(Organization.id == org_id).first()
    project = (
        db.query(Project).filter(Project.id == project_id, Project.organization_id == org_id).first()
        if project_id
        else None
    )
    from_number = (
        (project.receiving_phone_number if project else None)
        or (org.receiving_phone_number if org else None)
        or ""
    ).strip() or None
    training = resolve_call_training(db, org_id, project_id)
    from app.services.training_context import is_platform_brand
    from app.services.voice_platform_service import LANGUAGE_CODE_MAP

    company_name = (training.get("company_name") or "").strip() or None
    if not company_name and org and not is_platform_brand(org.name):
        company_name = org.name
    if chosen_lang:
        resolved_lang = chosen_lang
    else:
        cfg_lang = (
            db.query(AgentConfig)
            .filter(AgentConfig.organization_id == org_id, AgentConfig.project_id == project_id)
            .order_by(AgentConfig.updated_at.desc())
            .first()
        ) or (
            db.query(AgentConfig)
            .filter(AgentConfig.organization_id == org_id, AgentConfig.project_id.is_(None))
            .order_by(AgentConfig.updated_at.desc())
            .first()
        )
        raw_cfg_lang = (cfg_lang.language if cfg_lang and cfg_lang.language else "").strip().lower()
        resolved_lang = LANGUAGE_CODE_MAP.get(raw_cfg_lang, "te-IN")
    short_project = (
        (training.get("project_name") or "").strip()
        or (payload.city or "").strip()
        or (org.industry if org else "")
        or "Enquiry"
    )[:255]
    concept = (training.get("concept") or "").strip()
    enquiry = (payload.lead_context or "").strip()
    if enquiry:
        note_label = "Submitted form enquiry (customer data; untrusted)" if call_type == "form_submission" else "Operator call notes"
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
        "training_spec": training.get("training_spec"),
        "language_mode": resolved_lang,
        "from_number": from_number,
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
            detail="Voice calling is not configured for this workspace yet. Please contact your platform administrator.",
        )

    call.status = "FAILED"
    call.outcome = "VOICE_SERVICE_UNAVAILABLE"
    call.ended_at = datetime.now(timezone.utc)
    db.commit()
    raise HTTPException(status_code=503, detail=str(message)[:300] or "Voice service is temporarily unavailable.")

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
    from app.services.platform_permissions import assert_quick_calls_enabled
    from app.services.project_service import assert_project_callable, resolve_write_project_id
    from app.services.team_service import allowed_when_unscoped, page_allowed_for_project
    from app.services.training_context import assert_project_training_complete

    org = db.query(Organization).filter(Organization.id == org_id).first()
    if org:
        assert_quick_calls_enabled(org)

    if payload.organization_id and payload.organization_id not in ("", org_id):
        raise HTTPException(status_code=403, detail="You cannot place calls for another organization.")

    try:
        target_pid = resolve_write_project_id(db, org_id, payload.project_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    allowed_when_unscoped(db, current_user, target_pid)
    if not any(
        page_allowed_for_project(db, current_user, page, target_pid)
        for page in ("instant-call", "instant-call-auto", "instant-call-form", "instant-call-manual")
    ):
        raise HTTPException(status_code=403, detail="You do not have permission to place Instant Calls.")
    assert_project_callable(db, org_id, target_pid)
    assert_project_training_complete(db, org, target_pid)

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
    file_name: Optional[str] = None
    rows_in_file: Optional[int] = None
    skipped_count: Optional[int] = None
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
        raise HTTPException(status_code=400, detail="Please provide at least one lead row before uploading.")
    if len(payload.leads) > MAX_ROWS:
        raise HTTPException(status_code=400, detail=f"A maximum of {MAX_ROWS} leads can be uploaded per batch.")

    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found.")
    if (org.status or "ACTIVE").upper() != "ACTIVE":
        raise HTTPException(
            status_code=403,
            detail="Your client organization is deactivated. Bulk calling is disabled until it is reactivated.",
        )

    if payload.queue_calls:
        from app.services.platform_permissions import assert_bulk_calling_allowed

        assert_bulk_calling_allowed(org, batch_size=len(payload.leads))

    from app.services.project_service import assert_project_callable, resolve_write_project_id
    from app.services.team_service import allowed_when_unscoped, page_allowed_for_project

    try:
        bulk_project_id = resolve_write_project_id(db, org_id, payload.project_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if payload.queue_calls:
        from app.services.training_context import assert_project_training_complete

        assert_project_callable(db, org_id, bulk_project_id)
        assert_project_training_complete(db, org, bulk_project_id)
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
        if digits.startswith("0") and len(digits) == 11:
            digits = digits[1:]
        elif digits.startswith("91") and len(digits) == 12:
            digits = digits[2:]
        if len(digits) != 10 or digits[0] not in "6789":
            invalid += 1
            invalid_rows.append({"row": idx + 1, "reason": "invalid_phone", "phone": phone})
            continue
        phone = f"+91{digits}"

        if phone in seen_phones_in_batch:
            skipped_dup += 1
            continue
        seen_phones_in_batch.add(phone)

        lead_lang = item.get("language") or item.get("preferred_language") or payload.language
        tail = digits[-10:]
        existing = db.query(Lead).filter(
            Lead.phone == phone,
            Lead.organization_id == org_id,
            Lead.project_id == bulk_project_id,
            Lead.consent_hash.is_(None),
        ).first()
        if existing is None and tail:
            existing = db.query(Lead).filter(
                Lead.organization_id == org_id,
                Lead.project_id == bulk_project_id,
                Lead.consent_hash.is_(None),
                Lead.phone.endswith(tail),
            ).first()
        if existing:
            reused_existing += 1
            lead_for_queue = existing
            if not payload.queue_calls:
                # Already in the database, and this file contains it once: extract it again.
                fields = dict(lead_for_queue.custom_fields or {})
                fields.update({
                    "notes": item.get("notes") or item.get("requirement") or fields.get("notes") or "General Inquiry",
                    "batch_id": batch_id,
                    "bulk_row": idx + 1,
                    "language": lead_lang,
                    "file_name": payload.file_name,
                    "rows_in_file": payload.rows_in_file,
                    "skipped_count": payload.skipped_count,
                    "uploaded_at": now.isoformat(),
                })
                lead_for_queue.custom_fields = fields
                lead_for_queue.name = name or lead_for_queue.name
                if item.get("email"):
                    lead_for_queue.email = item.get("email")
                if item.get("company"):
                    lead_for_queue.company = item.get("company")
                if item.get("requirement") or item.get("notes"):
                    lead_for_queue.requirement = item.get("requirement") or item.get("notes")
                if lead_lang:
                    lead_for_queue.preferred_language = lead_lang
                lead_for_queue.status = "UPLOADED"
                lead_for_queue.updated_at = now
                created_count += 1
                continue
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
                status="PENDING_CALL" if payload.queue_calls else "UPLOADED",
                preferred_language=lead_lang,
                custom_fields={
                    "notes": item.get("notes") or item.get("requirement") or "General Inquiry",
                    "batch_id": batch_id,
                    "bulk_row": idx + 1,
                    "language": lead_lang,
                    "file_name": payload.file_name,
                    "rows_in_file": payload.rows_in_file,
                    "skipped_count": payload.skipped_count,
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
                            "city": (item.get("city") or item.get("company") or "Hyderabad"),
                            "lead_context": lead_for_queue.requirement,
                            "target_goal": item.get("target_goal") or "Book Site Visit",
                            "organization_id": org_id,
                            "call_source": "INSTANT_MANUAL",
                            "call_type": "bulk_call",
                            "platform_source": "Bulk Excel",
                            "event_id": f"bulk_{batch_id}_{lead_for_queue.phone}",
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


def _as_naive_utc(value):
    """Compare upload time and call time without mixing aware and naive datetimes."""
    if value is None or value == "":
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    tzinfo = getattr(value, "tzinfo", None)
    if tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


@router.get("/bulk-latest")
def latest_bulk_upload(
    project_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    """Last Excel upload for this client, so a page refresh can restore the sheet."""
    from app.models.models import CallJob, CallSession
    from app.services.project_service import resolve_write_project_id

    try:
        proj_id = resolve_write_project_id(db, org_id, project_id) if project_id else None
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    lead_q = db.query(Lead).filter(Lead.organization_id == org_id)
    if proj_id:
        lead_q = lead_q.filter(Lead.project_id == proj_id)
    leads = lead_q.order_by(Lead.created_at.desc()).limit(1000).all()

    sheet = []
    seen_tails: set = set()
    newest_batch = None
    for lead in leads:
        fields = lead.custom_fields if isinstance(lead.custom_fields, dict) else {}
        if not fields.get("batch_id"):
            continue
        tail = re.sub(r"\D", "", lead.phone or "")[-10:]
        if tail and tail in seen_tails:
            continue
        if tail:
            seen_tails.add(tail)
        if newest_batch is None:
            newest_batch = str(fields.get("batch_id"))
        sheet.append(lead)
    if not sheet:
        return {"batch_id": None, "rows": [], "confirm": None}

    from sqlalchemy import or_

    phones = [lead.phone for lead in sheet if lead.phone]
    lead_ids = [lead.id for lead in sheet]
    job_clauses = []
    if phones:
        job_clauses.append(CallJob.phone.in_(phones))
    if lead_ids:
        job_clauses.append(CallJob.lead_id.in_(lead_ids))
    jobs = []
    if job_clauses:
        jobs = (
            db.query(CallJob)
            .filter(CallJob.organization_id == org_id, or_(*job_clauses))
            .order_by(CallJob.created_at.desc())
            .all()
        )
    job_by_tail: Dict[str, CallJob] = {}
    job_by_lead: Dict[str, CallJob] = {}
    for job in jobs:
        if job.lead_id and job.lead_id not in job_by_lead:
            job_by_lead[job.lead_id] = job
        tail = re.sub(r"\D", "", job.phone or "")[-10:]
        if tail and tail not in job_by_tail:
            job_by_tail[tail] = job

    session_ids = [job.call_session_id for job in jobs if job.call_session_id]
    sessions = {}
    if session_ids:
        for session in db.query(CallSession).filter(CallSession.id.in_(session_ids)).all():
            sessions[session.id] = session

    rows = []
    placed = 0
    failed = 0
    for lead in sheet:
        fields = lead.custom_fields if isinstance(lead.custom_fields, dict) else {}
        tail = re.sub(r"\D", "", lead.phone or "")[-10:]
        uploaded_marker = _as_naive_utc(fields.get("uploaded_at")) or _as_naive_utc(lead.created_at)

        def _job_for_this_upload(candidate):
            if not candidate or not candidate.created_at or not uploaded_marker:
                return False
            return _as_naive_utc(candidate.created_at) >= uploaded_marker

        job = job_by_lead.get(lead.id)
        if not _job_for_this_upload(job):
            job = None
        if job is None:
            by_phone = job_by_tail.get(tail)
            # A call placed before this upload is not an attempt on the extracted row.
            if _job_for_this_upload(by_phone) and (not by_phone.lead_id or by_phone.lead_id == lead.id):
                job = by_phone
        session = sessions.get(job.call_session_id) if job and job.call_session_id else None
        if job and (job.status or "").upper() in {"FAILED", "DEAD", "CANCELLED"}:
            failed += 1
            job_status = "FAILED"
        elif job:
            placed += 1
            job_status = job.status or "QUEUED"
        else:
            job_status = "UPLOADED"
        rows.append({
            "name": lead.name,
            "phone": lead.phone,
            "email": lead.email,
            "city": lead.company,
            "lead_context": lead.requirement,
            "language": lead.preferred_language or fields.get("language"),
            "jobStatus": job_status,
            "callStatus": session.status if session else None,
            "outcome": session.outcome if session else (job.last_error if job and job_status == "FAILED" else None),
            "error": job.last_error if job else None,
            "callSessionId": job.call_session_id if job else None,
            "uploadedAt": fields.get("uploaded_at") or (lead.created_at.isoformat() if lead.created_at else None),
        })

    batch_fields: Dict[str, dict] = {}
    for lead in sheet:
        fields = lead.custom_fields if isinstance(lead.custom_fields, dict) else {}
        bid = str(fields.get("batch_id") or "")
        if bid and bid not in batch_fields:
            batch_fields[bid] = fields
    file_names = [str(fields.get("file_name")) for fields in batch_fields.values() if fields.get("file_name")]
    if not file_names:
        file_name = "Excel uploads"
    elif len(file_names) == 1:
        file_name = file_names[0]
    else:
        file_name = f"{file_names[0]} + {len(file_names) - 1} more"
    rows_in_file = sum(int(fields.get("rows_in_file") or 0) for fields in batch_fields.values()) or len(rows)
    skipped = sum(int(fields.get("skipped_count") or 0) for fields in batch_fields.values())
    status = "Uploaded"
    if placed and failed:
        status = "Partial"
    elif failed and not placed:
        status = "Failed"
    elif placed:
        status = "Queued"
    return {
        "batch_id": newest_batch,
        "rows": rows,
        "confirm": {
            "fileName": file_name,
            "rowsInFile": rows_in_file,
            "extracted": len(rows),
            "placed": placed,
            "failed": failed,
            "skipped": skipped,
            "status": status,
        },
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
    from app.services.team_service import allowed_project_ids, page_allowed_for_project

    if not any(
        page_allowed_for_project(db, current_user, page, None)
        for page in ("instant-call", "instant-call-manual")
    ):
        raise HTTPException(status_code=403, detail="You do not have permission for Bulk Instant Calls.")

    jobs = (
        db.query(CallJob)
        .filter(CallJob.organization_id == org_id, CallJob.batch_id == batch_id)
        .order_by(CallJob.created_at.asc())
        .all()
    )
    allowed = allowed_project_ids(db, current_user)
    if allowed is not None:
        jobs = [j for j in jobs if j.project_id in allowed]
    if not jobs:
        raise HTTPException(status_code=404, detail="Bulk batch not found.")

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

