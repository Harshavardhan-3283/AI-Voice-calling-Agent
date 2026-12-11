import hashlib
import hmac
import json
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
from app.services.platform_permissions import assert_website_integrations_enabled
from app.services.rate_limiter import check_lead_intake_rate_limits

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/public", tags=["Public Lead Intake"])

# Accepted names for the standard fields; the first one present wins.
_NAME_KEYS = ("name", "full_name", "fullname", "customer_name")
_PHONE_KEYS = ("phone", "mobile", "phone_number", "mobile_number", "contact_number")
_EMAIL_KEYS = ("email", "email_address")
_REQUIREMENT_KEYS = ("requirement", "requirements", "message", "notes", "enquiry", "inquiry", "comments")
_LANGUAGE_KEYS = ("preferred_language", "language", "lang")
_SOURCE_KEYS = ("platform_source", "source")
# Control fields: read by the endpoint, never stored as form data.
_CONTROL_KEYS = {
    "api_key",
    "hp",
    "website_url_hp",
    "consent_given",
    "consent_text",
    "idempotency_key",
    "project_id",
    "preferred_language",
    "language",
    "lang",
    "platform_source",
    "source",
}
MAX_EXTRA_FIELDS = 50
MAX_FIELD_LENGTH = 1000
CONTACT_FORM_SOURCE = "Contact Us Website"
CONTACT_FORM_MAX_DELAY_SECONDS = 5


def _first(data: Dict[str, Any], keys: tuple) -> str:
    for key in keys:
        value = data.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _extra_form_fields(data: Dict[str, Any]) -> Dict[str, str]:
    """Every other field the website form sent, as short strings (bounded in count and size)."""
    known = set(_NAME_KEYS + _PHONE_KEYS + _EMAIL_KEYS + _REQUIREMENT_KEYS) | _CONTROL_KEYS
    extras: Dict[str, str] = {}
    for key, value in data.items():
        key = str(key).strip()[:64]
        if not key or key in known or value is None or len(extras) >= MAX_EXTRA_FIELDS:
            continue
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
        if text.strip():
            extras[key] = text.strip()[:MAX_FIELD_LENGTH]
    return extras


def _find_known_dnc_lead(db: Session, org_id: str, phone: str, unprefixed_phone: str) -> Optional[Lead]:
    return (
        db.query(Lead)
        .filter(
            Lead.organization_id == org_id,
            Lead.phone.in_([phone, unprefixed_phone]),
            Lead.is_dnc.is_(True),
        )
        .first()
    )


def _queue_auto_call(db: Session, org: Organization, lead: Lead, consent_text: str, form_fields: Dict[str, str]) -> Dict[str, Any]:
    """Queue the lead as an Instant Call → Auto call, honouring the org's limits and call delay."""
    from app.api.v1.leads import InstantCallPayload, assert_org_can_call
    from app.services.call_queue_service import enqueue_outbound_call

    delay = org.auto_call_delay_seconds if org.auto_call_delay_seconds is not None else 30
    if (lead.source or "").strip().casefold() == CONTACT_FORM_SOURCE.casefold():
        delay = min(max(0, int(delay)), CONTACT_FORM_MAX_DELAY_SECONDS)
    key = f"api_lead_{lead.id}"
    instant = InstantCallPayload(
        name=lead.name,
        phone=lead.phone,
        project_id=lead.project_id,
        email=lead.email,
        city=form_fields.get("city"),
        lead_context=lead.requirement or "Website enquiry",
        call_source="INSTANT_AUTO",
        call_type="form_submission",
        platform_source=(lead.source or "Website API")[:128],
        event_id=key,
        preferred_language=lead.preferred_language,
        consent_given=True,
        consent_text=consent_text,
        consent_captured_by="Website form (API key)",
        form_fields=form_fields,
    )
    try:
        from app.services.project_service import assert_project_callable

        assert_project_callable(db, org.id, lead.project_id)
        assert_org_can_call(db, org.id)
        queued = enqueue_outbound_call(
            db,
            organization_id=org.id,
            project_id=lead.project_id,
            name=lead.name,
            phone=lead.phone,
            lead_id=lead.id,
            call_source="INSTANT_AUTO",
            idempotency_key=key,
            payload={"instant_call": instant.model_dump(), "source": lead.source or "Website API"},
            max_attempts=3,
            delay_seconds=delay,
        )
    except HTTPException as exc:
        # The lead is kept; only the AI call is blocked (plan expired, minutes used up, ...).
        lead.call_status = "BLOCKED"
        lead.call_skip_reason = str(exc.detail)[:64]
        db.commit()
        return {"status": "BLOCKED", "reason": str(exc.detail)}
    if not queued.get("success"):
        lead.call_status = "BLOCKED"
        lead.call_skip_reason = str(queued.get("error") or "Call could not be queued")[:64]
        db.commit()
        return {"status": "BLOCKED", "reason": str(queued.get("error") or "Call could not be queued")}

    lead.call_status = "QUEUED"
    lead.call_skip_reason = None
    db.commit()
    return {
        "status": "QUEUED",
        "delay_seconds": delay,
        "scheduled_for": (datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat(),
    }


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
    if (org.status or "").upper() == "DEACTIVATED":
        raise HTTPException(status_code=403, detail="Client account is deactivated")
    if not getattr(org, "is_access_approved", True):
        raise HTTPException(status_code=403, detail="Account access is pending approval")
    assert_website_integrations_enabled(org)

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
    raw_phone = _first(raw_body_data, _PHONE_KEYS)
    clean_phone = _normalise_indian_mobile(raw_phone)
    if not clean_phone:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid Indian mobile number. Must be a 10-digit number starting with 6, 7, 8, or 9.",
        )
    # Stored like Instant Call stores it, so the call reuses this lead.
    lead_phone = f"+91{clean_phone}"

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
            Lead.phone.in_([lead_phone, clean_phone]),
            Lead.created_at >= cutoff_24h,
        )
        .order_by(Lead.created_at.desc())
        .first()
    )

    form_fields = _extra_form_fields(raw_body_data)

    if existing_recent:
        # Update notes / requirement and form fields without triggering a duplicate call
        new_req = _first(raw_body_data, _REQUIREMENT_KEYS)
        if new_req and new_req not in (existing_recent.requirement or ""):
            existing_recent.requirement = f"{existing_recent.requirement}; {new_req}" if existing_recent.requirement else new_req
        if form_fields:
            existing_recent.custom_fields = {**(existing_recent.custom_fields or {}), **form_fields}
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
    from app.services.project_service import resolve_write_project_id

    requested_project_id = str(raw_body_data.get("project_id") or "").strip() or None
    try:
        resolved_project_id = resolve_write_project_id(db, org.id, requested_project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found for this organization")

    now_utc = datetime.now(timezone.utc)
    consent_h = hashlib.sha256(consent_text.encode("utf-8")).hexdigest()

    lead_name = _first(raw_body_data, _NAME_KEYS) or "Website Visitor"
    lead_email = _first(raw_body_data, _EMAIL_KEYS) or None
    lead_company = str(raw_body_data.get("company") or "").strip() or None
    lead_req = (_first(raw_body_data, _REQUIREMENT_KEYS)[:2000] or None)
    lead_lang = _first(raw_body_data, _LANGUAGE_KEYS)[:32] or None
    lead_source = (_first(raw_body_data, _SOURCE_KEYS) or "Website Form")[:64]

    known_dnc = _find_known_dnc_lead(db, org.id, lead_phone, clean_phone)
    new_lead = Lead(
        organization_id=org.id,
        project_id=resolved_project_id,
        name=lead_name[:255],
        phone=lead_phone,
        email=lead_email,
        company=lead_company,
        requirement=lead_req,
        preferred_language=lead_lang,
        custom_fields={
            **form_fields,
            "messaging_consent": True,
            "consent_text": consent_text,
            "inquiry": lead_req,
            "intake_channel": "public_api",
            "api_key_id": api_key_record.id,
            "api_key_name": api_key_record.name,
        },
        source=lead_source,
        idempotency_key=idempotency_key,
        is_dnc=bool(known_dnc),
        consent_text=consent_text,
        consent_hash=consent_h,
        consent_timestamp=now_utc,
        consent_ip_hash=ip_hash,
        consent_user_agent=user_agent,
        call_status="BLOCKED" if known_dnc else "IDLE",
        call_skip_reason="Do not call list" if known_dnc else None,
    )
    db.add(new_lead)
    db.commit()
    db.refresh(new_lead)

    # 10. Automatic call: queued as an Instant Call → Auto call when the org enabled auto-calling
    call_info: Dict[str, Any] = {"status": "IDLE", "reason": "Auto-call for website leads is turned off"}
    if known_dnc:
        call_info = {"status": "BLOCKED", "reason": "Number is on the do-not-call list"}
    elif getattr(org, "auto_call_new_leads", False):
        call_info = _queue_auto_call(db, org, new_lead, consent_text, form_fields)

    response.status_code = status.HTTP_201_CREATED
    return {
        "id": new_lead.id,
        "lead_id": new_lead.id,
        "project_id": new_lead.project_id,
        "name": new_lead.name,
        "phone": new_lead.phone,
        "source": new_lead.source,
        "call_status": new_lead.call_status or "IDLE",
        "call_scheduled_for": call_info.get("scheduled_for"),
        "consent_proof_hash": new_lead.consent_hash,
        "status": "created",
        "message": "Lead received successfully.",
        "call": call_info,
    }
