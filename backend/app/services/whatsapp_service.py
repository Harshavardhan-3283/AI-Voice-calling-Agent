"""WhatsApp Business Cloud API helper for post-call follow-ups."""
from __future__ import annotations

import hmac
import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger(__name__)


class WhatsAppWebhookConfigurationError(RuntimeError):
    """Raised when webhook verification is requested without a configured token."""

GRAPH_VERSION = os.getenv("WHATSAPP_GRAPH_VERSION", "v25.0")


def normalize_wa_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 10:
        digits = f"91{digits}"
    return digits


class WhatsAppService:
    def __init__(self) -> None:
        self.meta_phone_number_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
        self.meta_access_token = os.getenv("WHATSAPP_ACCESS_TOKEN", "")
        self.meta_business_account_id = os.getenv("WHATSAPP_BUSINESS_ACCOUNT_ID", "")
        self.app_secret = os.getenv("WHATSAPP_APP_SECRET", "")
        self.webhook_verify_token = (os.getenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN") or "").strip()
        self.template_brochure = os.getenv("WHATSAPP_TEMPLATE_BROCHURE", "")
        self.template_location = os.getenv("WHATSAPP_TEMPLATE_LOCATION", "")
        self.template_site_visit = os.getenv("WHATSAPP_TEMPLATE_SITE_VISIT", "")
        self.template_language = os.getenv("WHATSAPP_TEMPLATE_LANGUAGE", "en")

    def verify_webhook_challenge(self, mode: str, provided_token: str) -> bool:
        """Validate Meta's webhook subscription challenge without accepting an implicit default."""
        configured_token = (self.webhook_verify_token or "").strip()
        if not configured_token:
            logger.error("WhatsApp webhook verification unavailable: WHATSAPP_WEBHOOK_VERIFY_TOKEN is not configured")
            raise WhatsAppWebhookConfigurationError("WhatsApp webhook verification is not configured.")
        if mode != "subscribe" or not provided_token:
            return False
        return hmac.compare_digest(provided_token.encode("utf-8"), configured_token.encode("utf-8"))

    def is_configured(
        self,
        phone_number_id: Optional[str] = None,
        access_token: Optional[str] = None,
    ) -> bool:
        pnid = phone_number_id or self.meta_phone_number_id or os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
        token = access_token or self.meta_access_token or os.getenv("WHATSAPP_ACCESS_TOKEN", "")
        return bool(pnid and token)

    def generate_whatsapp_message(
        self,
        customer_name: str,
        organization_name: str = "Agent",
        requirement: str = "Consultation",
        appointment_time: Optional[str] = None,
        agent_name: str = "AI Specialist",
        brochure_url: str = "",
        location_url: str = "",
        website_url: str = "",
        custom_body: Optional[str] = None,
    ) -> Dict[str, Any]:
        apt_str = appointment_time or ""
        if custom_body:
            body = (
                custom_body.replace("{{name}}", customer_name)
                .replace("{{org}}", organization_name)
                .replace("{{requirement}}", requirement or "")
                .replace("{{appointment}}", apt_str)
                .replace("{{brochure}}", brochure_url or "")
                .replace("{{maps}}", location_url or "")
                .replace("{{website}}", website_url or "")
            )
            return {
                "telugu_message": body,
                "english_message": body,
                "brochure_url": brochure_url,
                "location_url": location_url,
                "website_url": website_url,
                "appointment_time": apt_str,
            }

        lines = [
            f"Dear {customer_name},",
            "",
            f"Thank you for speaking with {organization_name}.",
        ]
        if requirement:
            lines.append(f"Regarding: {requirement}")
        if apt_str:
            lines.append(f"Confirmed: {apt_str}")
        if website_url:
            lines.append(f"Website: {website_url}")
        if brochure_url:
            lines.append(f"Brochure: {brochure_url}")
        if location_url:
            lines.append(f"Location: {location_url}")
        lines.extend(["", f"Assisted by {agent_name}.", "Thank you!"])
        english_text = "\n".join(lines)
        return {
            "telugu_message": english_text,
            "english_message": english_text,
            "brochure_url": brochure_url,
            "location_url": location_url,
            "website_url": website_url,
            "appointment_time": apt_str,
        }

    async def _post_message(
        self,
        *,
        phone_number_id: str,
        access_token: str,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        url = f"https://graph.facebook.com/{GRAPH_VERSION}/{phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            data: Dict[str, Any] = {}
            try:
                data = resp.json()
            except Exception:
                data = {"raw": resp.text}
            wa_id = None
            messages = data.get("messages") or []
            if messages and isinstance(messages, list):
                wa_id = messages[0].get("id")
            ok = resp.status_code in (200, 201) and bool(wa_id)
            error = None
            if not ok:
                err = data.get("error") or {}
                error = err.get("message") or data.get("raw") or resp.text or f"HTTP {resp.status_code}"
            return {
                "success": ok,
                "status": "SENT" if ok else "FAILED",
                "provider_message_id": wa_id,
                "http_status": resp.status_code,
                "error": error,
                "raw": data,
            }

    async def send_text(
        self,
        *,
        to_phone: str,
        body: str,
        phone_number_id: Optional[str] = None,
        access_token: Optional[str] = None,
        preview_url: bool = True,
    ) -> Dict[str, Any]:
        pnid = phone_number_id or self.meta_phone_number_id
        token = access_token or self.meta_access_token
        clean = normalize_wa_phone(to_phone)
        if not clean:
            return {"success": False, "status": "FAILED", "error": "Invalid phone number"}
        if not self.is_configured(pnid, token):
            return {
                "success": False,
                "status": "FAILED",
                "error": "WhatsApp Cloud API not configured (phone_number_id / access_token)",
                "configured": False,
                "to_phone": f"+{clean}",
            }
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": clean,
            "type": "text",
            "text": {"preview_url": preview_url, "body": body},
        }
        result = await self._post_message(phone_number_id=pnid, access_token=token, payload=payload)
        result["to_phone"] = f"+{clean}"
        result["channel"] = "WHATSAPP"
        result["sent_at"] = datetime.now(timezone.utc).isoformat()
        return result

    async def send_document(
        self,
        *,
        to_phone: str,
        document_url: str,
        filename: str = "brochure.pdf",
        caption: Optional[str] = None,
        phone_number_id: Optional[str] = None,
        access_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        pnid = phone_number_id or self.meta_phone_number_id
        token = access_token or self.meta_access_token
        clean = normalize_wa_phone(to_phone)
        if not clean:
            return {"success": False, "status": "FAILED", "error": "Invalid phone number"}
        if not document_url:
            return {"success": False, "status": "FAILED", "error": "Missing document URL"}
        if not self.is_configured(pnid, token):
            return {
                "success": False,
                "status": "FAILED",
                "error": "WhatsApp Cloud API not configured",
                "configured": False,
                "to_phone": f"+{clean}",
            }
        doc: Dict[str, Any] = {"link": document_url, "filename": filename}
        if caption:
            doc["caption"] = caption
        payload = {
            "messaging_product": "whatsapp",
            "to": clean,
            "type": "document",
            "document": doc,
        }
        result = await self._post_message(phone_number_id=pnid, access_token=token, payload=payload)
        result["to_phone"] = f"+{clean}"
        result["channel"] = "WHATSAPP"
        result["content_type"] = "DOCUMENT"
        return result

    async def send_template(
        self,
        *,
        to_phone: str,
        template_name: str,
        language_code: str = "en",
        components: Optional[List[Dict[str, Any]]] = None,
        phone_number_id: Optional[str] = None,
        access_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        pnid = phone_number_id or self.meta_phone_number_id
        token = access_token or self.meta_access_token
        clean = normalize_wa_phone(to_phone)
        if not clean:
            return {"success": False, "status": "FAILED", "error": "Invalid phone number"}
        if not template_name:
            return {"success": False, "status": "FAILED", "error": "Missing template name"}
        if not self.is_configured(pnid, token):
            return {
                "success": False,
                "status": "FAILED",
                "error": "WhatsApp Cloud API not configured",
                "configured": False,
                "to_phone": f"+{clean}",
            }
        tpl: Dict[str, Any] = {
            "name": template_name,
            "language": {"code": language_code},
        }
        if components:
            tpl["components"] = components
        payload = {
            "messaging_product": "whatsapp",
            "to": clean,
            "type": "template",
            "template": tpl,
        }
        result = await self._post_message(phone_number_id=pnid, access_token=token, payload=payload)
        result["to_phone"] = f"+{clean}"
        result["channel"] = "WHATSAPP"
        result["content_type"] = "TEMPLATE"
        return result

    async def send_post_call_whatsapp(
        self,
        to_phone: str,
        customer_name: str,
        organization_name: str = "Agent",
        requirement: str = "Consultation",
        appointment_time: Optional[str] = None,
        brochure_url: str = "",
        location_url: str = "",
        website_url: str = "",
        custom_body: Optional[str] = None,
        phone_number_id: Optional[str] = None,
        access_token: Optional[str] = None,
        send_pdf: bool = False,
        template_name: Optional[str] = None,
        template_language: str = "en",
        link_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Preferred path for follow-ups: template when provided (outside 24h window),
        else session text + optional PDF document.
        Does NOT claim DELIVERED unless Meta confirms — returns SENT/FAILED only.
        """
        msg_data = self.generate_whatsapp_message(
            customer_name=customer_name,
            organization_name=organization_name,
            requirement=requirement,
            appointment_time=appointment_time,
            brochure_url=brochure_url or "",
            location_url=location_url or "",
            website_url=website_url or "",
            custom_body=custom_body,
        )

        if template_name:
            chosen_link = (link_url or brochure_url or location_url or website_url or "").strip()
            params = [
                {"type": "text", "text": customer_name},
                {"type": "text", "text": organization_name},
            ]
            if chosen_link:
                params.append({"type": "text", "text": chosen_link})
            components = [
                {
                    "type": "body",
                    "parameters": params,
                }
            ]
            result = await self.send_template(
                to_phone=to_phone,
                template_name=template_name,
                language_code=template_language,
                components=components,
                phone_number_id=phone_number_id,
                access_token=access_token,
            )
        else:
            result = await self.send_text(
                to_phone=to_phone,
                body=msg_data["english_message"],
                phone_number_id=phone_number_id,
                access_token=access_token,
            )

        doc_result = None
        if send_pdf and brochure_url and result.get("success"):
            doc_result = await self.send_document(
                to_phone=to_phone,
                document_url=brochure_url,
                filename="brochure.pdf",
                caption=f"{organization_name} brochure",
                phone_number_id=phone_number_id,
                access_token=access_token,
            )

        result["message_preview"] = msg_data["english_message"]
        result["brochure_sent"] = brochure_url
        result["appointment_confirmed"] = appointment_time
        result["document_result"] = doc_result
        result["message_id"] = result.get("provider_message_id") or f"wa_local_{int(time.time())}"
        return result


whatsapp_service = WhatsAppService()
