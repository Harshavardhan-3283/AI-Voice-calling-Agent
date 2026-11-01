"""Client-scoped Post-Call Follow-up settings, test sends, history, and provider webhooks."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.models import User
from app.services.follow_up_service import follow_up_service
from app.services.whatsapp_service import whatsapp_service

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Post-Call Follow-up"])


class FollowUpSettingsUpdate(BaseModel):
    enabled: Optional[bool] = None
    preferred_channel: Optional[str] = None
    brochure_pdf_url: Optional[str] = None
    website_url: Optional[str] = None
    maps_url: Optional[str] = None
    site_visit_address: Optional[str] = None
    rule_interested_send_brochure: Optional[bool] = None
    rule_appointment_send_confirmation: Optional[bool] = None
    rule_site_visit_send_location: Optional[bool] = None
    require_messaging_consent: Optional[bool] = None
    templates: Optional[Dict[str, Any]] = None
    whatsapp_phone_number_id: Optional[str] = None
    whatsapp_business_account_id: Optional[str] = None
    sms_provider: Optional[str] = None
    sms_sender_id: Optional[str] = None
    test_phone: Optional[str] = None
    # Secrets (write-only)
    whatsapp_access_token: Optional[str] = None
    sms_auth_key: Optional[str] = None
    twilio_account_sid: Optional[str] = None
    twilio_auth_token: Optional[str] = None
    msg91_dlt_template_id: Optional[str] = None
    secrets: Optional[Dict[str, str]] = None


class TestMessagePayload(BaseModel):
    channel: str = Field(default="WHATSAPP", description="WHATSAPP | SMS | BOTH")
    to_phone: Optional[str] = None
    include_pdf: bool = True


@router.get("/settings")
def get_follow_up_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    row = follow_up_service.get_or_create_settings(db, current_user.organization_id)
    return follow_up_service.serialize_settings(row)


@router.put("/settings")
def update_follow_up_settings(
    payload: FollowUpSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    from app.services.platform_permissions import whatsapp_assert_enabled

    org = current_user.organization
    if org:
        whatsapp_assert_enabled(org)
    data = payload.model_dump(exclude_unset=True)
    # Flatten secret fields into secrets dict
    secrets = dict(data.pop("secrets", None) or {})
    for key in (
        "whatsapp_access_token",
        "sms_auth_key",
        "twilio_account_sid",
        "twilio_auth_token",
        "msg91_dlt_template_id",
    ):
        if key in data and data[key] is not None:
            secrets[key] = data.pop(key)
    if secrets:
        data["secrets"] = secrets
    if data.get("preferred_channel"):
        ch = str(data["preferred_channel"]).upper()
        if ch not in ("WHATSAPP", "SMS", "BOTH"):
            raise HTTPException(status_code=400, detail="preferred_channel must be WHATSAPP, SMS, or BOTH")
        data["preferred_channel"] = ch
    row = follow_up_service.update_settings(db, current_user.organization_id, data)
    return {
        "success": True,
        "message": "Follow-up settings saved",
        "settings": follow_up_service.serialize_settings(row),
    }


@router.post("/test")
async def send_test_follow_up(
    payload: TestMessagePayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    result = await follow_up_service.send_test_message(
        db,
        organization_id=current_user.organization_id,
        channel=payload.channel,
        to_phone=payload.to_phone,
        include_pdf=payload.include_pdf,
    )
    if not result.get("success") and result.get("error"):
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.get("/messages")
def list_follow_up_messages(
    limit: int = Query(50, ge=1, le=200),
    call_session_id: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    return follow_up_service.list_messages(
        db,
        current_user.organization_id,
        limit=limit,
        call_session_id=call_session_id,
    )


# --- Provider webhooks (public; secured by verify token / shared secrets) ---


@router.get("/webhooks/whatsapp")
async def whatsapp_webhook_verify(request: Request) -> Any:
    """Meta WhatsApp webhook verification challenge."""
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")
    expected = whatsapp_service.webhook_verify_token
    if mode == "subscribe" and token == expected and challenge:
        return int(challenge) if challenge.isdigit() else challenge
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("/webhooks/whatsapp")
async def whatsapp_webhook_events(
    request: Request,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Delivery / read / failure + inbound reply stubs from Meta Cloud API."""
    raw_body = await request.body()
    signature = request.headers.get("x-hub-signature-256") or request.headers.get("X-Hub-Signature-256")

    from app.core.config import settings as app_settings
    is_prod = (getattr(app_settings, "APP_ENV", "development") or "development").strip().lower() == "production"
    app_secret = os.getenv("WHATSAPP_APP_SECRET") or getattr(app_settings, "WHATSAPP_APP_SECRET", "") or getattr(whatsapp_service, "app_secret", "")

    if not app_secret:
        if is_prod:
            logger.error("[FollowUp] WhatsApp webhook rejected: WHATSAPP_APP_SECRET is unset in production")
            raise HTTPException(status_code=403, detail="Webhook secret not configured")
    else:
        if not signature or not signature.startswith("sha256="):
            logger.warning("[FollowUp] WhatsApp webhook rejected: missing or invalid signature header")
            raise HTTPException(status_code=403, detail="Invalid signature")
        expected_sig = signature[len("sha256="):]
        computed_sig = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(computed_sig, expected_sig):
            logger.warning("[FollowUp] WhatsApp webhook rejected: signature mismatch")
            raise HTTPException(status_code=403, detail="Signature mismatch")

    try:
        body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
    except Exception:
        body = {}
    try:
        for entry in body.get("entry") or []:
            for change in entry.get("changes") or []:
                value = change.get("value") or {}
                for status_obj in value.get("statuses") or []:
                    mid = status_obj.get("id")
                    st = status_obj.get("status")  # sent, delivered, read, failed
                    errors = status_obj.get("errors") or []
                    err_msg = None
                    if errors:
                        err_msg = errors[0].get("title") or errors[0].get("message")
                    if mid and st:
                        follow_up_service.update_delivery_status(
                            db,
                            provider_message_id=mid,
                            status=st,
                            error=err_msg,
                        )
                # Inbound replies — log only (opt-out keyword handling)
                for message in value.get("messages") or []:
                    text = ((message.get("text") or {}).get("body") or "").strip().upper()
                    if text in ("STOP", "UNSUBSCRIBE", "CANCEL", "OPTOUT"):
                        raw_from = str(message.get("from") or "")
                        masked_from = f"***{raw_from[-4:]}" if len(raw_from) >= 4 else "****"
                        logger.info(
                            "[FollowUp] Opt-out keyword from %s",
                            masked_from,
                        )
    except Exception:
        logger.exception("[FollowUp] WhatsApp webhook processing error")
    return {"success": True}


@router.post("/webhooks/sms/{provider}")
async def sms_delivery_webhook(
    provider: str,
    request: Request,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """MSG91 / Twilio delivery callbacks."""
    try:
        content_type = request.headers.get("content-type", "")
        if "application/json" in content_type:
            body = await request.json()
        else:
            form = await request.form()
            body = dict(form)
    except Exception:
        body = {}

    provider_u = provider.upper()
    mid = None
    status = None
    error = None

    if provider_u == "TWILIO":
        mid = body.get("MessageSid") or body.get("SmsSid")
        status = body.get("MessageStatus") or body.get("SmsStatus")
        error = body.get("ErrorMessage")
    else:
        # MSG91-style
        mid = body.get("requestId") or body.get("messageId") or body.get("request_id")
        status = body.get("status") or body.get("desc")
        error = body.get("failedReason") or body.get("error")

    if mid and status:
        follow_up_service.update_delivery_status(
            db,
            provider_message_id=str(mid),
            status=str(status),
            error=str(error) if error else None,
        )
    return {"success": True}
