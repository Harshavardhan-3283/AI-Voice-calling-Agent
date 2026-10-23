from datetime import datetime, timedelta, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from app.core.database import get_db
from app.core.deps import get_current_user, require_client_org_id
from app.models.models import CallSession, ConversationMessage, CallRecording, CallOutcomeIntelligence, Lead, Application, User
from app.schemas.schemas import (
    CallSessionOut, CallSessionDetailOut, ConversationMessageOut,
    SignedRecordingUrlOut, FormSubmissionDetails
)

router = APIRouter()


def _owned_call(db: Session, call_id: str, org_id: str) -> CallSession:
    call = db.query(CallSession).options(
        joinedload(CallSession.lead),
        joinedload(CallSession.messages),
        joinedload(CallSession.recording),
        joinedload(CallSession.intelligence),
    ).filter(
        ((CallSession.id == call_id) | (CallSession.call_code == call_id))
        & (CallSession.organization_id == org_id)
    ).first()
    if not call:
        raise HTTPException(status_code=404, detail="Call session not found")
    return call


def _serialize_call(c: CallSession) -> CallSessionOut:
    item = CallSessionOut.model_validate(c)
    if c.lead:
        item.lead_name = c.lead.name
        item.lead_phone = c.lead.phone
        item.lead_company = c.lead.company
        item.lead_requirement = c.lead.requirement
    if getattr(c, "project", None):
        item.project_name = c.project.name
    return item


@router.get("", response_model=List[CallSessionOut])
def list_calls(
    status: Optional[str] = Query(None, description="Filter by AI status"),
    project_id: Optional[str] = Query(None, description="Project workspace filter; ALL/empty = all projects"),
    organization_id: Optional[str] = Query(None, description="Ignored — scoped from JWT"),
    search: Optional[str] = Query(None, description="Search lead name, phone, or call code"),
    direction: Optional[str] = Query(None, description="INBOUND | OUTBOUND"),
    call_source: Optional[str] = Query(None, description="NUMBER_CALL | INSTANT_AUTO | INSTANT_MANUAL"),
    outcome: Optional[str] = Query(None, description="Filter by call outcome"),
    date_from: Optional[str] = Query(None, description="ISO date YYYY-MM-DD"),
    date_to: Optional[str] = Query(None, description="ISO date YYYY-MM-DD"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    query = db.query(CallSession).options(joinedload(CallSession.lead), joinedload(CallSession.project)).order_by(CallSession.started_at.desc())
    query = query.filter(CallSession.organization_id == org_id)

    from app.services.project_service import validate_project_id

    try:
        pid = validate_project_id(db, org_id, project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found for this client")
    if pid:
        query = query.filter(CallSession.project_id == pid)

    if direction and direction != "ALL":
        query = query.filter(CallSession.direction == direction.upper())

    if call_source and call_source != "ALL":
        # Support comma-separated sources e.g. INSTANT_AUTO,INSTANT_MANUAL
        sources = [s.strip().upper() for s in call_source.split(",") if s.strip()]
        if len(sources) == 1:
            query = query.filter(CallSession.call_source == sources[0])
        elif len(sources) > 1:
            query = query.filter(CallSession.call_source.in_(sources))

    if outcome and outcome != "ALL":
        query = query.filter(CallSession.outcome.ilike(f"%{outcome}%"))

    if status and status != "ALL":
        query = query.filter(CallSession.status.ilike(f"%{status}%"))

    # Date filters use calendar dates (YYYY-MM-DD). Compare as naive UTC midnight
    # so SQLite / Postgres both include the full monthly or yearly range.
    if date_from:
        try:
            day = date_from[:10]
            start = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=None)
            query = query.filter(CallSession.started_at >= start)
        except ValueError:
            pass

    if date_to:
        try:
            day = date_to[:10]
            # inclusive end-of-day → next midnight exclusive
            end = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=None) + timedelta(days=1)
            query = query.filter(CallSession.started_at < end)
        except ValueError:
            pass

    if search:
        search_pattern = f"%{search}%"
        query = query.outerjoin(CallSession.lead).filter(
            (CallSession.call_code.ilike(search_pattern)) |
            (Lead.name.ilike(search_pattern)) |
            (Lead.phone.ilike(search_pattern)) |
            (CallSession.called_number.ilike(search_pattern)) |
            (CallSession.platform_source.ilike(search_pattern))
        )

    calls = query.offset(offset).limit(limit).all()
    return [_serialize_call(c) for c in calls]


@router.get("/{call_id}", response_model=CallSessionDetailOut)
def get_call_details(
    call_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    call = _owned_call(db, call_id, org_id)

    detail = CallSessionDetailOut.model_validate(call)
    if call.lead:
        detail.lead_name = call.lead.name
        detail.lead_phone = call.lead.phone
        detail.lead_company = call.lead.company
        detail.lead_requirement = call.lead.requirement

    # Instant Auto / Manual → attach submitted form details (replaces AI Summary in UI)
    if (call.call_source or "").upper() in ("INSTANT_AUTO", "INSTANT_MANUAL"):
        app = None
        if call.form_submission_id:
            app = db.query(Application).filter(Application.id == call.form_submission_id).first()
        if not app:
            app = db.query(Application).filter(Application.call_session_id == call.id).first()

        custom = (call.lead.custom_fields if call.lead and call.lead.custom_fields else {}) or {}
        form_data = dict(app.form_data) if app and app.form_data else {}
        # Merge lead custom fields for Manual dialer submissions
        for k, v in custom.items():
            form_data.setdefault(k, v)

        detail.form_submission = FormSubmissionDetails(
            application_id=app.id if app else None,
            form_name=(app.form_name if app else None) or (
                "Manual Dialer Form" if call.call_source == "INSTANT_MANUAL" else call.platform_source
            ),
            platform_source=call.platform_source or (app.platform_source if app else None),
            source_url=app.source_url if app else None,
            customer_name=(app.customer_name if app else None) or (call.lead.name if call.lead else None),
            phone=(app.phone if app else None) or (call.lead.phone if call.lead else None),
            email=(app.email if app else None) or (call.lead.email if call.lead else None),
            city=form_data.get("city") or (call.lead.company if call.lead else None),
            requirement=(
                form_data.get("requirement")
                or form_data.get("inquiry")
                or form_data.get("notes")
                or (call.lead.requirement if call.lead else None)
            ),
            target_goal=form_data.get("target_goal") or custom.get("target_goal"),
            form_data=form_data,
            submitted_at=app.submitted_at if app else (call.lead.created_at if call.lead else None),
            call_source=call.call_source,
        )

    return detail


@router.get("/{call_id}/recording", response_model=SignedRecordingUrlOut)
def get_secure_recording_url(
    call_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    call = _owned_call(db, call_id, org_id)
    if not call.recording:
        raise HTTPException(status_code=404, detail="No recording found for this call")

    expires = datetime.now(timezone.utc) + timedelta(minutes=60)
    from app.services.recording_tokens import create_recording_token

    token = create_recording_token(call.recording.id, int(expires.timestamp()))

    return SignedRecordingUrlOut(
        recording_id=call.recording.id,
        call_session_id=call.id,
        download_url=f"/api/v1/storage/recordings/{call.recording.id}/download?token={token}",
        playback_url=f"/api/v1/storage/recordings/{call.recording.id}/stream?token={token}",
        expires_at=expires,
        format=call.recording.format,
        duration_seconds=call.recording.duration_seconds
    )


@router.get("/{call_id}/transcript", response_model=List[ConversationMessageOut])
def get_call_transcript(
    call_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    call = _owned_call(db, call_id, org_id)
    return [ConversationMessageOut.model_validate(m) for m in call.messages]
