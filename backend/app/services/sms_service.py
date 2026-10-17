"""Configurable SMS provider (MSG91 / Twilio) for post-call follow-ups."""
from __future__ import annotations

import logging
import os
import re
from typing import Any, Dict, Optional

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


def normalize_e164(phone: str, default_cc: str = "91") -> str:
    digits = re.sub(r"\D", "", phone or "")
    if not digits:
        return ""
    if len(digits) == 10:
        digits = f"{default_cc}{digits}"
    if digits.startswith("00"):
        digits = digits[2:]
    return digits


class SmsService:
    def __init__(self) -> None:
        self.default_provider = os.getenv("SMS_PROVIDER", "MSG91").upper()

    async def send_sms(
        self,
        *,
        to_phone: str,
        body: str,
        provider: str = "MSG91",
        sender_id: Optional[str] = None,
        auth_key: Optional[str] = None,
        auth_token: Optional[str] = None,
        account_sid: Optional[str] = None,
        dlt_template_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        clean = normalize_e164(to_phone)
        if not clean or len(clean) < 10:
            return {
                "success": False,
                "status": "FAILED",
                "error": "Invalid phone number",
                "to_phone": to_phone,
            }
        if not (body or "").strip():
            return {
                "success": False,
                "status": "FAILED",
                "error": "Empty SMS body",
                "to_phone": f"+{clean}",
            }

        # SMS must not carry PDF attachments — links only
        provider = (provider or self.default_provider or "MSG91").upper()
        if provider == "TWILIO":
            return await self._send_twilio(
                to_phone=clean,
                body=body.strip(),
                account_sid=account_sid or getattr(settings, "TWILIO_ACCOUNT_SID", "") or os.getenv("TWILIO_ACCOUNT_SID", ""),
                auth_token=auth_token or getattr(settings, "TWILIO_AUTH_TOKEN", "") or os.getenv("TWILIO_AUTH_TOKEN", ""),
                from_number=sender_id or getattr(settings, "TWILIO_FROM_NUMBER", "") or os.getenv("TWILIO_FROM_NUMBER", ""),
            )
        return await self._send_msg91(
            to_phone=clean,
            body=body.strip(),
            auth_key=auth_key or getattr(settings, "MSG91_AUTH_KEY", "") or os.getenv("MSG91_AUTH_KEY", ""),
            sender_id=sender_id or getattr(settings, "MSG91_SENDER_ID", "") or os.getenv("MSG91_SENDER_ID", "KARNIP"),
            dlt_template_id=dlt_template_id or os.getenv("MSG91_DLT_TEMPLATE_ID", ""),
        )

    async def _send_msg91(
        self,
        *,
        to_phone: str,
        body: str,
        auth_key: str,
        sender_id: str,
        dlt_template_id: str = "",
    ) -> Dict[str, Any]:
        if not auth_key:
            return {
                "success": False,
                "status": "FAILED",
                "error": "MSG91 auth key not configured",
                "provider": "MSG91",
                "to_phone": f"+{to_phone}",
                "configured": False,
            }
        try:
            payload: Dict[str, Any] = {
                "sender": sender_id or "KARNIP",
                "route": "4",
                "country": "91",
                "sms": [{"message": body, "to": [to_phone]}],
            }
            if dlt_template_id:
                payload["DLT_TE_ID"] = dlt_template_id
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    "https://control.msg91.com/api/v2/sendsms",
                    headers={"authkey": auth_key, "Content-Type": "application/json"},
                    json=payload,
                )
                data = {}
                try:
                    data = resp.json()
                except Exception:
                    data = {"raw": resp.text}
                ok = resp.status_code in (200, 201) and str(data.get("type", "")).lower() in ("success", "")
                # MSG91 often returns type=success
                if resp.status_code in (200, 201) and data.get("type") == "success":
                    ok = True
                elif resp.status_code in (200, 201) and not data.get("message"):
                    ok = True
                msg_id = None
                if isinstance(data.get("message"), str):
                    msg_id = data.get("message")
                elif isinstance(data.get("message"), list) and data["message"]:
                    msg_id = str(data["message"][0])
                return {
                    "success": ok,
                    "status": "SENT" if ok else "FAILED",
                    "provider": "MSG91",
                    "provider_message_id": msg_id,
                    "to_phone": f"+{to_phone}",
                    "http_status": resp.status_code,
                    "error": None if ok else (data.get("message") or resp.text or "MSG91 send failed"),
                    "raw": data,
                }
        except Exception as exc:
            logger.exception("[SMS] MSG91 error")
            return {
                "success": False,
                "status": "FAILED",
                "provider": "MSG91",
                "error": str(exc),
                "to_phone": f"+{to_phone}",
            }

    async def _send_twilio(
        self,
        *,
        to_phone: str,
        body: str,
        account_sid: str,
        auth_token: str,
        from_number: str,
    ) -> Dict[str, Any]:
        if not (account_sid and auth_token and from_number):
            return {
                "success": False,
                "status": "FAILED",
                "error": "Twilio Account SID, Auth Token, and From number are required",
                "provider": "TWILIO",
                "to_phone": f"+{to_phone}",
                "configured": False,
            }
        try:
            url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    url,
                    data={"To": f"+{to_phone}", "From": from_number, "Body": body},
                    auth=(account_sid, auth_token),
                )
                data = {}
                try:
                    data = resp.json()
                except Exception:
                    data = {"raw": resp.text}
                ok = resp.status_code in (200, 201) and bool(data.get("sid"))
                return {
                    "success": ok,
                    "status": "SENT" if ok else "FAILED",
                    "provider": "TWILIO",
                    "provider_message_id": data.get("sid"),
                    "to_phone": f"+{to_phone}",
                    "http_status": resp.status_code,
                    "error": None if ok else (data.get("message") or resp.text or "Twilio send failed"),
                    "raw": data,
                }
        except Exception as exc:
            logger.exception("[SMS] Twilio error")
            return {
                "success": False,
                "status": "FAILED",
                "provider": "TWILIO",
                "error": str(exc),
                "to_phone": f"+{to_phone}",
            }


sms_service = SmsService()
