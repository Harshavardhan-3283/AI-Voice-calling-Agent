"""Post-Call Follow-up webhooks (WhatsApp routes & actions removed in Phase 1)."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.follow_up_service import follow_up_service

router = APIRouter(tags=["Post-Call Follow-up"])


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
