"""Post-call follow-up APIs: SMS callbacks and WhatsApp setup verification only in Phase 1."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from typing import Any, Dict, Mapping
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.services.follow_up_service import follow_up_service
from app.services.whatsapp_service import WhatsAppWebhookConfigurationError, whatsapp_service

router = APIRouter(tags=["Post-Call Follow-up"])

_ALLOWED_SMS_PROVIDERS = {"TWILIO", "MSG91"}
_ALLOWED_DELIVERY_STATUSES = {"QUEUED", "SENT", "DELIVERED", "READ", "FAILED", "UNDELIVERED"}


@router.get("/webhooks/whatsapp", response_class=PlainTextResponse)
def verify_whatsapp_webhook(
    request: Request,
) -> PlainTextResponse:
    """Handle Meta's webhook setup handshake; no event-delivery webhook is enabled in Phase 1."""
    query = request.query_params
    mode = query.get("hub.mode", "")
    verify_token = query.get("hub.verify_token", "")
    challenge = query.get("hub.challenge", "")
    # Meta requires the token in the query string. Clear it before the request completes so
    # ASGI access logging cannot emit the verification token.
    request.scope["query_string"] = b""
    try:
        accepted = whatsapp_service.verify_webhook_challenge(mode, verify_token)
    except WhatsAppWebhookConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    if not accepted:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid WhatsApp webhook verification.")
    return PlainTextResponse(content=challenge)


def _verify_twilio_signature(request: Request, params: Mapping[str, Any], auth_token: str) -> bool:
    """Verify Twilio X-Twilio-Signature (HMAC-SHA1 over exact URL + sorted form parameters)."""
    sig = (request.headers.get("X-Twilio-Signature") or "").strip()
    if not sig or not auth_token:
        return False

    public_base = (getattr(settings, "PUBLIC_API_URL", "") or "").strip().rstrip("/")
    candidate_urls = [str(request.url)]
    if public_base:
        q = f"?{request.url.query}" if request.url.query else ""
        candidate_urls.insert(0, f"{public_base}{request.url.path}{q}")

    param_suffix = "".join(f"{k}{params[k]}" for k in sorted(params.keys()))
    token_bytes = auth_token.encode("utf-8")
    for url in candidate_urls:
        mac = hmac.new(token_bytes, f"{url}{param_suffix}".encode("utf-8"), hashlib.sha1).digest()
        expected = base64.b64encode(mac).decode("ascii")
        if hmac.compare_digest(expected, sig):
            return True
    return False


def _verify_msg91_request(request: Request, raw_body: bytes, secret: str) -> bool:
    """Verify MSG91 callback via X-MSG91-Signature HMAC-SHA256 or constant-time webhook secret."""
    if not secret:
        return False

    hmac_sig = (request.headers.get("X-MSG91-Signature") or "").strip()
    if hmac_sig:
        expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, hmac_sig)

    auth_hdr = (request.headers.get("Authorization") or "").strip()
    bearer = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else ""
    provided = (
        (request.headers.get("X-Webhook-Secret") or "").strip()
        or bearer
        or (request.query_params.get("secret") or "").strip()
    )
    if not provided:
        return False
    return hmac.compare_digest(provided, secret)


@router.post("/webhooks/sms/{provider}")
async def sms_delivery_webhook(
    provider: str,
    request: Request,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """MSG91 / Twilio delivery callbacks with mandatory signature / shared-secret authentication."""
    provider_u = (provider or "").strip().upper()
    if provider_u not in _ALLOWED_SMS_PROVIDERS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unsupported SMS webhook provider.")

    raw_body = await request.body()
    content_type = (request.headers.get("content-type") or "").lower()
    body: Dict[str, Any] = {}
    if raw_body:
        try:
            if "application/json" in content_type:
                parsed = json.loads(raw_body.decode("utf-8"))
                body = parsed if isinstance(parsed, dict) else {}
            else:
                body = dict(parse_qsl(raw_body.decode("utf-8"), keep_blank_values=True))
        except Exception:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed webhook payload.")

    if provider_u == "TWILIO":
        auth_token = (getattr(settings, "TWILIO_AUTH_TOKEN", "") or "").strip()
        if not auth_token:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Twilio webhook authentication is not configured.",
            )
        if not _verify_twilio_signature(request, body, auth_token):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid Twilio webhook signature.",
            )
        mid = body.get("MessageSid") or body.get("SmsSid")
        delivery_status = body.get("MessageStatus") or body.get("SmsStatus")
        error = body.get("ErrorMessage")
    else:
        msg91_secret = (getattr(settings, "MSG91_WEBHOOK_SECRET", "") or "").strip()
        if not msg91_secret:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="MSG91 webhook authentication is not configured.",
            )
        if not _verify_msg91_request(request, raw_body, msg91_secret):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid MSG91 webhook authentication.",
            )
        mid = body.get("requestId") or body.get("messageId") or body.get("request_id")
        delivery_status = body.get("status") or body.get("desc")
        error = body.get("failedReason") or body.get("error")

    if delivery_status is not None and str(delivery_status).strip():
        status_u = str(delivery_status).strip().upper()
        if status_u not in _ALLOWED_DELIVERY_STATUSES:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported delivery status.")
        if mid:
            clean_error = (
                re.sub(r"[\x00-\x1f\x7f]", " ", str(error)).strip()[:500]
                if error
                else None
            )
            follow_up_service.update_delivery_status(
                db,
                provider_message_id=str(mid),
                status=status_u,
                error=clean_error,
            )
    return {"success": True}
