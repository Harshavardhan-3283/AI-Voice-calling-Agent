from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from app.core.database import get_db
from app.core.deps import get_current_user, require_client_org_id
from app.models.models import Appointment, Lead, CallSession, User
from app.schemas.schemas import AppointmentOut, AppointmentCreate, AppointmentUpdate

router = APIRouter()


def _serialize_appointment(apt: Appointment) -> AppointmentOut:
    item = AppointmentOut.model_validate(apt)
    if apt.lead:
        item.lead_name = apt.lead.name
        item.lead_phone = apt.lead.phone
        item.lead_company = apt.lead.company
        item.lead_requirement = apt.lead.requirement
    if apt.call_session:
        item.call_code = apt.call_session.call_code
        item.call_direction = apt.call_session.direction
        item.call_duration_seconds = apt.call_session.duration_seconds
        item.called_number = apt.call_session.called_number
        item.platform_source = apt.call_session.platform_source
        # Prefer denormalized field; fall back to linked call
        if not item.call_flow_source:
            item.call_flow_source = apt.call_session.call_source
    return item


@router.get("", response_model=List[AppointmentOut])
def list_appointments(
    status: Optional[str] = Query(None, description="UPCOMING, COMPLETED, CANCELLED, RESCHEDULED"),
    source: Optional[str] = Query(None, description="AI_BOOKED, AI_TRANSFERRED_HUMAN, HUMAN_FOLLOWUP"),
    project_id: Optional[str] = Query(None, description="Project filter; ALL/empty = all projects"),
    organization_id: Optional[str] = Query(None, description="Ignored — scoped from JWT"),
    call_flow: Optional[str] = Query(
        None,
        description="number | instant | NUMBER_CALL | INSTANT_AUTO | INSTANT_MANUAL"
    ),
    instant_source: Optional[str] = Query(None, description="AUTO | MANUAL (only with call_flow=instant)"),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Appointment).options(
        joinedload(Appointment.lead),
        joinedload(Appointment.call_session)
    ).order_by(Appointment.scheduled_at.desc())
    query = query.filter(Appointment.organization_id == org_id)

    from app.services.project_service import validate_project_id
    from app.services.team_service import allowed_when_unscoped

    try:
        pid = validate_project_id(db, org_id, project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found for this client")
    allowed = allowed_when_unscoped(db, current_user, pid)
    if pid:
        query = query.filter(Appointment.project_id == pid)
    elif allowed is not None:
        query = query.filter(Appointment.project_id.in_(allowed or ["__no_project_access__"]))

    if status and status != "ALL":
        query = query.filter(Appointment.status == status)

    if source and source != "ALL":
        query = query.filter(Appointment.appointment_source == source)

    appointments = query.all()

    # Filter by call-flow source (same underlying records — no duplicates)
    flow = (call_flow or "").strip().upper()
    if flow in ("NUMBER", "NUMBER_CALL", "INBOUND"):
        appointments = [
            a for a in appointments
            if (a.call_flow_source or (a.call_session.call_source if a.call_session else None)) == "NUMBER_CALL"
            or (a.call_session and a.call_session.direction == "INBOUND")
        ]
    elif flow in ("INSTANT", "INSTANT_CALL", "OUTBOUND"):
        allowed = {"INSTANT_AUTO", "INSTANT_MANUAL"}
        sub = (instant_source or "").strip().upper()
        if sub == "AUTO":
            allowed = {"INSTANT_AUTO"}
        elif sub == "MANUAL":
            allowed = {"INSTANT_MANUAL"}
        appointments = [
            a for a in appointments
            if (a.call_flow_source or (a.call_session.call_source if a.call_session else None)) in allowed
        ]
    elif flow in ("NUMBER_CALL", "INSTANT_AUTO", "INSTANT_MANUAL"):
        appointments = [
            a for a in appointments
            if (a.call_flow_source or (a.call_session.call_source if a.call_session else None)) == flow
        ]

    return [_serialize_appointment(apt) for apt in appointments]


@router.post("", response_model=AppointmentOut)
def create_appointment(
    payload: AppointmentCreate,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    call_flow_source = None
    project_id = payload.project_id
    if payload.call_session_id:
        linked = db.query(CallSession).filter(
            CallSession.id == payload.call_session_id,
            CallSession.organization_id == org_id,
        ).first()
        if not linked:
            raise HTTPException(status_code=404, detail="Call session not found for this client")
        call_flow_source = linked.call_source
        project_id = project_id or linked.project_id
    if not project_id:
        lead_row = db.query(Lead).filter(Lead.id == payload.lead_id, Lead.organization_id == org_id).first()
        project_id = lead_row.project_id if lead_row else None
    from app.services.project_service import resolve_write_project_id
    from app.services.team_service import allowed_when_unscoped, page_allowed_for_project

    try:
        project_id = resolve_write_project_id(db, org_id, project_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    allowed_when_unscoped(db, current_user, project_id)
    if not any(
        page_allowed_for_project(db, current_user, page, project_id)
        for page in ("appointments", "appointments-number", "appointments-instant")
    ):
        raise HTTPException(status_code=403, detail="You do not have access to appointments for this project.")

    linked_lead = None
    if payload.lead_id:
        linked_lead = db.query(Lead).filter(
            Lead.id == payload.lead_id,
            Lead.organization_id == org_id,
        ).first()
        if not linked_lead:
            raise HTTPException(status_code=404, detail="Lead not found for this organization")

    apt = Appointment(
        organization_id=org_id,
        project_id=project_id,
        lead_id=payload.lead_id,
        call_session_id=payload.call_session_id,
        title=payload.title,
        scheduled_at=payload.scheduled_at,
        status=payload.status,
        appointment_source=payload.appointment_source,
        call_flow_source=call_flow_source,
        notes=payload.notes,
        location_or_link=payload.location_or_link
    )
    db.add(apt)
    db.commit()
    db.refresh(apt)

    if linked_lead:
        linked_lead.status = "APPOINTMENT_BOOKED"
        db.commit()

    apt = db.query(Appointment).options(
        joinedload(Appointment.lead),
        joinedload(Appointment.call_session)
    ).filter(Appointment.id == apt.id).first()
    return _serialize_appointment(apt)


@router.put("/{apt_id}", response_model=AppointmentOut)
def update_appointment(
    apt_id: str,
    payload: AppointmentUpdate,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    apt = db.query(Appointment).options(
        joinedload(Appointment.lead),
        joinedload(Appointment.call_session)
    ).filter(Appointment.id == apt_id, Appointment.organization_id == org_id).first()
    if not apt:
        raise HTTPException(status_code=404, detail="Appointment not found")
    from app.services.team_service import allowed_when_unscoped, page_allowed_for_project

    apt_pid = apt.project_id or (apt.call_session.project_id if apt.call_session else None)
    if apt_pid:
        allowed_when_unscoped(db, current_user, apt_pid)
    if not any(
        page_allowed_for_project(db, current_user, page, apt_pid)
        for page in ("appointments", "appointments-number", "appointments-instant")
    ):
        raise HTTPException(status_code=403, detail="You do not have access to appointments for this project.")

    if payload.title is not None:
        apt.title = payload.title
    if payload.scheduled_at is not None:
        apt.scheduled_at = payload.scheduled_at
    if payload.status is not None:
        apt.status = payload.status
    if payload.appointment_source is not None:
        apt.appointment_source = payload.appointment_source
    if payload.notes is not None:
        apt.notes = payload.notes
    if payload.location_or_link is not None:
        apt.location_or_link = payload.location_or_link

    db.commit()
    db.refresh(apt)

    return _serialize_appointment(apt)
