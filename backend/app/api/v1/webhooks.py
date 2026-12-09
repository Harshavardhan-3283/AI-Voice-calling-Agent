import json
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import hashlib
import hmac

from fastapi import APIRouter, Request, Depends, HTTPException, Query, Header
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.config import settings
from app.core.deps import get_current_admin, get_current_user
from app.models.models import WebhookEvent, Organization

router = APIRouter()


def _normalize_phone(raw: Optional[str]) -> str:
    if not raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 10:
        return f"+91{digits}"
    if digits.startswith("91") and len(digits) == 12:
        return f"+{digits}"
    if raw.startswith("+"):
        return f"+{digits}"
    return digits


def _resolve_org_by_receiving_number(db: Session, called_number: str) -> Optional[Organization]:
    """Identify client from the company's configured inbound DID."""
    org, _project = _resolve_route_by_receiving_number(db, called_number)
    return org


def _resolve_route_by_receiving_number(db: Session, called_number: str):
    """Route inbound DID → (Organization, Project). Project DID wins over org DID."""
    if not called_number:
        return None, None
    norm = _normalize_phone(called_number)
    from app.models.models import Project

    for proj in db.query(Project).filter(Project.status != "ARCHIVED").all():
        if proj.receiving_phone_number and _normalize_phone(proj.receiving_phone_number) == norm:
            org = db.query(Organization).filter(Organization.id == proj.organization_id).first()
            return org, proj
    orgs = db.query(Organization).all()
    for org in orgs:
        candidates = [
            org.receiving_phone_number,
            org.contact_phone,
        ]
        for cand in candidates:
            if cand and _normalize_phone(cand) == norm:
                return org, None
    return None, None


def _verify_telephony_signature(raw_body: bytes, signature: Optional[str]) -> None:
    """Reject telephony webhooks when TELEPHONY_WEBHOOK_SECRET is set and signature mismatches."""
    secret = (getattr(settings, "TELEPHONY_WEBHOOK_SECRET", None) or "").strip()
    if not secret:
        if settings.APP_ENV == "production":
            # Fail closed: unsigned webhooks could create calls for any client
            raise HTTPException(status_code=503, detail="Webhook signing is not configured")
        return  # development only
    if not signature:
        raise HTTPException(status_code=401, detail="Missing telephony webhook signature")
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature.strip()):
        raise HTTPException(status_code=401, detail="Invalid telephony webhook signature")


@router.post("/telephony")
async def telephony_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_telephony_signature: Optional[str] = Header(None, alias="X-Telephony-Signature"),
    x_plivo_signature: Optional[str] = Header(None, alias="X-Plivo-Signature-V2"),
):
    """
    Inbound telephony webhook (Plivo / Exotel / provider).
    Routes by called (To) number → client organization, then creates an INBOUND Number Call
    associated with that client's CRM records.
    """
    raw = await request.body()
    _verify_telephony_signature(raw, x_telephony_signature or x_plivo_signature)
    try:
        import json
        payload = json.loads(raw.decode("utf-8") or "{}")
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")
    event = WebhookEvent(
        event_type=payload.get("event", "CALL_STATUS_UPDATE"),
        provider=payload.get("provider", "TELEPHONY"),
        payload=payload,
        status="RECEIVED"
    )
    db.add(event)
    db.commit()

    # Support multiple provider field names
    called_number = (
        payload.get("To")
        or payload.get("to")
        or payload.get("Called")
        or payload.get("called_number")
        or payload.get("DialedNumber")
        or ""
    )
    caller_number = (
        payload.get("From")
        or payload.get("from")
        or payload.get("Caller")
        or payload.get("caller_number")
        or ""
    )
    event_type = (payload.get("event") or payload.get("CallStatus") or payload.get("Status") or "").upper()
    provider_call_id = payload.get("CallUUID") or payload.get("CallSid") or payload.get("call_uuid")
    idempotency_key = payload.get("event_id") or (
        f"inbound_{provider_call_id}" if provider_call_id else None
    )

    # Only process answered / completed inbound legs as full Number Calls
    is_inbound = (
        (payload.get("Direction") or payload.get("direction") or "inbound").lower() in ("inbound", "in")
        or event_type in ("INBOUND", "ANSWERED", "COMPLETED", "RINGING", "START")
    )

    result: Dict[str, Any] = {"status": "ok", "event_id": event.id, "routed": False}

    if is_inbound and called_number and caller_number:
        org, routed_project = _resolve_route_by_receiving_number(db, called_number)
        if not org:
            event.status = "UNROUTED"
            db.commit()
            result.update({
                "routed": False,
                "error": "No client mapped to called number — rejected (no default-org fallback)",
                "called_number": called_number,
            })
            return result

        if org:
            event.organization_id = org.id
            # Hard-block inbound AI answering when subscription 30-day window expired
            # (CRM / history remain available — only calling stops).
            try:
                from app.services.plan_quota_service import assert_org_can_place_calls

                assert_org_can_place_calls(db, org)
            except HTTPException as he:
                event.status = "REJECTED_SUBSCRIPTION"
                db.commit()
                result.update({
                    "routed": False,
                    "organization_id": org.id,
                    "calling_blocked": True,
                    "error": str(he.detail),
                    "called_number": called_number,
                })
                return result

            event.status = "PROCESSED"
            db.commit()

            from app.services.lead_orchestrator import lead_orchestrator
            from app.services.training_context import resolve_call_training
            from app.services import voice_service_client as voice_service

            routed_project_id = routed_project.id if routed_project else None
            training = resolve_call_training(db, org.id, routed_project_id)
            if called_number:
                voice_service.sync_inbound_training(
                    _normalize_phone(called_number) or called_number,
                    concept=training.get("concept"),
                    welcome_message=training.get("welcome_message"),
                    agent_name=training.get("agent_name"),
                    org_id=org.id,
                )
            caller_name = payload.get("caller_name") or f"Caller {_normalize_phone(caller_number)[-4:]}"
            try:
                call_res = await lead_orchestrator.execute_instant_lead_call(
                    db_sql=db,
                    name=caller_name,
                    phone=_normalize_phone(caller_number),
                    email=None,
                    city="Hyderabad",
                    lead_context=payload.get("summary") or "Inbound Number Call — AI answered company line",
                    target_goal="Book Consultation",
                    organization_id=org.id,
                    project_id=routed_project.id if routed_project else None,
                    source="Number Call (Inbound)",
                    call_source="NUMBER_CALL",
                    direction="INBOUND",
                    called_number=_normalize_phone(called_number) or org.receiving_phone_number or org.contact_phone,
                    platform_source="Inbound Telephony",
                    idempotency_key=idempotency_key or f"inbound_{org.id}_{_normalize_phone(caller_number)}_{int(time.time()) // 30}",
                    book_appointment=True,
                )
            except HTTPException as he:
                event.status = "REJECTED_SUBSCRIPTION"
                db.commit()
                result.update({
                    "routed": False,
                    "organization_id": org.id,
                    "calling_blocked": True,
                    "error": str(he.detail),
                })
                return result
            result.update({
                "routed": True,
                "organization_id": org.id,
                "call_id": call_res.get("call_id"),
                "call_code": call_res.get("call_code"),
                "call_source": "NUMBER_CALL",
                "direction": "INBOUND",
                "duplicate": call_res.get("duplicate", False),
                "appointment_id": call_res.get("appointment_id"),
            })

    return result


class InboundSimulatePayload(BaseModel):
    caller_number: str
    called_number: Optional[str] = None
    organization_id: Optional[str] = None
    project_id: Optional[str] = None
    caller_name: Optional[str] = None
    book_appointment: bool = True


@router.post("/telephony/inbound-simulate")
async def simulate_inbound_number_call(
    payload: InboundSimulatePayload,
    db: Session = Depends(get_db),
    _admin=Depends(get_current_admin),
):
    """Dev/ops helper (platform admin only, disabled in production): simulate an inbound Number Call."""
    if settings.APP_ENV == "production":
        raise HTTPException(status_code=404, detail="Not found")
    org = None
    if payload.organization_id:
        org = db.query(Organization).filter(Organization.id == payload.organization_id).first()
    called = payload.called_number
    if not org and called:
        org = _resolve_org_by_receiving_number(db, called)
    if not org:
        raise HTTPException(
            status_code=404,
            detail="No client mapped — provide organization_id or a known receiving called_number (no default-org fallback)",
        )

    receiving = called or org.receiving_phone_number or org.contact_phone
    if not receiving:
        raise HTTPException(status_code=400, detail="Client has no receiving phone number configured")
    from app.services.lead_orchestrator import lead_orchestrator
    _org2, routed_project = _resolve_route_by_receiving_number(db, receiving) if receiving else (None, None)
    result = await lead_orchestrator.execute_instant_lead_call(
        db_sql=db,
        name=payload.caller_name or f"Caller {_normalize_phone(payload.caller_number)[-4:]}",
        phone=_normalize_phone(payload.caller_number),
        lead_context="Inbound Number Call — AI answered company receiving line",
        target_goal="Book Consultation" if payload.book_appointment else "Lead Qualification",
        organization_id=org.id,
        project_id=payload.project_id or (routed_project.id if routed_project else None),
        source="Number Call (Inbound)",
        call_source="NUMBER_CALL",
        direction="INBOUND",
        called_number=_normalize_phone(receiving),
        platform_source="Inbound Telephony",
        idempotency_key=f"sim_inbound_{org.id}_{_normalize_phone(payload.caller_number)}_{uuid.uuid4().hex[:8]}",
        book_appointment=payload.book_appointment,
    )
    return {
        "success": True,
        "organization_id": org.id,
        "receiving_number": receiving,
        **result
    }


class ReceivingNumberPayload(BaseModel):
    organization_id: Optional[str] = None
    receiving_phone_number: str


@router.get("/telephony/receiving-number")
def get_receiving_number(
    organization_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Client portal: always scoped to the authenticated organization."""
    org_id = current_user.organization_id
    if organization_id and organization_id not in ("", org_id):
        raise HTTPException(status_code=403, detail="Cannot access another client's receiving number")
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    return {
        "organization_id": org.id,
        "organization_name": org.name,
        "receiving_phone_number": org.receiving_phone_number or "",
        "contact_phone": org.contact_phone or "",
    }


@router.put("/telephony/receiving-number")
def update_receiving_number(
    payload: ReceivingNumberPayload,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Client portal: update only the authenticated client's DID."""
    org_id = current_user.organization_id
    if payload.organization_id and payload.organization_id not in ("", org_id):
        raise HTTPException(status_code=403, detail="Cannot update another client's receiving number")
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    org.receiving_phone_number = _normalize_phone(payload.receiving_phone_number) or payload.receiving_phone_number
    db.commit()

    return {
        "success": True,
        "organization_id": org.id,
        "receiving_phone_number": org.receiving_phone_number,
    }


@router.post("/ai")
async def ai_event_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_telephony_signature: Optional[str] = Header(None, alias="X-Telephony-Signature"),
):
    """AI turn events from the voice platform. Signed like /telephony (HMAC-SHA256 of the body)."""
    raw = await request.body()
    _verify_telephony_signature(raw, x_telephony_signature)
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="JSON object expected")
    event = WebhookEvent(
        event_type=payload.get("event", "SPEECH_RECOGNITION_TURN"),
        provider="AI",
        payload=payload,
        status="PROCESSED"
    )
    db.add(event)
    db.commit()
    return {"status": "ok", "event_id": event.id}
