import hashlib
import hmac
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.config import settings
from app.models.models import ApiKey, Lead, Organization
from app.services.api_key_service import verify_api_key
from app.services.rate_limiter import check_lead_intake_rate_limits
from app.services.voice_service_client import dispatch_lead

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/public", tags=["Public Lead Intake"])


def _normalise_indian_mobile(phone: str) -> Optional[str]:
    """Validate and normalise to 10-digit Indian mobile number."""
    if not phone:
        return None
    raw = "".join(ch for ch in str(phone) if ch.isdigit())
    if raw.startswith("91") and len(raw) == 12:
        raw = raw[2:]
    elif raw.startswith("0") and len(raw) == 11:
        raw = raw[1:]
    if len(raw) == 10 and raw[0] in "6789":
        return raw
    return None


def _hash_ip(ip: str) -> str:
    secret = (settings.SECRET_KEY or "fallback-secret-for-hashing").encode("utf-8")
    return hmac.new(secret, ip.encode("utf-8"), hashlib.sha256).hexdigest()


@router.options("/leads")
def public_leads_options(request: Request, response: Response):
    """Handle CORS preflight for website forms."""
    origin = request.headers.get("origin") or "*"
    response.headers["Access-Control-Allow-Origin"] = origin
    response.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = (
        "Content-Type, X-Api-Key, X-API-Key, Idempotency-Key, X-Idempotency-Key, Accept"
    )
    response.headers["Access-Control-Max-Age"] = "86400"
    return Response(status_code=204)


@router.post("/leads", status_code=status.HTTP_202_ACCEPTED)
async def submit_public_lead(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    x_api_key: Optional[str] = Header(None, alias="X-Api-Key"),
    x_api_key_upper: Optional[str] = Header(None, alias="X-API-Key"),
    idempotency_key_header: Optional[str] = Header(None, alias="Idempotency-Key"),
    x_idempotency_key_header: Optional[str] = Header(None, alias="X-Idempotency-Key"),
):
    """Public lead capture endpoint.
    - Accepts both application/json and application/x-www-form-urlencoded.
    - Authenticated via publishable or secret API key.
    - Enforces proof of consent, honeypot protection, origin validation, rate limits, and 24h deduplication.
    - Automatically triggers call dispatch if enabled on the organization.
    """
    origin = request.headers.get("origin")
    if origin:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"

    content_type = request.headers.get("content-type", "").lower()
    raw_body_data: Dict[str, Any] = {}

    if "application/json" in content_type:
        try:
            raw_body_data = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid JSON body")
    elif "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        raw_body_data = dict(form)
    else:
        # Fallback try json or query
        try:
            raw_body_data = await request.json()
        except Exception:
            raw_body_data = dict(request.query_params)

    # 1. API Key resolution
    raw_api_key = (
        x_api_key
        or x_api_key_upper
        or raw_body_data.get("api_key")
        or request.query_params.get("api_key")
        or ""
    ).strip()

    if not raw_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key required. Pass X-Api-Key header or api_key parameter.",
        )

    api_key_record, auth_error = verify_api_key(db, raw_api_key, origin=origin)
    if not api_key_record or auth_error:
        is_forbidden = bool(
            origin and (
                "Secret keys" in (auth_error or "")
                or "Origin" in (auth_error or "")
                or "not permitted" in (auth_error or "")
            )
        )
        status_code = status.HTTP_403_FORBIDDEN if is_forbidden else status.HTTP_401_UNAUTHORIZED
        raise HTTPException(status_code=status_code, detail=auth_error or "Invalid API key")

    org = db.query(Organization).filter(Organization.id == api_key_record.organization_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    # 2. Honeypot check
    honeypot = str(raw_body_data.get("hp") or raw_body_data.get("website_url_hp") or "").strip()
    if honeypot:
        logger.info("[honeypot] Discarding bot lead submission with filled hp: %s", honeypot[:20])
        return {
            "lead_id": "disc_hp",
            "status": "accepted",
            "message": "Lead received successfully.",
            "call": {"status": "skipped", "reason": "honeypot"},
        }

    # 3. Phone validation
    raw_phone = str(raw_body_data.get("phone") or "").strip()
    clean_phone = _normalise_indian_mobile(raw_phone)
    if not clean_phone:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid Indian mobile number. Must be a 10-digit number starting with 6, 7, 8, or 9.",
        )

    # 4. Consent validation
    raw_consent = raw_body_data.get("consent_given")
    consent_given = False
    if isinstance(raw_consent, bool):
        consent_given = raw_consent
    elif isinstance(raw_consent, str):
        consent_given = raw_consent.lower() in ("true", "1", "yes", "on")

    if not consent_given:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Proof of consent required. The lead must agree to be contacted by our AI voice agent.",
        )

    consent_text = str(raw_body_data.get("consent_text") or "I agree to be contacted by an AI voice agent regarding property details.").strip()
    if len(consent_text) > 600:
        consent_text = consent_text[:600]

    # 5. Client IP & User Agent
    client_ip = request.client.host if request.client else "127.0.0.1"
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        client_ip = forwarded_for.split(",")[0].strip()
    ip_hash = _hash_ip(client_ip)
    user_agent = (request.headers.get("user-agent") or "Unknown")[:500]

    # 6. Rate limits
    allowed, rate_msg, retry_after = check_lead_intake_rate_limits(
        api_key_id=api_key_record.id,
        ip_hash=ip_hash,
        phone=clean_phone,
    )
    if not allowed:
        response.headers["Retry-After"] = str(retry_after)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=rate_msg,
        )

    # 7. Idempotency Key check (24h)
    idempotency_key = (
        idempotency_key_header
        or x_idempotency_key_header
        or request.headers.get("idempotency-key")
        or request.headers.get("x-idempotency-key")
        or raw_body_data.get("idempotency_key")
        or ""
    ).strip() or None

    if idempotency_key:
        existing_idem = (
            db.query(Lead)
            .filter(Lead.idempotency_key == idempotency_key)
            .first()
        )
        if existing_idem:
            if existing_idem.organization_id != org.id:
                raise HTTPException(status_code=409, detail="Idempotency key already used")
            return {
                "lead_id": existing_idem.id,
                "status": "accepted",
                "message": "Lead received (idempotent replay).",
                "call": {
                    "status": existing_idem.call_status or "IDLE",
                    "reason": existing_idem.call_skip_reason,
                },
            }

    # 8. Deduplication check (24h)
    cutoff_24h = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=24))
    existing_recent = (
        db.query(Lead)
        .filter(
            Lead.organization_id == org.id,
            Lead.phone == clean_phone,
            Lead.created_at >= cutoff_24h,
        )
        .order_by(Lead.created_at.desc())
        .first()
    )

    if existing_recent:
        # Update notes / requirement without triggering duplicate call
        new_req = str(raw_body_data.get("requirement") or "").strip()
        if new_req and new_req not in (existing_recent.requirement or ""):
            existing_recent.requirement = f"{existing_recent.requirement}; {new_req}" if existing_recent.requirement else new_req
            db.commit()

        return {
            "lead_id": existing_recent.id,
            "status": "accepted",
            "message": "Lead details updated. An inquiry was already received within the last 24 hours.",
            "call": {
                "status": "deduplicated",
                "reason": "Called or submitted within 24 hours",
            },
        }

    # 9. Create Lead record
    now_utc = datetime.now(timezone.utc)
    consent_h = hashlib.sha256(consent_text.encode("utf-8")).hexdigest()

    lead_name = str(raw_body_data.get("name") or "Website Visitor").strip()
    lead_email = str(raw_body_data.get("email") or "").strip() or None
    lead_company = str(raw_body_data.get("company") or "").strip() or None
    lead_req = str(raw_body_data.get("requirement") or "").strip() or None
    project_name = str(raw_body_data.get("project_name") or raw_body_data.get("project") or "").strip() or None

    new_lead = Lead(
        organization_id=org.id,
        name=lead_name,
        phone=clean_phone,
        email=lead_email,
        company=lead_company,
        requirement=lead_req,
        source="Website Form",
        idempotency_key=idempotency_key,
        is_dnc=False,
        consent_text=consent_text,
        consent_hash=consent_h,
        consent_timestamp=now_utc,
        consent_ip_hash=ip_hash,
        consent_user_agent=user_agent,
        call_status="IDLE",
        call_skip_reason=None,
    )
    db.add(new_lead)
    db.commit()
    db.refresh(new_lead)

    # 10. Automatic Call Dispatch (R4)
    auto_call_enabled = bool(getattr(org, "auto_call_new_leads", False))
    auto_delay = int(getattr(org, "auto_call_delay_seconds", 30))

    call_info: Dict[str, Any] = {"status": "IDLE"}

    if auto_call_enabled:
        dispatch_payload = {
            "phone": clean_phone,
            "name": new_lead.name,
            "crm_lead_id": new_lead.id,
            "project_name": project_name,
            "auto_call": True,
            "auto_call_delay_seconds": auto_delay,
            "consent": {
                "consent_text": consent_text,
                "consent_hash": consent_h,
                "timestamp": now_utc.isoformat(),
                "ip_hash": ip_hash,
                "user_agent": user_agent,
            },
        }

        dispatch_res = await dispatch_lead(dispatch_payload, org_id=org.id)
        if dispatch_res.ok:
            call_status_str = dispatch_res.data.get("status", "queued").upper()
            call_skip_reason = dispatch_res.data.get("reason")
            new_lead.call_status = call_status_str
            new_lead.call_skip_reason = call_skip_reason
            db.commit()

            call_info = {
                "status": call_status_str,
                "reason": call_skip_reason,
                "delay_seconds": auto_delay if call_status_str == "QUEUED" else 0,
                "voice_lead_id": dispatch_res.data.get("voice_lead_id"),
                "scheduled_for": dispatch_res.data.get("scheduled_for"),
            }
        else:
            # Voice service down / unavailable -> pending dispatch
            logger.warning("[lead-intake] Voice platform dispatch failed (%s): %s", dispatch_res.status_code, dispatch_res.error)
            new_lead.call_status = "PENDING_DISPATCH"
            new_lead.call_skip_reason = "voice_service_offline"
            db.commit()

            call_info = {
                "status": "PENDING_DISPATCH",
                "reason": "Voice service unavailable, queued for automatic retry",
            }

    response.status_code = status.HTTP_201_CREATED
    return {
        "id": new_lead.id,
        "lead_id": new_lead.id,
        "name": new_lead.name,
        "phone": new_lead.phone,
        "call_status": new_lead.call_status or "IDLE",
        "call_scheduled_for": call_info.get("scheduled_for"),
        "consent_proof_hash": new_lead.consent_hash,
        "status": "created",
        "message": "Lead received successfully.",
        "call": call_info,
    }
