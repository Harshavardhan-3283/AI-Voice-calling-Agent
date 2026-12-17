import os
import time
import uuid
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks, Header, Request, status
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.config import settings
from app.core.deps import require_client_org_id, get_current_user
from app.models.models import (
    Application, CallSession, ConversationMessage, CallOutcomeIntelligence, Appointment, Organization, User
)
from app.services.lead_orchestrator import lead_orchestrator
from app.services.platform_permissions import assert_website_integrations_enabled

router = APIRouter(tags=["Website Form Applications"])

class FormSubmissionPayload(BaseModel):
    api_key: Optional[str] = None
    organization_id: Optional[str] = None
    project_id: Optional[str] = None
    customer_name: str
    phone: str
    email: Optional[str] = None
    form_name: Optional[str] = "Website Contact Us Form"
    source_url: Optional[str] = "https://client-website.com/contact"
    platform_source: Optional[str] = None  # Website, Meta Ads, Google Ads, Zoho, HubSpot, etc.
    event_id: Optional[str] = None  # Stable idempotency key for webhook retries
    form_data: Optional[Dict[str, Any]] = {
        "budget": "₹1.2 - ₹1.5 Cr",
        "requirement": "3BHK Luxury Unit Consultation",
        "notes": "Looking for immediate appointment and brochure"
    }
    auto_call: Optional[bool] = True

@router.get("")
def list_applications(
    status: Optional[str] = Query(None),
    project_id: Optional[str] = Query(None, description="Project filter; ALL/empty = all projects"),
    organization_id: Optional[str] = Query(None, description="Ignored — scoped from JWT"),
    limit: int = Query(50),
    offset: int = Query(0),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """
    Returns a clean list of incoming website form submissions with AI call status and outcomes.
    """
    query = db.query(Application).options(
        joinedload(Application.call_session),
        joinedload(Application.organization)
    ).order_by(Application.submitted_at.desc())
    query = query.filter(Application.organization_id == org_id)

    from app.services.project_service import validate_project_id
    from app.services.team_service import allowed_when_unscoped, page_allowed_for_project

    try:
        pid = validate_project_id(db, org_id, project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found for this client")
    allowed = allowed_when_unscoped(db, current_user, pid)
    if not any(page_allowed_for_project(db, current_user, p, pid) for p in ("instant-call-form", "api-key")):
        raise HTTPException(status_code=403, detail="You do not have permission to view form submissions.")
    if pid:
        query = query.filter(Application.project_id == pid)
    elif allowed is not None:
        query = query.filter(Application.project_id.in_(allowed or ["__none__"]))

    if status and status != "ALL":
        query = query.filter(Application.ai_call_status == status)
        
    apps = query.offset(offset).limit(limit).all()
    
    result = []
    for a in apps:
        item = {
            "id": a.id,
            "organization_id": a.organization_id,
            "project_id": a.project_id,
            "organization_name": a.organization.name if a.organization else "Client",
            "customer_name": a.customer_name,
            "phone": a.phone,
            "email": a.email,
            "form_name": a.form_name,
            "source_url": a.source_url,
            "form_data": a.form_data,
            "ai_call_status": a.ai_call_status,
            "call_outcome": a.call_outcome,
            "call_session_id": a.call_session_id,
            "submitted_at": a.submitted_at.isoformat() if a.submitted_at else None,
            "call_code": a.call_session.call_code if a.call_session else None,
            "duration_seconds": a.call_session.duration_seconds if a.call_session else None,
        }
        result.append(item)
    return result

@router.get("/api-key/info")
def get_client_api_key_info(
    organization_id: Optional[str] = Query(None, description="Ignored — scoped from JWT"),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
) -> Dict[str, Any]:
    """
    Returns client's API Key and ready-to-use HTML/JavaScript/cURL integration snippets.
    """
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    assert_website_integrations_enabled(org)

    if not org.api_key:
        org.api_key = f"kn_live_{uuid.uuid4().hex}"
        db.commit()

    endpoint_url = "http://localhost:8000/api/v1/applications/submit"

    return {
        "organization_id": org.id,
        "organization_name": org.name,
        "api_key": org.api_key,
        "endpoint_url": endpoint_url,
        "integration_guides": {
            "html_form": f"""<!-- 1. Simple HTML Contact Form Integration -->
<form action="{endpoint_url}" method="POST">
  <input type="hidden" name="api_key" value="{org.api_key}" />
  <input type="text" name="customer_name" placeholder="Full Name" required />
  <input type="tel" name="phone" placeholder="+91 98480 12345" required />
  <input type="email" name="email" placeholder="name@example.com" />
  <input type="text" name="requirement" placeholder="3BHK Flat / GST Advisory / Consultation" />
  <button type="submit">Submit & Connect with Telugu AI</button>
</form>""",
            "javascript_fetch": f"""// 2. JavaScript / React / Webflow Form Submission
async function handleWebsiteFormSubmit(event) {{
  event.preventDefault();
  const payload = {{
    customer_name: document.getElementById('name').value,
    phone: document.getElementById('phone').value,
    email: document.getElementById('email').value,
    form_name: "Website Contact Us Form",
    source_url: window.location.href,
    form_data: {{
      notes: document.getElementById('message').value,
      service_interest: document.getElementById('service').value
    }}
  }};

  const response = await fetch('{endpoint_url}', {{
    method: 'POST',
    headers: {{
      'Content-Type': 'application/json',
      'X-API-Key': '{org.api_key}'
    }},
    body: JSON.stringify(payload)
  }});

  const result = await response.json();
  console.log('Lead submitted and AI Call placed:', result);
}}""",
            "curl": f"""# 3. cURL Webhook Test
curl -X POST "{endpoint_url}" \\
  -H "Content-Type: application/json" \\
  -H "X-API-Key: {org.api_key}" \\
  -d '{{"customer_name": "Suresh Goud", "phone": "+919848034567", "form_name": "Website Contact Us Form", "form_data": {{"budget": "₹1.5 Cr", "notes": "Interested in site visit"}}}}'"""
        }
    }

@router.post("/api-key/regenerate")
def regenerate_api_key(
    organization_id: Optional[str] = Query(None, description="Ignored — scoped from JWT"),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
) -> Dict[str, Any]:
    """
    Regenerates a new secure API Key for the client's website form integration.
    """
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    assert_website_integrations_enabled(org)

    org.api_key = f"kn_live_{uuid.uuid4().hex}"
    db.commit()
    db.refresh(org)
    return {
        "success": True,
        "api_key": org.api_key,
        "message": "New API Key generated successfully."
    }

@router.get("/{application_id}")
def get_application_details(
    application_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
) -> Dict[str, Any]:
    """
    Returns full details of an application, including submitted form fields and the linked AI call.
    """
    app_record = db.query(Application).filter(
        Application.id == application_id,
        Application.organization_id == org_id,
    ).first()
    if not app_record:
        raise HTTPException(status_code=404, detail="Application not found")
        
    call_data = None
    if app_record.call_session_id:
        call = db.query(CallSession).options(
            joinedload(CallSession.messages),
            joinedload(CallSession.intelligence),
            joinedload(CallSession.appointments)
        ).filter(CallSession.id == app_record.call_session_id).first()
        
        if call:
            call_data = {
                "id": call.id,
                "call_code": call.call_code,
                "status": call.status,
                "outcome": call.outcome,
                "duration_seconds": call.duration_seconds,
                "ai_speaking_seconds": call.ai_speaking_seconds,
                "customer_speaking_seconds": call.customer_speaking_seconds,
                "started_at": call.started_at.isoformat() if call.started_at else None,
                "recording_url": f"/api/v1/calls/{call.id}/recording" if (call.recording or call.voice_call_id) else None,
                "messages": [
                    {
                        "id": m.id,
                        "speaker": m.speaker,
                        "text": m.text,
                        "translation_en": m.translation_en,
                        "start_time": m.start_time,
                        "end_time": m.end_time
                    }
                    for m in (call.messages or [])
                ],
                "intelligence": {
                    "summary": call.intelligence.summary if call.intelligence else None,
                    "customer_intent": call.intelligence.customer_intent if call.intelligence else None,
                    "lead_quality": call.intelligence.lead_quality if call.intelligence else None,
                    "budget": call.intelligence.budget if call.intelligence else None,
                    "timeline": call.intelligence.timeline if call.intelligence else None,
                    "sentiment": call.intelligence.sentiment if call.intelligence else None,
                    "key_topics": call.intelligence.key_topics if call.intelligence else [],
                    "next_action": call.intelligence.next_action if call.intelligence else None
                } if call.intelligence else None,
                "appointment": {
                    "id": call.appointments[0].id,
                    "title": call.appointments[0].title,
                    "scheduled_at": call.appointments[0].scheduled_at.isoformat(),
                    "status": call.appointments[0].status
                } if call.appointments else None
            }
            
    return {
        "id": app_record.id,
        "customer_name": app_record.customer_name,
        "phone": app_record.phone,
        "email": app_record.email,
        "form_name": app_record.form_name,
        "source_url": app_record.source_url,
        "form_data": app_record.form_data,
        "ai_call_status": app_record.ai_call_status,
        "call_outcome": app_record.call_outcome,
        "submitted_at": app_record.submitted_at.isoformat() if app_record.submitted_at else None,
        "call_session": call_data
    }

@router.post("/submit")
async def submit_website_form(
    payload: FormSubmissionPayload,
    background_tasks: BackgroundTasks,
    x_api_key: Optional[str] = Header(None),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Website Form Ingestion Webhook:
    When a customer submits a form on the website using their API Key, this endpoint:
    1. Validates API Key & links to the specific client organization
    2. Creates Application in CRM (PostgreSQL)
    3. Automatically triggers the configured Telugu AI Voice Agent to call the customer immediately
    """
    now = datetime.now(timezone.utc)
    app_id = f"app_{int(time.time())}_{uuid.uuid4().hex[:4]}"

    # Resolve organization ONLY from a verified client API key (no default-org fallback)
    effective_api_key = (x_api_key or payload.api_key or "").strip()
    if not effective_api_key:
        raise HTTPException(
            status_code=401,
            detail="API key required. Pass X-API-Key header or api_key in the body.",
        )

    key_rec = None
    matched_org = db.query(Organization).filter(Organization.api_key == effective_api_key).first()
    if not matched_org:
        from app.services.api_key_service import verify_api_key

        key_rec, key_err = verify_api_key(db, effective_api_key)
        if key_rec:
            matched_org = db.query(Organization).filter(Organization.id == key_rec.organization_id).first()
        elif key_err:
            raise HTTPException(status_code=401, detail=key_err)
    if not matched_org:
        raise HTTPException(status_code=401, detail="Invalid or revoked API key")
    if (matched_org.status or "ACTIVE").upper() != "ACTIVE":
        raise HTTPException(status_code=403, detail="Client account is deactivated")
    if not getattr(matched_org, "is_access_approved", True):
        raise HTTPException(
            status_code=403,
            detail="Subscription access pending administrator approval.",
        )
    assert_website_integrations_enabled(matched_org)
    org_id = matched_org.id

    clean_phone = payload.phone.strip()
    if not clean_phone:
        raise HTTPException(status_code=400, detail="phone is required")
    if not clean_phone.startswith("+") and len(clean_phone) == 10:
        clean_phone = f"+91{clean_phone}"
    if len(clean_phone.replace("+", "").replace(" ", "")) < 10:
        raise HTTPException(status_code=400, detail="Invalid phone number")
    if not (payload.customer_name or "").strip():
        raise HTTPException(status_code=400, detail="customer_name is required")

    platform = payload.platform_source or payload.form_name or "Website Contact Form"
    # Stable idempotency key: client event_id OR hash of org+phone+form+rounded minute
    event_id = payload.event_id or f"evt_{org_id}_{clean_phone}_{payload.form_name}_{int(now.timestamp()) // 60}"

    # Prevent duplicate calls from webhook retries
    existing_app = db.query(Application).filter(Application.event_id == event_id).first()
    if existing_app:
        return {
            "success": True,
            "duplicate": True,
            "application_id": existing_app.id,
            "call_id": existing_app.call_session_id,
            "customer_name": existing_app.customer_name,
            "phone": existing_app.phone,
            "ai_call_status": existing_app.ai_call_status,
            "call_outcome": existing_app.call_outcome,
            "message": "Duplicate form event ignored — existing application returned"
        }

    from app.services.project_service import resolve_write_project_id

    requested_pid = (payload.project_id or (payload.form_data or {}).get("project_id") or "").strip() or None
    bound_pid = getattr(key_rec, "project_id", None) if key_rec else None
    if bound_pid:
        if requested_pid and requested_pid != bound_pid:
            raise HTTPException(
                status_code=403,
                detail="This API key is scoped to a specific project and cannot submit applications to another project.",
            )
        target_pid = bound_pid
    else:
        target_pid = requested_pid

    try:
        resolved_project_id = resolve_write_project_id(db, org_id, target_pid)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    new_app = Application(
        id=app_id,
        organization_id=org_id,
        project_id=resolved_project_id,
        customer_name=payload.customer_name,
        phone=clean_phone,
        email=payload.email or f"{payload.customer_name.lower().replace(' ', '.')}@example.com",
        form_name=payload.form_name,
        source_url=payload.source_url,
        form_data=payload.form_data or {},
        platform_source=platform,
        event_id=event_id,
        ai_call_status="TRIGGERED" if payload.auto_call else "RECEIVED",
        call_outcome="PENDING",
        submitted_at=now,
        created_at=now
    )
    db.add(new_app)
    db.commit()

    call_res: Dict[str, Any] = {}
    calling_blocked: Optional[str] = None
    # Website form submissions dial immediately as Attempt 1. Simulate keeps auto_call false.
    if payload.auto_call is not False:
        from app.services.plan_quota_service import assert_org_can_place_calls
        from app.services.project_service import assert_project_callable
        from app.services.training_context import assert_project_training_complete
        from app.services import voice_service_client as voice_service

        # Persist the form lead always; block only the outbound AI dial when expired/exhausted/paused.
        try:
            assert_project_callable(db, org_id, resolved_project_id)
            assert_project_training_complete(db, matched_org, resolved_project_id)
            assert_org_can_place_calls(db, matched_org)
            lead_notes = f"Submitted {payload.form_name}. " + " ".join(
                [f"{k}: {v}" for k, v in (payload.form_data or {}).items()]
            )
            if voice_service.is_enabled():
                from app.api.v1.leads import InstantCallPayload, place_instant_call

                instant = InstantCallPayload(
                    name=payload.customer_name,
                    phone=clean_phone,
                    project_id=resolved_project_id,
                    email=payload.email,
                    city=(payload.form_data or {}).get("city", "Hyderabad"),
                    lead_context=lead_notes,
                    target_goal="Book Site Visit",
                    organization_id=org_id,
                    call_source="INSTANT_AUTO",
                    call_type="form_submission",
                    platform_source=platform,
                    event_id=f"call_{event_id}",
                    form_submission_id=app_id,
                    consent_given=True,
                    consent_text="Submitted via website form API integration",
                    consent_captured_by=platform,
                    form_fields={str(k): str(v) for k, v in (payload.form_data or {}).items()},
                )
                call_res = await place_instant_call(instant, db, org_id)
                if call_res.get("call_id"):
                    new_app.call_session_id = call_res["call_id"]
                    new_app.call_outcome = call_res.get("outcome") or "PENDING"
                    new_app.ai_call_status = "QUEUED" if str(call_res.get("status", "")).lower() in ("queued", "ringing") else "TRIGGERED"
                    db.commit()
            else:
                call_res = await lead_orchestrator.execute_instant_lead_call(
                    db_sql=db,
                    name=payload.customer_name,
                    phone=clean_phone,
                    email=payload.email,
                    city=(payload.form_data or {}).get("city", "Hyderabad"),
                    lead_context=lead_notes,
                    target_goal="Book Site Visit",
                    voice_speaker="pavithra",
                    dialect="Telugu (Standard)",
                    organization_id=org_id,
                    project_id=resolved_project_id,
                    source=platform,
                    call_source="INSTANT_AUTO",
                    direction="OUTBOUND",
                    platform_source=platform,
                    form_submission_id=app_id,
                    idempotency_key=f"call_{event_id}",
                    book_appointment=True,
                )
                if call_res.get("call_id"):
                    new_app.call_session_id = call_res["call_id"]
                    new_app.call_outcome = call_res.get("outcome", "APPOINTMENT_BOOKED")
                    new_app.ai_call_status = "COMPLETED"
                    db.commit()
        except HTTPException as he:
            calling_blocked = str(he.detail)
            new_app.ai_call_status = "BLOCKED"
            new_app.call_outcome = "SUBSCRIPTION_BLOCKED"
            db.commit()

    return {
        "success": True,
        "duplicate": False,
        "application_id": app_id,
        "event_id": event_id,
        "call_id": call_res.get("call_id"),
        "customer_name": payload.customer_name,
        "phone": clean_phone,
        "platform_source": platform,
        "call_source": "INSTANT_AUTO",
        "ai_call_status": new_app.ai_call_status,
        "call_code": call_res.get("call_code"),
        "appointment_id": call_res.get("appointment_id"),
        "appointment_time": call_res.get("appointment_time"),
        "calling_blocked": bool(calling_blocked),
        "calling_block_reason": calling_blocked,
        "message": (
            f"Website form received for {payload.customer_name}. AI call blocked: {calling_blocked}"
            if calling_blocked
            else (
                f"Website form received for {payload.customer_name}. Instant Auto call triggered."
                if payload.auto_call
                else f"Website form received for {payload.customer_name}. Lead saved (auto_call disabled)."
            )
        ),
    }

def _require_simulate_admin_org_id(
    request: Request,
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
) -> str:
    """Require a platform admin JWT or client admin JWT with access to org_id."""
    from app.services.auth_service import decode_access_token

    auth_header = request.headers.get("authorization", "")
    if "Bearer " in auth_header:
        try:
            payload = decode_access_token(auth_header.split("Bearer ", 1)[1].strip())
            if payload.get("type") == "admin_access":
                if (payload.get("role") or "").upper() in ("SUPER_ADMIN", "ADMIN"):
                    return org_id
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Admin privileges required",
                )
        except HTTPException:
            raise
        except Exception:
            pass

    if (current_user.role or "").upper() not in ("ADMIN", "SUPER_ADMIN"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return org_id


@router.post("/simulate")
async def simulate_incoming_website_form(
    organization_id: Optional[str] = Query(None),
    org_id: str = Depends(_require_simulate_admin_org_id),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Dev helper: simulate a website form submit.
    Requires an admin JWT with access to the target organization.
    """
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    if not org.api_key:
        raise HTTPException(status_code=400, detail="Organization API key is not configured")
    effective_key = org.api_key

    sample_leads = [
        {"name": "Ananya Sharma", "phone": "+919848011234", "email": "ananya.s@gmail.com", "form": "Luxury Villa Pre-Booking Form", "budget": "₹2.2 Cr", "unit": "4BHK Villa Gachibowli"},
        {"name": "Karthik Varma", "phone": "+919848099887", "email": "karthik.v@outlook.com", "form": "Commercial Office Space Inquiry", "budget": "₹3.5 Cr", "unit": "5,000 sq.ft HITEC City"},
        {"name": "Manoj Kumar", "phone": "+919848055443", "email": "manoj.k@gmail.com", "form": "Website 3BHK Inquiry Form", "budget": "₹1.15 Cr", "unit": "3BHK Kokapet Flat"},
        {"name": "Srinivas Raju", "phone": "+919848077665", "email": "srinivas.raju@gmail.com", "form": "Corporate Tax & GST Consultation Form", "budget": "₹50,000/yr", "unit": "Annual GST Audit & Filing"},
        {"name": "Dr. Praneeth Reddy", "phone": "+919848033221", "email": "dr.praneeth@clinic.com", "form": "Specialist Doctor Consultation Form", "budget": "₹1,500", "unit": "Cardiology Consultation"}
    ]
    import random
    picked = random.choice(sample_leads)

    payload = FormSubmissionPayload(
        organization_id=org.id,
        api_key=effective_key,
        customer_name=picked["name"],
        phone=picked["phone"],
        email=picked["email"],
        form_name=picked["form"],
        source_url="https://client-portal.com/inquiry",
        form_data={
            "budget": picked["budget"],
            "unit_requirement": picked["unit"],
            "preferred_contact_time": "Immediate / Evening",
            "message": "Interested in direct consultation and booking details"
        },
        auto_call=False,  # never place live calls from simulate in automated flows
    )
    from fastapi import BackgroundTasks
    return await submit_website_form(
        payload=payload,
        background_tasks=BackgroundTasks(),
        x_api_key=effective_key,
        db=db,
    )
