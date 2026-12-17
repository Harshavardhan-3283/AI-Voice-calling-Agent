import hashlib
import hmac
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_client_org_id, get_current_user
from app.core.config import settings
from app.models.models import (
    Appointment,
    CallOutcomeIntelligence,
    CallRecording,
    CallSession,
    DncAuditLog,
    Lead,
    Organization,
    User,
    WebhookEvent,
)
from app.services.voice_service_client import sync_dnc

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/voice", tags=["Voice Platform Integration"])


def _resolve_voice_webhook_secret() -> str:
    """Return configured voice webhook secret, or empty string if unconfigured."""
    return (
        getattr(settings, "VOICE_WEBHOOK_SECRET", "")
        or getattr(settings, "VOICE_SERVICE_KEY", "")
        or ""
    ).strip()


def _verify_webhook_signature(
    raw_body: bytes,
    event_id: str,
    timestamp_str: str,
    signature: str,
    secret: str,
) -> bool:
    """Verify HMAC-SHA256 signature and 5-minute replay window."""
    if not timestamp_str or not signature or not secret:
        return False

    try:
        ts = float(timestamp_str)
    except ValueError:
        return False

    now = time.time()
    if abs(now - ts) > 300:  # 5 minutes
        logger.warning("[webhook] Signature timestamp out of bounds: ts=%s, now=%s", ts, now)
        return False

    message = f"{int(ts)}.".encode("utf-8") + raw_body
    computed_sig = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()

    return hmac.compare_digest(computed_sig, signature)


@router.post("/events", status_code=status.HTTP_200_OK)
async def receive_voice_platform_event(
    request: Request,
    db: Session = Depends(get_db),
    x_voice_event_id: Optional[str] = Header(None, alias="X-Voice-Event-Id"),
    x_voice_timestamp: Optional[str] = Header(None, alias="X-Voice-Timestamp"),
    x_voice_signature: Optional[str] = Header(None, alias="X-Voice-Signature"),
):
    """Receive signed events from Voice Platform outbox (call.completed, lead.dnc)."""
    secret = _resolve_voice_webhook_secret()
    if not secret:
        logger.error("[webhook] Rejected voice event: neither VOICE_WEBHOOK_SECRET nor VOICE_SERVICE_KEY is configured")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Voice webhook authentication is not configured.",
        )

    raw_body = await request.body()

    if not x_voice_event_id or not x_voice_timestamp or not x_voice_signature:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing voice platform authentication headers (X-Voice-Event-Id, X-Voice-Timestamp, X-Voice-Signature).",
        )

    if not _verify_webhook_signature(raw_body, x_voice_event_id, x_voice_timestamp, x_voice_signature, secret):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid voice platform webhook signature.",
        )

    try:
        event_data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    event_type = str(event_data.get("type") or event_data.get("event") or "").strip()
    payload = event_data.get("payload") or {}

    # Idempotency check via WebhookEvent
    existing_event = db.query(WebhookEvent).filter(WebhookEvent.id == x_voice_event_id).first()
    if existing_event:
        return {"status": "already_processed", "event_id": x_voice_event_id}

    # Record event
    crm_org_id = payload.get("crm_org_id") or payload.get("organization_id")
    webhook_rec = WebhookEvent(
        id=x_voice_event_id,
        organization_id=crm_org_id or "system",
        provider="VOICE_PLATFORM",
        event_type=event_type,
        payload=event_data,
        status="PROCESSED",
    )
    db.add(webhook_rec)

    # Dispatch event handlers
    completed_call_id: Optional[str] = None
    if event_type == "call.completed":
        completed_call_id = _handle_call_completed(db, payload)
    elif event_type == "lead.dnc":
        _handle_lead_dnc(db, payload)
    else:
        logger.info("[voice-webhook] Unhandled event type: %s", event_type)

    db.commit()
    return {"status": "processed", "event_id": x_voice_event_id}


def _handle_call_completed(db: Session, payload: Dict[str, Any]) -> Optional[str]:
    crm_lead_id = payload.get("crm_lead_id")
    crm_org_id = payload.get("crm_org_id")
    voice_call_id = payload.get("voice_call_id")
    call_status = str(payload.get("status") or "COMPLETED").upper()
    outcome = str(payload.get("outcome") or "UNKNOWN").upper()
    duration = int(payload.get("duration_seconds") or 0)
    score = payload.get("call_score") or {}
    booking = payload.get("booking")
    callback = payload.get("callback")

    lead = None
    if crm_lead_id and crm_org_id:
        lead = db.query(Lead).filter(Lead.id == crm_lead_id, Lead.organization_id == crm_org_id).first()

    now = datetime.now(timezone.utc)

    # 1. Update Lead
    if lead:
        lead.last_called_at = now
        lead.call_status = call_status

        if outcome in ("APPOINTMENT_BOOKED", "BOOKED") or booking or callback:
            lead.status = "APPOINTMENT_BOOKED"
        elif outcome in ("INTERESTED", "QUALIFIED"):
            lead.status = "INTERESTED"
        elif outcome in ("DNC", "DO_NOT_CALL"):
            lead.is_dnc = True
            lead.dnc_reason = "Customer requested Do Not Call during call"
            lead.dnc_at = now
            # Log audit
            db.add(DncAuditLog(
                organization_id=crm_org_id,
                phone=lead.phone,
                action="ADD",
                reason=lead.dnc_reason,
                actor_type="VOICE_PLATFORM",
            ))

    # 2. Find or create CallSession
    call_session = None
    if voice_call_id:
        call_session = db.query(CallSession).filter(CallSession.voice_call_id == voice_call_id).first()

    if not call_session and lead:
        call_session = CallSession(
            organization_id=lead.organization_id,
            lead_id=lead.id,
            call_code=(
                f"VC-{hashlib.sha1(voice_call_id.encode('utf-8')).hexdigest()[:16]}"
                if voice_call_id
                else f"CALL-{uuid.uuid4().hex[:12]}"
            ),
            voice_call_id=voice_call_id,
            direction="OUTBOUND",
            call_source="INSTANT_AUTO",
            status=call_status,
            started_at=now,
            ended_at=now,
            duration_seconds=duration,
        )
        db.add(call_session)
        db.flush()
    elif call_session:
        call_session.status = call_status
        if payload.get("outcome"):
            call_session.outcome = str(payload.get("outcome")).upper()
        call_session.ended_at = now
        from app.api.v1.calls import prefer_talk_seconds

        call_session.duration_seconds = prefer_talk_seconds(int(call_session.duration_seconds or 0), duration)

    # 3. Store Recording & Transcript if provided
    if call_session:
        rec_url = payload.get("recording_url")
        if rec_url and not call_session.recording:
            db.add(CallRecording(
                call_session_id=call_session.id,
                storage_key=str(rec_url)[:255],
                size_bytes=int(payload.get("recording_bytes") or 0),
                duration_seconds=duration,
            ))

        # Timed transcript lines come from the voice call turns. This event's
        # transcript has no audio times; saving it as a 3-second grid puts a
        # second copy of every line on the recording and the player highlights
        # the copy.

        # Store or update intelligence
        score_val = float(score.get("overall_score", 0.0)) if isinstance(score, dict) else float(score or 0.0)
        existing_intel = db.query(CallOutcomeIntelligence).filter(
            CallOutcomeIntelligence.call_session_id == call_session.id
        ).first()
        intel_summary = payload.get("summary") or "AI completed outbound inquiry call."
        intel_intent = str(payload.get("outcome") or "Interested")
        intel_quality = "High" if score_val >= 7.0 else "Medium"
        intel_sentiment = score.get("sentiment", "Positive") if isinstance(score, dict) else "Positive"
        intel_topics = payload.get("key_topics") or []
        intel_next = payload.get("recommended_next_action") or "Follow up with site visit details."
        if existing_intel:
            existing_intel.summary = intel_summary
            existing_intel.customer_intent = intel_intent
            existing_intel.lead_quality = intel_quality
            existing_intel.sentiment = intel_sentiment
            existing_intel.key_topics = intel_topics
            existing_intel.next_action = intel_next
        else:
            db.add(CallOutcomeIntelligence(
                call_session_id=call_session.id,
                summary=intel_summary,
                customer_intent=intel_intent,
                lead_quality=intel_quality,
                sentiment=intel_sentiment,
                key_topics=intel_topics,
                next_action=intel_next,
            ))

    # 4. Create, update, or cancel the one appointment for this call.
    if booking and lead:
        from app.services.appointment_sync import apply_booking

        result = apply_booking(db, lead, call_session, booking, appointment_cls=Appointment, now=now)
        if result.get("action") not in ("cancelled", "cancel_missing", "ignored", "failed") and call_session:
            apt = db.query(Appointment).filter(Appointment.call_session_id == call_session.id).first()
            if apt:
                apt.title = booking.get("title") or f"Site Visit - {lead.name}"
                apt.status = "UPCOMING"
                apt.appointment_source = "AI_VOICE_AGENT"
                apt.location_or_link = booking.get("location") or apt.location_or_link or "Site visit"
                if booking.get("notes"):
                    apt.notes = booking.get("notes") or apt.notes
                lead.status = "APPOINTMENT_BOOKED"
    elif lead and callback and not db.query(Appointment).filter(
        Appointment.call_session_id == (call_session.id if call_session else None)
    ).first():
        scheduled_at_raw = callback.get("datetime") or callback.get("requested_for")
        scheduled_at = now
        if scheduled_at_raw:
            try:
                scheduled_at = datetime.fromisoformat(str(scheduled_at_raw).replace("Z", "+00:00"))
            except Exception:
                scheduled_at = now

        db.add(Appointment(
            id=f"voice_apt_{call_session.id}" if call_session else f"apt_{uuid.uuid4().hex[:8]}",
            organization_id=lead.organization_id,
            lead_id=lead.id,
            call_session_id=call_session.id if call_session else None,
            title=callback.get("title") or f"Scheduled Consultation - {lead.name}",
            scheduled_at=scheduled_at,
            appointment_source="AI_VOICE_AGENT",
            call_flow_source=call_session.call_source if call_session else "VOICE_SERVICE",
            status="UPCOMING",
            notes=callback.get("notes") or f"Callback consultation booked via voice agent for {callback.get('date', '')} {callback.get('time', '')}".strip(),
            location_or_link=callback.get("location") or "Phone Call",
        ))
        lead.status = "APPOINTMENT_BOOKED"

    if call_session and call_session.original_call_id and (call_session.retry_source or "").upper() != "MANUAL":
        from app.services.lead_orchestrator import lead_orchestrator
        lead_orchestrator.purge_prior_unanswered_attempts(db, call_session)

    if call_session and not call_session.voice_snapshot:
        call_session.voice_snapshot = {
            **payload,
            "status": call_status.lower(),
            "outcome": outcome,
        }
        call_session.voice_snapshot_at = now

    if call_session and call_status == "COMPLETED":
        return call_session.id
    return None


def _handle_lead_dnc(db: Session, payload: Dict[str, Any]) -> None:
    phone = payload.get("phone")
    crm_org_id = payload.get("crm_org_id")
    reason = payload.get("reason") or "Added to DNC by Voice Platform"

    if not phone or not crm_org_id:
        return

    leads = db.query(Lead).filter(Lead.organization_id == crm_org_id, Lead.phone == phone).all()
    now = datetime.now(timezone.utc)
    for l in leads:
        l.is_dnc = True
        l.dnc_reason = reason
        l.dnc_at = now

    db.add(DncAuditLog(
        organization_id=crm_org_id,
        phone=phone,
        action="ADD",
        reason=reason,
        actor_type="VOICE_PLATFORM",
    ))


# ============================================================================
# CRM DNC Sync Endpoints (R6)
# ============================================================================

class DncAddIn(BaseModel):
    phone: str = Field(..., min_length=10, max_length=15)
    reason: str = Field(default="Requested by customer", max_length=500)


class DncRemoveIn(BaseModel):
    phone: str = Field(..., min_length=10, max_length=15)
    reason: str = Field(..., min_length=5, max_length=500, description="Mandatory reason for unblocking DNC")


@router.post("/dnc", status_code=status.HTTP_200_OK)
async def add_phone_to_dnc(
    payload: DncAddIn,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    """Add a phone number to DNC list in CRM and sync to Voice Platform."""
    clean_phone = "".join(ch for ch in payload.phone if ch.isdigit())
    if clean_phone.startswith("91") and len(clean_phone) == 12:
        clean_phone = clean_phone[2:]
    if len(clean_phone) != 10:
        raise HTTPException(status_code=422, detail="Invalid 10-digit Indian mobile number")

    now = datetime.now(timezone.utc)
    leads = db.query(Lead).filter(
        Lead.organization_id == org_id,
        Lead.phone.in_([clean_phone, f"+91{clean_phone}"]),
    ).all()
    for l in leads:
        l.is_dnc = True
        l.dnc_reason = payload.reason
        l.dnc_at = now

    audit = DncAuditLog(
        organization_id=org_id,
        phone=clean_phone,
        action="ADD",
        reason=payload.reason,
        actor_type="USER",
        actor_id=current_user.id if current_user else None,
    )
    db.add(audit)
    db.commit()

    # Sync to voice platform
    await sync_dnc(clean_phone, "add", payload.reason, org_id=org_id)

    return {"success": True, "phone": clean_phone, "is_dnc": True}


@router.post("/dnc/remove", status_code=status.HTTP_200_OK)
async def remove_phone_from_dnc(
    payload: DncRemoveIn,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    """Remove a phone number from DNC list. Requires an explicit explanation reason."""
    clean_phone = "".join(ch for ch in payload.phone if ch.isdigit())
    if clean_phone.startswith("91") and len(clean_phone) == 12:
        clean_phone = clean_phone[2:]
    if len(clean_phone) != 10:
        raise HTTPException(status_code=422, detail="Invalid 10-digit Indian mobile number")

    now = datetime.now(timezone.utc)
    leads = db.query(Lead).filter(
        Lead.organization_id == org_id,
        Lead.phone.in_([clean_phone, f"+91{clean_phone}"]),
    ).all()
    for l in leads:
        l.is_dnc = False
        l.dnc_reason = None
        l.dnc_at = None

    audit = DncAuditLog(
        organization_id=org_id,
        phone=clean_phone,
        action="REMOVE",
        reason=payload.reason,
        actor_type="USER",
        actor_id=current_user.id if current_user else None,
    )
    db.add(audit)
    db.commit()

    # Sync to voice platform
    await sync_dnc(clean_phone, "remove", payload.reason, org_id=org_id)

    return {"success": True, "phone": clean_phone, "is_dnc": False}


@router.get("/dnc/audit-logs")
def list_dnc_audit_logs(
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    """List DNC addition and removal audit trail."""
    logs = (
        db.query(DncAuditLog)
        .filter(DncAuditLog.organization_id == org_id)
        .order_by(DncAuditLog.created_at.desc())
        .limit(100)
        .all()
    )
    return logs
