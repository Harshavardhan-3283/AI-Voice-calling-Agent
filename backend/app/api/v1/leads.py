from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from app.core.database import get_db
from app.core.deps import require_client_org_id
from app.models.models import Lead, CallSession, Appointment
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
):
    query = db.query(Lead).options(
        joinedload(Lead.call_sessions),
        joinedload(Lead.appointments)
    ).filter(Lead.organization_id == org_id).order_by(Lead.created_at.desc())

    from app.services.project_service import validate_project_id

    try:
        pid = validate_project_id(db, org_id, project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found for this client")
    if pid:
        query = query.filter(Lead.project_id == pid)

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
        custom_fields=payload.custom_fields
    )
    db.add(lead)
    db.commit()
    db.refresh(lead)
    
    out = LeadOut.model_validate(lead)
    out.total_calls_count = 0
    out.has_appointment = False
    return out

@router.get("/{lead_id}", response_model=LeadOut)
def get_lead(
    lead_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    lead = db.query(Lead).options(
        joinedload(Lead.call_sessions),
        joinedload(Lead.appointments)
    ).filter(Lead.id == lead_id, Lead.organization_id == org_id).first()
    
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
        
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
):
    lead = db.query(Lead).options(
        joinedload(Lead.call_sessions).joinedload(CallSession.intelligence),
        joinedload(Lead.appointments)
    ).filter(Lead.id == lead_id, Lead.organization_id == org_id).first()
    
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
        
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
    platform_source: Optional[str] = "Manual Dialer"
    event_id: Optional[str] = None  # Client-side idempotency for double-submit

@router.post("/instant-call")
async def trigger_instant_lead_call(
    payload: InstantCallPayload,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    """
    Manual Instant Call: validates lead, saves to PostgreSQL, triggers outgoing AI call.
    Organization is always taken from the JWT — body organization_id is ignored if spoofed.
    """
    from app.core.validation import normalize_email, normalize_phone, require_non_empty
    from app.services.lead_orchestrator import lead_orchestrator

    if payload.organization_id and payload.organization_id not in ("", org_id):
        raise HTTPException(status_code=403, detail="Cannot place calls for another organization")

    try:
        require_non_empty(payload.name, "Lead name")
        normalize_phone(payload.phone, required=True)
        if payload.email and str(payload.email).strip():
            normalize_email(payload.email, required=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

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
        status = 409 if result.get("voice_platform_status") in (403, 409) else 502
        raise HTTPException(status_code=status, detail=result.get("error"))
    return result

class BulkImportPayload(BaseModel):
    leads: List[dict]
    queue_calls: bool = False  # when true, mark leads for outbound (respect concurrency)
    batch_id: Optional[str] = None
    project_id: Optional[str] = None

@router.post("/bulk-import")
def bulk_import_leads(
    payload: BulkImportPayload,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    """
    Bulk imports leads into SQL (+ Firestore sync).
    When queue_calls=True, creates persistent CallJob rows; the backend worker
    enforces Organization.concurrency_limit — never the frontend.
    """
    import uuid, time, re
    from app.core.firebase import get_firestore_client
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

    from app.services.project_service import resolve_write_project_id

    try:
        bulk_project_id = resolve_write_project_id(db, org_id, payload.project_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    now = datetime.now(timezone.utc)
    fs = get_firestore_client()
    batch_id = payload.batch_id or f"batch_{org_id}_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    concurrency = max(1, int(org.concurrency_limit or 5))
    in_flight = (
        db.query(CallJob)
        .filter(CallJob.organization_id == org_id, CallJob.status.in_(["QUEUED", "RUNNING"]))
        .count()
    )

    created_count = 0
    skipped_dup = 0
    invalid = 0
    queued_for_call = 0
    invalid_rows: List[dict] = []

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

        existing = db.query(Lead).filter(
            Lead.phone == phone, Lead.organization_id == org_id, Lead.project_id == bulk_project_id
        ).first()
        if existing:
            skipped_dup += 1
            lead_for_queue = existing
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
                custom_fields={
                    "notes": item.get("notes") or item.get("requirement") or "General Inquiry",
                    "batch_id": batch_id,
                    "bulk_row": idx + 1,
                },
                created_at=now,
                updated_at=now,
            )
            db.add(lead_for_queue)
            created_count += 1
            if fs:
                try:
                    fs.collection("leads").document(lead_id).set({
                        "id": lead_id,
                        "organization_id": org_id,
                        "name": name,
                        "phone": phone,
                        "email": lead_for_queue.email,
                        "status": lead_for_queue.status,
                        "batch_id": batch_id,
                        "created_at": now.isoformat(),
                    })
                except Exception:
                    pass

        if payload.queue_calls:
            db.flush()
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
                },
            )
            if res.get("success") and not res.get("duplicate"):
                queued_for_call += 1

    db.commit()
    return {
        "success": True,
        "batch_id": batch_id,
        "imported_count": created_count,
        "skipped_duplicates": skipped_dup,
        "invalid_count": invalid,
        "invalid_rows": invalid_rows[:50],
        "queued_for_call": queued_for_call,
        "concurrency_limit": concurrency,
        "in_flight_jobs": in_flight,
        "total_submitted": len(payload.leads),
        "message": (
            f"Imported {created_count} leads (batch {batch_id}). "
            f"Duplicates skipped: {skipped_dup}. Invalid: {invalid}. "
            f"Jobs queued: {queued_for_call} (worker concurrency={concurrency})."
        ),
    }

