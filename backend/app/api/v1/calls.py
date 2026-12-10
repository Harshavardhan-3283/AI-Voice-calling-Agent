import re
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import exists, func, or_
from sqlalchemy.orm import Session, joinedload
from app.core.database import get_db
from app.core.deps import get_current_user, require_client_org_id
from app.models.models import CallSession, ConversationMessage, CallRecording, CallOutcomeIntelligence, Lead, Application, User, FollowUpMessage, Appointment
from app.schemas.schemas import (
    CallSessionOut, CallSessionDetailOut, ConversationMessageOut,
    SignedRecordingUrlOut, FormSubmissionDetails, WhatsAppDispatchDetails
)

router = APIRouter()


_FINAL_VOICE_STATUSES = {"completed", "failed", "busy", "no-answer", "no_answer", "blocked", "cancelled"}


def _snapshot_needs_transcript(call: CallSession) -> bool:
    """A completion event used to save every line again at 0s, 3s, 6s.

    Those copies have no voice turn id. Keep reading the voice service until
    the call's lines are the timed ones.
    """
    if not call.voice_call_id or int(call.duration_seconds or 0) <= 0:
        return False
    prefix = f"voice_{call.id}_"
    messages = list(call.messages or [])
    if not messages:
        return True
    return any(not str(message.id).startswith(prefix) for message in messages)


def _snapshot_needs_recording(call: CallSession) -> bool:
    """The completion webhook stores recording_url, not recording.available.

    Keep reading the voice service until that flag is present, so a file that
    was saved a moment later still shows up on the call.
    """
    if not call.voice_call_id or int(call.duration_seconds or 0) <= 0:
        return False
    snap = call.voice_snapshot if isinstance(call.voice_snapshot, dict) else {}
    recording = snap.get("recording")
    return not (isinstance(recording, dict) and "available" in recording)


def _voice_turns(payload: dict) -> list[dict]:
    transcript = payload.get("transcript") or {}
    return transcript.get("turns") if isinstance(transcript, dict) and isinstance(transcript.get("turns"), list) else []


def _outcome_from_payload(payload: dict, fallback: Optional[str]) -> str:
    """Appointment and callback are stored beside the raw hangup reason. The table reads those."""
    booking = payload.get("booking")
    callback = payload.get("callback")
    if isinstance(booking, dict) and booking:
        return "APPOINTMENT_BOOKED"
    if isinstance(callback, dict) and callback:
        if _caller_intent(_customer_words(payload)) == "appointment_booked":
            return "APPOINTMENT_BOOKED"
        return "CALLBACK_REQUESTED"
    if payload.get("dnc_requested"):
        return "DNC"
    raw = str(payload.get("outcome") or fallback or "PENDING")
    low = raw.lower().replace(" ", "_")
    if "not_interested" in low:
        return "NOT_INTERESTED"
    return raw.upper()


def _customer_words(snap: dict) -> str:
    transcript = snap.get("transcript") or {}
    turns = transcript.get("turns") if isinstance(transcript, dict) else []
    if not isinstance(turns, list):
        return ""
    parts: list[str] = []
    for turn in turns:
        if not isinstance(turn, dict):
            continue
        speaker = str(turn.get("speaker") or turn.get("role") or "").lower()
        if speaker in {"agent", "assistant", "ai"}:
            continue
        parts.append(str(turn.get("text") or ""))
    return " ".join(parts)


def _caller_intent(text: str) -> str:
    raw = (text or "").lower()
    if not raw.strip():
        return ""
    later = any(
        phrase in raw
        for phrase in (
            "ఇప్పుడు వద్దు", "ఇప్పుడు కాదు", "తర్వాత కాల్", "మళ్ళీ కాల్", "మళ్లీ కాల్",
            "కాల్ బ్యాక్", "call back", "callback", "call me later", "బిజీ",
            "i am busy", "i'm busy", "not now",
        )
    )
    rejected = any(
        phrase in raw
        for phrase in (
            "not interested", "don't call", "do not call", "stop calling", "never call",
            "remove my number", "అవసరం లేదు", "ఇష్టం లేదు", "కాల్ చేయకండి",
            "ఫోన్ చేయకండి", "వద్దండి", "మాట్లాడకండి",
        )
    )
    if rejected and not later:
        return "not_interested"
    agreed = any(
        phrase in raw
        for phrase in (
            "వస్తాను", "వస్తాం", "book చేయండి", "బుక్ చేయండి", "appointment",
            "అపాయింట్", "రేపు వస్త", "checkup book", "confirm చేయండి",
            "కన్ఫర్మ్ చేయండి", "book the appointment", "book an appointment",
            "site visit", "సైట్ విజిట్", "నేను వస్తా",
        )
    )
    booked_slot = bool(
        re.search(r"(రేపు|ఎల్లుండి|tomorrow|day after tomorrow)", raw)
        and re.search(
            r"(\d{1,2}\s*[:.]\s*\d{2}|\d{1,2}\s*(గంట|am|pm)|ఉదయం|సాయంత్రం|మధ్యాహ్నం|morning|evening|afternoon)",
            raw,
        )
    )
    if (agreed or booked_slot) and not rejected:
        return "appointment_booked"
    if later or any(
        phrase in raw
        for phrase in (
            "interested", "ఆసక్తి ఉంది", "వివరాలు పంప", "send the details",
            "send details", "whatsapp", "ఆలోచిస్త", "too costly", "too expensive",
            "price is high", "ధర ఎక్కువ", "బడ్జెట్", "రావడం కుదరదు", "రాలేను",
            "can't come", "cannot come", "not coming",
        )
    ):
        return "callback_requested"
    return ""


def _displayed_outcome(call: CallSession) -> Optional[str]:
    snap = call.voice_snapshot if isinstance(call.voice_snapshot, dict) else {}
    if isinstance(snap, dict):
        booking = snap.get("booking")
        callback = snap.get("callback")
        if isinstance(booking, dict) and booking:
            return "APPOINTMENT_BOOKED"
        heard = _caller_intent(_customer_words(snap))
        if isinstance(callback, dict) and callback:
            if heard == "not_interested":
                return "NOT_INTERESTED"
            if heard == "appointment_booked":
                return "APPOINTMENT_BOOKED"
            return "CALLBACK_REQUESTED"
        if heard == "appointment_booked":
            return "APPOINTMENT_BOOKED"
        if heard == "callback_requested":
            return "CALLBACK_REQUESTED"
        if heard == "not_interested":
            return "NOT_INTERESTED"
    stored = (call.outcome or "").upper()
    if stored in {"NOT_INTERESTED", "DNC", "DNC_REQUESTED"}:
        return "NOT_INTERESTED"
    if stored in {"APPOINTMENT_BOOKED", "SITE_VISIT_BOOKED"}:
        return "APPOINTMENT_BOOKED"
    if stored in {"CALLBACK_REQUESTED", "FOLLOWUP", "FOLLOW_UP"}:
        return "CALLBACK_REQUESTED"
    status = (call.status or "").upper()
    missed = status in {"FAILED", "BLOCKED", "NO_ANSWER", "NO-ANSWER", "BUSY", "CANCELLED"}
    if stored in {"OTHER", "OFF_TOPIC", "UNRELATED"}:
        return "CALLBACK_REQUESTED"
    if not missed and ((call.duration_seconds or 0) > 0 or status in {"COMPLETED", "ANSWERED", "AI_HANDLED"}):
        return "CALLBACK_REQUESTED"
    return call.outcome


def _names_for_calls(db: Session, calls: list[CallSession]) -> dict[str, str]:
    """Name typed for that call. The lead row is one person per phone, so its name is the latest dial only."""
    if not calls:
        return {}
    ids = [c.id for c in calls]
    form_ids = [c.form_submission_id for c in calls if c.form_submission_id]
    names: dict[str, str] = {}
    rows = (
        db.query(Application.call_session_id, Application.customer_name)
        .filter(Application.call_session_id.in_(ids))
        .order_by(Application.created_at.asc())
        .all()
    )
    for call_id, name in rows:
        cleaned = (name or "").strip()
        if call_id and cleaned and call_id not in names:
            names[call_id] = cleaned
    if form_ids:
        forms = (
            db.query(Application.id, Application.customer_name)
            .filter(Application.id.in_(form_ids))
            .all()
        )
        by_form = {app_id: (name or "").strip() for app_id, name in forms if (name or "").strip()}
        for call in calls:
            if call.id not in names and call.form_submission_id and by_form.get(call.form_submission_id):
                names[call.id] = by_form[call.form_submission_id]
    return names


def prefer_talk_seconds(current: int, incoming: int) -> int:
    """The seconds the line was open. A later bill often rounds that up to the next minute."""
    cur = max(0, int(current or 0))
    inc = max(0, int(incoming or 0))
    if inc <= 0:
        return cur
    if cur <= 0:
        return inc
    def ceil60(n: int) -> int:
        return ((n + 59) // 60) * 60
    if inc % 60 == 0 and inc == ceil60(cur) and inc > cur:
        return cur
    if cur % 60 == 0 and cur == ceil60(inc) and cur > inc:
        return inc
    return min(cur, inc)


def _talk_seconds(call: CallSession) -> int:
    snap = call.voice_snapshot if isinstance(call.voice_snapshot, dict) else {}
    raw = snap.get("duration_seconds") if isinstance(snap, dict) else None
    snap_seconds = int(raw) if isinstance(raw, (int, float)) and raw > 0 else 0
    return prefer_talk_seconds(int(call.duration_seconds or 0), snap_seconds)


def _apply_call_labels(item, call: CallSession, names: Optional[dict[str, str]] = None) -> None:
    snapshot_name = (names or {}).get(call.id)
    if call.lead:
        item.lead_name = snapshot_name or call.lead.name
        item.lead_phone = call.lead.phone
        item.lead_company = call.lead.company
        item.lead_requirement = call.lead.requirement
    elif snapshot_name:
        item.lead_name = snapshot_name
    shown = _displayed_outcome(call)
    if shown:
        item.outcome = shown
    item.duration_seconds = _talk_seconds(call)
    if getattr(call, "project", None):
        item.project_name = call.project.name


def _sync_voice_snapshot(db: Session, call: CallSession, payload: dict) -> None:
    """Persist the final voice-owned result once; never make the browser a service client."""
    first_final = not call.voice_snapshot
    status = str(payload.get("status") or call.status).upper()
    call.status = status
    call.outcome = _outcome_from_payload(payload, call.outcome)
    duration = payload.get("duration_seconds", payload.get("duration"))
    if isinstance(duration, (int, float)):
        call.duration_seconds = prefer_talk_seconds(int(call.duration_seconds or 0), int(duration))
    if payload.get("final") or str(payload.get("status", "")).lower() in _FINAL_VOICE_STATUSES:
        call.voice_snapshot = payload
        call.voice_snapshot_at = datetime.now(timezone.utc)
        call.ended_at = call.ended_at or datetime.now(timezone.utc)
        if call.retry_status == "CALLING":
            call.retry_status = "COMPLETED" if status == "COMPLETED" else "FAILED"
        synced_ids: set[str] = set()
        for turn in _voice_turns(payload):
            try:
                seq = int(turn.get("seq"))
            except (TypeError, ValueError):
                continue
            message_id = f"voice_{call.id}_{seq}"
            synced_ids.add(message_id)
            message = db.query(ConversationMessage).filter(ConversationMessage.id == message_id).first()
            if not message:
                message = ConversationMessage(id=message_id, call_session_id=call.id)
                db.add(message)
            message.speaker = "AI" if str(turn.get("speaker", "")).lower() == "agent" else "LEAD"
            message.text = str(turn.get("text") or "")
            message.translation_en = None
            message.start_time = float(turn.get("started_ms") or 0) / 1000
            message.end_time = float(turn.get("ended_ms") or turn.get("started_ms") or 0) / 1000
            message.language = "te-IN"
        if synced_ids:
            db.query(ConversationMessage).filter(
                ConversationMessage.call_session_id == call.id,
                ~ConversationMessage.id.in_(synced_ids),
            ).delete(synchronize_session=False)
            db.expire(call, ["messages"])
        summary = payload.get("summary")
        if summary:
            intelligence = call.intelligence or CallOutcomeIntelligence(
                id=f"intel_{call.id}", call_session_id=call.id, summary=str(summary)
            )
            intelligence.summary = str(summary)
            intelligence.lead_quality = str(payload.get("lead_score") or intelligence.lead_quality or "Unknown")
            if not call.intelligence:
                db.add(intelligence)
        booking = payload.get("booking")
        callback = payload.get("callback")
        if isinstance(booking, dict) and call.lead:
            from app.services.appointment_sync import apply_booking

            result = apply_booking(db, call.lead, call, booking, appointment_cls=Appointment)
            if result.get("action") not in ("cancelled", "cancel_missing", "ignored", "failed"):
                apt = db.query(Appointment).filter(Appointment.call_session_id == call.id).first()
                if apt:
                    lead_name = call.lead.name or "Lead"
                    apt.title = str(booking.get("title") or f"Site Visit - {lead_name}")
                    apt.status = "UPCOMING"
                    apt.appointment_source = "AI_VOICE_AGENT"
                    apt.location_or_link = str(booking.get("location") or apt.location_or_link or "Site visit")
                    if booking.get("notes"):
                        apt.notes = str(booking.get("notes"))
                    call.lead.status = "APPOINTMENT_BOOKED"
        elif isinstance(callback, dict) and call.lead and not db.query(Appointment).filter(Appointment.call_session_id == call.id).first():
            lead_name = call.lead.name or "Lead"
            raw_datetime = callback.get("datetime") or callback.get("requested_for")
            try:
                scheduled_at = datetime.fromisoformat(str(raw_datetime).replace("Z", "+00:00"))
            except (TypeError, ValueError):
                scheduled_at = None
            if scheduled_at:
                db.add(Appointment(
                    id=f"voice_apt_{call.id}",
                    organization_id=call.organization_id,
                    lead_id=call.lead_id,
                    call_session_id=call.id,
                    title=str(callback.get("title") or f"Scheduled Consultation - {lead_name}"),
                    scheduled_at=scheduled_at,
                    status="UPCOMING",
                    appointment_source="AI_VOICE_AGENT",
                    call_flow_source=call.call_source,
                    notes=str(callback.get("notes") or f"Callback consultation booked via voice agent for {callback.get('date', '')} {callback.get('time', '')}".strip()),
                    location_or_link=str(callback.get("location") or "Phone Call"),
                ))
                call.lead.status = "APPOINTMENT_BOOKED"
    if call.original_call_id:
        from app.services.lead_orchestrator import lead_orchestrator
        lead_orchestrator.purge_prior_unanswered_attempts(db, call)
    db.commit()
    if first_final and call.voice_snapshot and status == "COMPLETED":
        # Post-call WhatsApp follow-up (idempotent per call, so a second final sync never resends)
        from app.services.follow_up_service import schedule_voice_call_follow_up

        schedule_voice_call_follow_up(call.id)


def _voice_message_out(call: CallSession, turn: dict, index: int) -> ConversationMessageOut:
    now = datetime.now(timezone.utc)
    seq = turn.get("seq", index + 1)
    return ConversationMessageOut(
        id=f"voice_{call.id}_{seq}",
        call_session_id=call.id,
        speaker="AI" if str(turn.get("speaker", "")).lower() == "agent" else "LEAD",
        text=str(turn.get("text") or ""),
        translation_en=None,
        start_time=float(turn.get("started_ms") or 0) / 1000,
        end_time=float(turn.get("ended_ms") or turn.get("started_ms") or 0) / 1000,
        confidence=1.0,
        language="te-IN",
        created_at=now,
    )


def _owned_call(db: Session, call_id: str, org_id: str, current_user: Optional[User] = None) -> CallSession:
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
    if current_user is not None:
        from app.services.team_service import allowed_project_ids, page_allowed_for_project

        allowed = allowed_project_ids(db, current_user)
        project_id = call.project_id or (call.lead.project_id if call.lead else None)
        if allowed is not None and (not project_id or project_id not in allowed):
            raise HTTPException(status_code=403, detail="You do not have access to this project.")
        is_number = (call.call_source or "").upper() == "NUMBER_CALL"
        allowed_pages = (
            ("number-calls", "dashboard", "overall-dashboard", "analytics", "appointments", "appointments-number")
            if is_number
            else (
                "instant-call",
                "instant-call-auto",
                "instant-call-manual",
                "dashboard",
                "overall-dashboard",
                "analytics",
                "appointments",
                "appointments-instant",
            )
        )
        if not any(page_allowed_for_project(db, current_user, page, project_id) for page in allowed_pages):
            raise HTTPException(status_code=403, detail="You do not have access to these calls.")
    return call


def _serialize_call(c: CallSession, names: Optional[dict[str, str]] = None) -> CallSessionOut:
    item = CallSessionOut.model_validate(c)
    _apply_call_labels(item, c, names)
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
    current_user: User = Depends(get_current_user),
):
    call_time = func.coalesce(CallSession.started_at, CallSession.created_at)
    query = (
        db.query(CallSession)
        .options(joinedload(CallSession.lead), joinedload(CallSession.project))
        .order_by(call_time.desc(), CallSession.created_at.desc(), CallSession.id.desc())
    )
    query = query.filter(CallSession.organization_id == org_id)

    from app.services.project_service import validate_project_id
    from app.services.team_service import allowed_when_unscoped

    try:
        pid = validate_project_id(db, org_id, project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found for this client")
    allowed = allowed_when_unscoped(db, current_user, pid)
    if pid:
        query = query.filter(CallSession.project_id == pid)
    elif allowed is not None:
        query = query.filter(CallSession.project_id.in_(allowed or ["__no_project_access__"]))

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
            query = query.filter(call_time >= start)
        except ValueError:
            pass

    if date_to:
        try:
            day = date_to[:10]
            # inclusive end-of-day → next midnight exclusive
            end = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=None) + timedelta(days=1)
            query = query.filter(call_time < end)
        except ValueError:
            pass

    if search:
        search_pattern = f"%{search}%"
        name_on_call = exists().where(
            (Application.call_session_id == CallSession.id)
            & Application.customer_name.ilike(search_pattern)
        )
        name_on_form = exists().where(
            (Application.id == CallSession.form_submission_id)
            & Application.customer_name.ilike(search_pattern)
        )
        query = query.outerjoin(CallSession.lead).filter(
            or_(
                CallSession.call_code.ilike(search_pattern),
                Lead.name.ilike(search_pattern),
                Lead.phone.ilike(search_pattern),
                CallSession.called_number.ilike(search_pattern),
                CallSession.platform_source.ilike(search_pattern),
                name_on_call,
                name_on_form,
            )
        )

    calls = query.offset(offset).limit(limit).all()
    names = _names_for_calls(db, calls)
    return [_serialize_call(c, names) for c in calls]


@router.get("/{call_id}", response_model=CallSessionDetailOut)
def get_call_details(
    call_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    call = _owned_call(db, call_id, org_id, current_user)

    # The voice platform is authoritative while a call runs. A finished call
    # keeps its snapshot, except when that snapshot never recorded whether
    # the audio file exists. The completion event arrives before the file is
    # registered, and it only carries recording_url.
    live_turns = None
    final_snapshot = (
        bool(call.voice_snapshot)
        and str(call.status or "").lower() in _FINAL_VOICE_STATUSES
        and not _snapshot_needs_recording(call)
        and not _snapshot_needs_transcript(call)
    )
    if call.voice_call_id and not final_snapshot:
        from app.services import voice_service_client as voice_service

        voice_result = voice_service.get_call(call.voice_call_id, org_id=call.organization_id)
        if voice_result.ok:
            voice_final = bool(voice_result.data.get("final")) or str(voice_result.data.get("status", "")).lower() in _FINAL_VOICE_STATUSES
            _sync_voice_snapshot(db, call, voice_result.data)
            if not voice_final:
                live_turns = _voice_turns(voice_result.data)
        elif voice_result.status_code == 404:
            # The authenticated service call has already proved tenant ownership;
            # a missing linked call is a failure, never another tenant's data.
            call.status = "FAILED"
            call.outcome = "VOICE_CALL_NOT_FOUND"
            call.ended_at = datetime.now(timezone.utc)
            db.commit()

    detail = CallSessionDetailOut.model_validate(call)
    if live_turns is not None:
        detail.messages = [_voice_message_out(call, turn, index) for index, turn in enumerate(live_turns)]
    _apply_call_labels(detail, call, _names_for_calls(db, [call]))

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

    # WhatsApp follow-up dispatch details
    wa_msg = (
        db.query(FollowUpMessage)
        .filter(
            FollowUpMessage.call_session_id == call.id,
            FollowUpMessage.channel == "WHATSAPP",
        )
        .order_by(FollowUpMessage.created_at.desc())
        .first()
    )

    apt = db.query(Appointment).filter(Appointment.call_session_id == call.id).first()
    apt_str = apt.scheduled_at.strftime("%A, %b %d at %I:%M %p") if apt and apt.scheduled_at else None

    cust_phone = detail.lead_phone or (call.lead.phone if call.lead else None) or call.called_number or ""
    cust_name = detail.lead_name or (call.lead.name if call.lead else None) or "Customer"
    req_text = (
        (detail.form_submission.requirement if detail.form_submission else None)
        or (call.lead.requirement if call.lead else None)
        or (call.intelligence.customer_intent if call.intelligence else None)
        or "General Consultation"
    )

    norm_status = (call.status or "Completed").title()
    is_answered = (
        norm_status in ("Answered", "Appointment Booked", "Completed")
        or (call.outcome or "").upper() in ("ANSWERED", "APPOINTMENT_BOOKED")
        or (call.duration_seconds and call.duration_seconds > 0)
    )

    if wa_msg:
        detail.whatsapp_dispatch = WhatsAppDispatchDetails(
            sent=wa_msg.status in ("SENT", "DELIVERED", "READ"),
            status=wa_msg.status,
            to_phone=wa_msg.to_phone or cust_phone,
            recipient_name=cust_name,
            message_text=wa_msg.body_preview,
            sent_at=wa_msg.sent_at or wa_msg.created_at,
            delivered_at=wa_msg.delivered_at,
            channel="WhatsApp Cloud API",
            requirement=req_text,
            appointment_time=apt_str,
            error_detail=wa_msg.error_detail,
            fields={
                "customer_name": cust_name,
                "phone": wa_msg.to_phone or cust_phone,
                "requirement": req_text,
                "appointment": apt_str,
                "call_code": call.call_code,
            },
        )
    else:
        detail.whatsapp_dispatch = WhatsAppDispatchDetails(
            sent=False,
            status="NOT_SENT",
            to_phone=cust_phone,
            recipient_name=cust_name,
            message_text=None,
            channel="WhatsApp Cloud API",
            requirement=req_text,
            appointment_time=apt_str,
            error_detail=(
                "No WhatsApp follow-up message was dispatched for this call."
                if is_answered
                else "Call was not answered or busy. WhatsApp follow-up was not triggered."
            ),
            fields={
                "customer_name": cust_name,
                "phone": cust_phone,
                "requirement": req_text,
                "call_code": call.call_code,
            },
        )

    # 4. Fetch chain of retry history (original attempt + all subsequent retries)
    root_id = call.original_call_id or call.id
    chain = (
        db.query(CallSession)
        .filter(
            CallSession.organization_id == org_id,
            (CallSession.id == root_id) | (CallSession.original_call_id == root_id)
        )
        .order_by(CallSession.started_at.asc())
        .all()
    )
    detail.retry_history = [
        {
            "id": c.id,
            "call_code": c.call_code,
            "started_at": c.started_at.isoformat() if c.started_at else None,
            "status": c.status,
            "outcome": c.outcome,
            "duration_seconds": c.duration_seconds,
            "retry_attempt": c.retry_attempt or 0,
            "retry_source": c.retry_source,
            "retry_status": c.retry_status,
        }
        for c in chain
    ]

    return detail


@router.get("/{call_id}/recording", response_model=SignedRecordingUrlOut)
def get_secure_recording_url(
    call_id: str,
    request: Request,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    call = _owned_call(db, call_id, org_id, current_user)
    from app.services.team_service import page_allowed_for_project

    project_id = call.project_id or (call.lead.project_id if call.lead else None)
    if not page_allowed_for_project(db, current_user, "recordings", project_id):
        raise HTTPException(status_code=403, detail="You do not have access to recordings.")
    if call.voice_call_id:
        # Proxy the service response after the local ownership check.  The
        # browser sees neither VOICE_SERVICE_KEY nor VOICE_API_URL.
        from app.services import voice_service_client as voice_service

        result, content, headers = voice_service.get_recording(
            call.voice_call_id, request.headers.get("range"), org_id=call.organization_id
        )
        if not result.ok:
            if result.status_code == 404:
                raise HTTPException(status_code=404, detail="No recording found for this call")
            raise HTTPException(status_code=502, detail="Voice service unavailable")
        resp_headers = dict(headers or {})
        if request.query_params.get("download") in ("true", "1") or "attachment" in request.headers.get("accept", ""):
            filename = f"{call.call_code or call.id}.wav"
            resp_headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        return Response(content=content, status_code=result.status_code, headers=resp_headers)
    from app.api.v1.storage import resolve_recording_target

    if not call.recording or not resolve_recording_target(call.recording.storage_key):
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
    current_user: User = Depends(get_current_user),
):
    call = _owned_call(db, call_id, org_id, current_user)
    return [ConversationMessageOut.model_validate(m) for m in call.messages]


class BatchRetryIn(BaseModel):
    call_ids: List[str]


@router.post("/{call_id}/retry")
async def retry_call(
    call_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    """
    Manually place an AI call for this record.
    """
    from app.api.v1.leads import _trigger_voice_service_call, InstantCallPayload

    call = _owned_call(db, call_id, org_id, current_user)

    if call.retry_status == "CALLING" or call.status in ("QUEUED", "RINGING", "IN_PROGRESS"):
        raise HTTPException(
            status_code=409,
            detail="A call is already in progress for this record."
        )

    lead_name = (call.lead.name if call.lead else None) or "Customer"
    lead_phone = (call.lead.phone if call.lead else None) or call.called_number or ""
    if not lead_phone:
        raise HTTPException(status_code=400, detail="Cannot call: missing phone number on record")

    lead_email = call.lead.email if call.lead else None
    lead_city = (call.lead.company if call.lead else None) or "Hyderabad"
    lead_req = (call.lead.requirement if call.lead else None) or "Follow-up Inquiry"
    custom = (call.lead.custom_fields if call.lead and call.lead.custom_fields else {}) or {}
    target_goal = custom.get("target_goal") or "Book Site Visit"

    call.retry_status = "CALLING"
    db.commit()

    next_attempt = (call.retry_attempt or 0) + 1

    payload = InstantCallPayload(
        name=lead_name,
        phone=lead_phone,
        project_id=call.project_id or (call.lead.project_id if call.lead else None),
        email=lead_email,
        city=lead_city,
        lead_context=lead_req,
        target_goal=target_goal,
        organization_id=org_id,
        call_source=call.call_source or "INSTANT_MANUAL",
        call_type=(
            "bulk_call"
            if any(k in (call.platform_source or "").lower() for k in ("bulk", "excel", "csv"))
            else (
                "manual_entry"
                if "manual" in (call.platform_source or "").lower() or call.call_source == "INSTANT_MANUAL"
                else "form_submission"
            )
        ),
        platform_source="Manual Call",
        preferred_language=call.language or "te-IN",
        consent_given=True,
        consent_text="Consent confirmed by CRM user for direct manual call",
        consent_captured_by="CRM user (Manual Call)",
    )

    try:
        result = await _trigger_voice_service_call(
            payload=payload,
            db=db,
            org_id=org_id,
            retry_of=call,
            retry_attempt=next_attempt,
        )
        if call not in db.deleted:
            call.retry_status = "COMPLETED"
        db.commit()
        return result
    except Exception as exc:
        if call not in db.deleted:
            call.retry_status = "FAILED"
        db.commit()
        if isinstance(exc, HTTPException):
            raise exc
        raise HTTPException(status_code=500, detail=f"Failed to place call: {str(exc)}")


@router.post("/batch-retry")
async def batch_retry_calls(
    body: BatchRetryIn,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    """
    Manually place calls for multiple selected records.
    """
    from app.api.v1.leads import _trigger_voice_service_call, InstantCallPayload

    results = []
    succeeded = 0
    failed = 0

    for cid in body.call_ids:
        call = db.query(CallSession).filter(CallSession.id == cid, CallSession.organization_id == org_id).first()
        if not call:
            results.append({"call_id": cid, "success": False, "error": "Not found"})
            failed += 1
            continue

        if call.retry_status == "CALLING" or call.status in ("QUEUED", "RINGING", "IN_PROGRESS"):
            results.append({"call_id": cid, "success": False, "error": "Call in progress"})
            failed += 1
            continue

        lead_phone = (call.lead.phone if call.lead else None) or call.called_number or ""
        if not lead_phone:
            results.append({"call_id": cid, "success": False, "error": "Missing phone number"})
            failed += 1
            continue

        lead_name = (call.lead.name if call.lead else None) or "Customer"
        lead_email = call.lead.email if call.lead else None
        lead_city = (call.lead.company if call.lead else None) or "Hyderabad"
        lead_req = (call.lead.requirement if call.lead else None) or "Follow-up Inquiry"
        custom = (call.lead.custom_fields if call.lead and call.lead.custom_fields else {}) or {}
        target_goal = custom.get("target_goal") or "Book Site Visit"

        call.retry_status = "CALLING"
        db.commit()

        next_attempt = (call.retry_attempt or 0) + 1
        payload = InstantCallPayload(
            name=lead_name,
            phone=lead_phone,
            project_id=call.project_id or (call.lead.project_id if call.lead else None),
            email=lead_email,
            city=lead_city,
            lead_context=lead_req,
            target_goal=target_goal,
            organization_id=org_id,
            call_source=call.call_source or "INSTANT_MANUAL",
            call_type=(
                "bulk_call"
                if any(k in (call.platform_source or "").lower() for k in ("bulk", "excel", "csv"))
                else (
                    "manual_entry"
                    if "manual" in (call.platform_source or "").lower() or call.call_source == "INSTANT_MANUAL"
                    else "form_submission"
                )
            ),
            platform_source="Manual Call (Batch)",
            preferred_language=call.language or "te-IN",
            consent_given=True,
            consent_text="Consent confirmed by CRM user for direct manual call",
            consent_captured_by="CRM user (Manual Call)",
        )

        try:
            res = await _trigger_voice_service_call(
                payload=payload,
                db=db,
                org_id=org_id,
                retry_of=call,
                retry_attempt=next_attempt,
            )
            if call not in db.deleted:
                call.retry_status = "COMPLETED"
            db.commit()
            results.append({"call_id": cid, "success": True, "result": res})
            succeeded += 1
        except Exception as exc:
            if call not in db.deleted:
                call.retry_status = "FAILED"
            db.commit()
            err_msg = exc.detail if isinstance(exc, HTTPException) else str(exc)
            results.append({"call_id": cid, "success": False, "error": err_msg})
            failed += 1

    return {
        "total": len(body.call_ids),
        "succeeded": succeeded,
        "failed": failed,
        "results": results,
    }


