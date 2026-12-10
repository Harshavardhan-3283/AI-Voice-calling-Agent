"""Post-call follow-up automation: rules, idempotency, WhatsApp/SMS."""
from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.models.models import FollowUpMessage, FollowUpSettings, Lead, Organization
from app.services.sms_service import normalize_e164, sms_service
from app.services.whatsapp_service import whatsapp_service

logger = logging.getLogger(__name__)

DEFAULT_TEMPLATES = {
    "interested_text": (
        "Hi {{name}}, thanks for speaking with {{org}} about {{requirement}}.\n"
        "Website: {{website}}\nBrochure: {{brochure}}"
    ),
    "appointment_text": (
        "Hi {{name}}, your appointment with {{org}} is confirmed for {{appointment}}.\n"
        "Location: {{maps}}\nWebsite: {{website}}"
    ),
    "site_visit_text": (
        "Hi {{name}}, looking forward to your site visit with {{org}}.\n"
        "Address / map: {{maps}}\nWebsite: {{website}}"
    ),
}


def _mask_secret(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    text = str(value)
    if len(text) <= 8:
        return "••••••••"
    return f"{'•' * 12}{text[-4:]}"


def lead_has_messaging_consent(lead: Optional[Lead], *, require_explicit: bool = False) -> bool:
    """
    When require_explicit=True (client Follow-up setting), missing consent = deny.
    Never assume new leads have opted in.
    """
    if not lead:
        return False if require_explicit else True
    fields = lead.custom_fields or {}
    if "messaging_consent" in fields:
        return bool(fields.get("messaging_consent"))
    if "whatsapp_opt_in" in fields:
        return bool(fields.get("whatsapp_opt_in"))
    if "sms_opt_in" in fields:
        return bool(fields.get("sms_opt_in"))
    if "opt_out" in fields and fields.get("opt_out"):
        return False
    return False if require_explicit else True


def resolve_rule_type(outcome: Optional[str], target_goal: Optional[str] = None) -> Optional[str]:
    oc = (outcome or "").upper()
    goal = (target_goal or "").lower()
    if "APPOINTMENT" in oc or "BOOKED" in oc:
        if any(k in goal for k in ("site", "visit", "tour")):
            return "SITE_VISIT"
        return "APPOINTMENT_BOOKED"
    if "INTERESTED" in oc or "QUALIFIED" in oc or "CALLBACK" in oc:
        return "INTERESTED"
    if any(k in goal for k in ("site", "visit")) and "APPOINTMENT" in oc:
        return "SITE_VISIT"
    return None


class FollowUpService:
    def get_or_create_settings(self, db: Session, organization_id: str) -> FollowUpSettings:
        row = (
            db.query(FollowUpSettings)
            .filter(FollowUpSettings.organization_id == organization_id)
            .first()
        )
        if row:
            return row
        org = db.query(Organization).filter(Organization.id == organization_id).first()
        row = FollowUpSettings(
            id=f"fus_{organization_id}",
            organization_id=organization_id,
            enabled=False,
            preferred_channel="WHATSAPP",
            website_url=(org.website_url if org else None),
            maps_url=None,
            site_visit_address=org.address if org else None,
            templates=dict(DEFAULT_TEMPLATES),
            secrets={},
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return row

    @staticmethod
    def _resolve_wa_credentials(settings: Optional[FollowUpSettings] = None) -> Tuple[Optional[str], Optional[str]]:
        """Prefer per-client Meta credentials when provided; otherwise fall back to platform .env."""
        pnid = (getattr(settings, "whatsapp_phone_number_id", None) or "").strip() or None
        secrets = (getattr(settings, "secrets", None) or {}) if settings else {}
        token = str(secrets.get("whatsapp_access_token") or "").strip() or None
        return pnid, token

    def serialize_settings(self, row: FollowUpSettings) -> Dict[str, Any]:
        secrets = row.secrets or {}
        wa_pnid, wa_token = self._resolve_wa_credentials(row)
        return {
            "id": row.id,
            "organization_id": row.organization_id,
            "enabled": bool(row.enabled),
            "preferred_channel": row.preferred_channel or "WHATSAPP",
            "brochure_pdf_url": row.brochure_pdf_url,
            "website_url": row.website_url,
            "maps_url": row.maps_url,
            "site_visit_address": row.site_visit_address,
            "rule_interested_send_brochure": bool(row.rule_interested_send_brochure),
            "rule_appointment_send_confirmation": bool(row.rule_appointment_send_confirmation),
            "rule_site_visit_send_location": bool(row.rule_site_visit_send_location),
            "require_messaging_consent": bool(row.require_messaging_consent),
            "templates": row.templates or dict(DEFAULT_TEMPLATES),
            "whatsapp": {
                "phone_number_id": row.whatsapp_phone_number_id,
                "business_account_id": row.whatsapp_business_account_id,
                "configured": bool(whatsapp_service.is_configured(wa_pnid, wa_token)),
                "access_token_masked": _mask_secret(secrets.get("whatsapp_access_token")),
                "has_access_token": bool(secrets.get("whatsapp_access_token")),
            },
            "sms": {
                "provider": row.sms_provider or "MSG91",
                "sender_id": row.sms_sender_id,
                "configured": bool(row.sms_configured),
                "auth_key_masked": _mask_secret(secrets.get("sms_auth_key") or secrets.get("twilio_auth_token")),
                "has_credentials": bool(
                    secrets.get("sms_auth_key")
                    or (secrets.get("twilio_account_sid") and secrets.get("twilio_auth_token"))
                ),
            },
            "test_phone": row.test_phone,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }

    def update_settings(self, db: Session, organization_id: str, payload: Dict[str, Any]) -> FollowUpSettings:
        row = self.get_or_create_settings(db, organization_id)
        secrets = dict(row.secrets or {})

        simple_fields = [
            "enabled",
            "preferred_channel",
            "brochure_pdf_url",
            "website_url",
            "maps_url",
            "site_visit_address",
            "rule_interested_send_brochure",
            "rule_appointment_send_confirmation",
            "rule_site_visit_send_location",
            "require_messaging_consent",
            "whatsapp_phone_number_id",
            "whatsapp_business_account_id",
            "sms_provider",
            "sms_sender_id",
            "test_phone",
        ]
        for key in simple_fields:
            if key in payload and payload[key] is not None:
                setattr(row, key, payload[key])

        if "templates" in payload and isinstance(payload["templates"], dict):
            merged = dict(row.templates or DEFAULT_TEMPLATES)
            merged.update({k: v for k, v in payload["templates"].items() if v is not None})
            row.templates = merged

        # Secrets — only update when non-empty non-masked value provided
        secret_map = {
            "whatsapp_access_token": "whatsapp_access_token",
            "sms_auth_key": "sms_auth_key",
            "twilio_account_sid": "twilio_account_sid",
            "twilio_auth_token": "twilio_auth_token",
            "msg91_dlt_template_id": "msg91_dlt_template_id",
        }
        incoming_secrets = payload.get("secrets") or {}
        for src, dest in secret_map.items():
            val = incoming_secrets.get(src) if isinstance(incoming_secrets, dict) else payload.get(src)
            if val is None:
                continue
            text = str(val).strip()
            if not text or text.startswith("•"):
                continue
            secrets[dest] = text

        row.secrets = secrets
        wa_pnid, wa_token = self._resolve_wa_credentials(row)
        row.whatsapp_configured = bool(whatsapp_service.is_configured(wa_pnid, wa_token))
        if (row.sms_provider or "").upper() == "TWILIO":
            row.sms_configured = bool(secrets.get("twilio_account_sid") and secrets.get("twilio_auth_token"))
        else:
            row.sms_configured = bool(secrets.get("sms_auth_key"))

        row.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
        return row

    @classmethod
    def _client_whatsapp_ready(cls, settings: Optional[FollowUpSettings] = None) -> bool:
        """WhatsApp readiness checks per-client Meta credentials first, then platform .env."""
        wa_pnid, wa_token = cls._resolve_wa_credentials(settings)
        return bool(whatsapp_service.is_configured(wa_pnid, wa_token))

    def _channels_for(self, settings: FollowUpSettings) -> List[str]:
        pref = (settings.preferred_channel or "WHATSAPP").upper()
        if pref == "BOTH":
            return ["WHATSAPP", "SMS"]
        if pref == "SMS":
            return ["SMS"]
        return ["WHATSAPP"]

    def _rule_enabled(self, settings: FollowUpSettings, rule_type: str) -> bool:
        if rule_type == "INTERESTED":
            return bool(settings.rule_interested_send_brochure)
        if rule_type == "APPOINTMENT_BOOKED":
            return bool(settings.rule_appointment_send_confirmation)
        if rule_type == "SITE_VISIT":
            return bool(settings.rule_site_visit_send_location)
        if rule_type in ("TEST", "MANUAL"):
            return True
        return False

    def _build_body(
        self,
        settings: FollowUpSettings,
        rule_type: str,
        *,
        name: str,
        org_name: str,
        requirement: str,
        appointment_time: Optional[str],
    ) -> Tuple[str, str, bool]:
        """Returns body, content_type hint, send_pdf flag."""
        templates = settings.templates or DEFAULT_TEMPLATES
        key = {
            "INTERESTED": "interested_text",
            "BROCHURE": "interested_text",
            "APPOINTMENT_BOOKED": "appointment_text",
            "SITE_VISIT": "site_visit_text",
            "LOCATION": "site_visit_text",
            "TEST": "interested_text",
        }.get(rule_type, "interested_text")
        # Settings UI saves the editable template as message_text (and mirrors to interested_text).
        tpl = (
            (templates.get("message_text") if key == "interested_text" else None)
            or templates.get(key)
            or DEFAULT_TEMPLATES.get(key, "")
        )
        brochure = settings.brochure_pdf_url or ""
        website = settings.website_url or ""
        maps = settings.maps_url or ""
        if settings.site_visit_address and rule_type in ("SITE_VISIT", "LOCATION") and not maps:
            maps = f"https://maps.google.com/?q={settings.site_visit_address.replace(' ', '+')}"
        body = (
            tpl.replace("{{name}}", name)
            .replace("{{org}}", org_name)
            .replace("{{requirement}}", requirement or "")
            .replace("{{appointment}}", appointment_time or "")
            .replace("{{brochure}}", brochure)
            .replace("{{maps}}", maps)
            .replace("{{website}}", website)
        )
        send_pdf = rule_type in ("INTERESTED", "BROCHURE", "TEST") and bool(brochure)
        return body, "TEXT", send_pdf

    def _wa_template_name(self, rule_type: str, settings: Optional[FollowUpSettings] = None) -> Optional[str]:
        rule_u = (rule_type or "").upper()
        name: Optional[str] = None
        if rule_u in ("BROCHURE", "INTERESTED"):
            name = os.getenv("WHATSAPP_TEMPLATE_BROCHURE")
        elif rule_u == "LOCATION":
            name = os.getenv("WHATSAPP_TEMPLATE_LOCATION")
        elif rule_u in ("SITE_VISIT", "APPOINTMENT_BOOKED"):
            name = os.getenv("WHATSAPP_TEMPLATE_SITE_VISIT") or os.getenv("WHATSAPP_TEMPLATE_LOCATION")
        elif rule_u in ("TEST", "MANUAL"):
            name = (
                os.getenv("WHATSAPP_TEMPLATE_BROCHURE")
                or os.getenv("WHATSAPP_TEMPLATE_LOCATION")
                or os.getenv("WHATSAPP_TEMPLATE_SITE_VISIT")
            )

        if not name and settings and settings.templates:
            key = {
                "INTERESTED": "wa_template_interested",
                "BROCHURE": "wa_template_interested",
                "APPOINTMENT_BOOKED": "wa_template_appointment",
                "SITE_VISIT": "wa_template_site_visit",
                "LOCATION": "wa_template_site_visit",
                "TEST": "wa_template_interested",
                "MANUAL": "wa_template_interested",
            }.get(rule_u)
            name = settings.templates.get(key) if key else None

        return str(name).strip() if name else None

    async def _send_channel(
        self,
        db: Session,
        *,
        settings: FollowUpSettings,
        org: Organization,
        channel: str,
        rule_type: str,
        to_phone: str,
        name: str,
        requirement: str,
        appointment_time: Optional[str],
        call_session_id: Optional[str],
        lead_id: Optional[str],
        idempotency_key: str,
    ) -> FollowUpMessage:
        existing = (
            db.query(FollowUpMessage)
            .filter(FollowUpMessage.idempotency_key == idempotency_key)
            .first()
        )
        if existing:
            logger.info("[FollowUp] Idempotent skip %s", idempotency_key)
            return existing

        body, content_type, send_pdf = self._build_body(
            settings,
            rule_type,
            name=name,
            org_name=org.name,
            requirement=requirement,
            appointment_time=appointment_time,
        )
        msg = FollowUpMessage(
            id=f"fum_{uuid.uuid4().hex[:16]}",
            organization_id=settings.organization_id,
            call_session_id=call_session_id,
            lead_id=lead_id,
            idempotency_key=idempotency_key,
            channel=channel,
            content_type=content_type,
            rule_type=rule_type,
            to_phone=f"+{normalize_e164(to_phone)}" if normalize_e164(to_phone) else to_phone,
            body_preview=body[:800],
            payload={
                "brochure_pdf_url": settings.brochure_pdf_url,
                "website_url": settings.website_url,
                "maps_url": settings.maps_url,
                "appointment_time": appointment_time,
            },
            status="QUEUED",
            attempt_count=1,
            created_at=datetime.now(timezone.utc),
        )
        db.add(msg)
        db.commit()

        secrets = settings.secrets or {}
        wa_pnid, wa_token = self._resolve_wa_credentials(settings)
        result: Dict[str, Any] = {"success": False, "status": "FAILED", "error": "Unknown channel"}

        try:
            if channel == "WHATSAPP" and not whatsapp_service.is_configured(wa_pnid, wa_token):
                result = {
                    "success": False,
                    "status": "FAILED",
                    "error": "WhatsApp Cloud API not configured (set Phone Number ID & Access Token in Settings or .env).",
                }
            elif channel == "WHATSAPP":
                tpl = self._wa_template_name(rule_type, settings)
                lang = os.getenv("WHATSAPP_TEMPLATE_LANGUAGE") or str((settings.templates or {}).get("wa_template_language") or "en")

                rule_u = (rule_type or "").upper()
                link_url = ""
                if rule_u in ("BROCHURE", "INTERESTED"):
                    link_url = settings.brochure_pdf_url or settings.website_url or ""
                elif rule_u in ("LOCATION", "SITE_VISIT", "APPOINTMENT_BOOKED"):
                    link_url = settings.maps_url or (
                        f"https://maps.google.com/?q={settings.site_visit_address.replace(' ', '+')}"
                        if settings.site_visit_address else ""
                    ) or settings.site_visit_address or ""
                elif rule_u in ("TEST", "MANUAL"):
                    link_url = settings.brochure_pdf_url or settings.maps_url or settings.website_url or ""

                result = await whatsapp_service.send_post_call_whatsapp(
                    to_phone=to_phone,
                    customer_name=name,
                    organization_name=org.name,
                    requirement=requirement,
                    appointment_time=appointment_time,
                    brochure_url=settings.brochure_pdf_url or "",
                    location_url=settings.maps_url or "",
                    website_url=settings.website_url or "",
                    link_url=link_url,
                    custom_body=body,
                    phone_number_id=wa_pnid,
                    access_token=wa_token,
                    send_pdf=send_pdf and not tpl,
                    template_name=tpl,
                    template_language=lang,
                )
                msg.provider = "WHATSAPP_CLOUD"
                if result.get("document_result") and result["document_result"].get("success"):
                    msg.content_type = "DOCUMENT"
            else:
                # SMS — text with links only (no PDF)
                sms_body = body
                # Ensure brochure is a link not attachment
                result = await sms_service.send_sms(
                    to_phone=to_phone,
                    body=sms_body,
                    provider=settings.sms_provider or "MSG91",
                    sender_id=settings.sms_sender_id,
                    auth_key=secrets.get("sms_auth_key"),
                    auth_token=secrets.get("twilio_auth_token"),
                    account_sid=secrets.get("twilio_account_sid"),
                    dlt_template_id=secrets.get("msg91_dlt_template_id"),
                )
                msg.provider = result.get("provider") or settings.sms_provider
                msg.content_type = "LINKS"
        except Exception as exc:
            logger.exception("[FollowUp] Send error")
            result = {"success": False, "status": "FAILED", "error": str(exc)}

        now = datetime.now(timezone.utc)
        if result.get("success"):
            # Only SENT — delivery updates arrive via webhook
            msg.status = "SENT"
            msg.sent_at = now
            msg.provider_message_id = result.get("provider_message_id") or result.get("message_id")
            msg.error_detail = None
        else:
            msg.status = "FAILED"
            msg.error_detail = str(result.get("error") or "Send failed")[:1000]

        msg.updated_at = now
        msg.payload = {**(msg.payload or {}), "provider_response": {
            k: result.get(k) for k in ("success", "status", "error", "http_status", "configured")
        }}
        db.commit()
        db.refresh(msg)
        return msg

    async def process_call_completion(
        self,
        db: Session,
        *,
        organization_id: str,
        call_session_id: str,
        lead_id: Optional[str],
        outcome: Optional[str],
        to_phone: str,
        customer_name: str,
        requirement: Optional[str] = None,
        appointment_time: Optional[str] = None,
        target_goal: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Safe post-call hook: never raises to caller. Idempotent per call+rule+channel.
        """
        try:
            settings = self.get_or_create_settings(db, organization_id)
            if not settings.enabled:
                return {"skipped": True, "reason": "Follow-up disabled for this client"}

            rule = resolve_rule_type(outcome, target_goal)
            if not rule:
                return {"skipped": True, "reason": f"Outcome {outcome} not eligible for follow-up"}

            if not self._rule_enabled(settings, rule):
                return {"skipped": True, "reason": f"Rule {rule} disabled"}

            lead = db.query(Lead).filter(Lead.id == lead_id).first() if lead_id else None
            if settings.require_messaging_consent and not lead_has_messaging_consent(
                lead, require_explicit=True
            ):
                return {"skipped": True, "reason": "Lead messaging consent missing"}

            if not to_phone or not normalize_e164(to_phone):
                return {"skipped": True, "reason": "Invalid phone number"}

            org = db.query(Organization).filter(Organization.id == organization_id).first()
            if not org:
                return {"skipped": True, "reason": "Organization not found"}

            from app.services.platform_permissions import whatsapp_enabled

            results = []
            for channel in self._channels_for(settings):
                # Skip channel if not configured
                if channel == "WHATSAPP" and not whatsapp_enabled(org):
                    results.append({"channel": channel, "skipped": True, "reason": "WhatsApp not in plan"})
                    continue
                if channel == "WHATSAPP" and not self._client_whatsapp_ready(settings):
                    results.append({"channel": channel, "skipped": True, "reason": "WhatsApp not configured"})
                    continue
                if channel == "SMS" and not settings.sms_configured:
                    # Allow env-level SMS credentials
                    from app.core.config import settings as app_settings
                    if not (
                        getattr(app_settings, "MSG91_AUTH_KEY", None)
                        or getattr(app_settings, "TWILIO_AUTH_TOKEN", None)
                        or __import__("os").getenv("MSG91_AUTH_KEY")
                        or __import__("os").getenv("TWILIO_AUTH_TOKEN")
                    ):
                        results.append({"channel": channel, "skipped": True, "reason": "SMS not configured"})
                        continue

                idem = f"{organization_id}:{call_session_id}:{rule}:{channel}"
                msg = await self._send_channel(
                    db,
                    settings=settings,
                    org=org,
                    channel=channel,
                    rule_type=rule,
                    to_phone=to_phone,
                    name=customer_name,
                    requirement=requirement or "",
                    appointment_time=appointment_time,
                    call_session_id=call_session_id,
                    lead_id=lead_id,
                    idempotency_key=idem,
                )
                results.append(
                    {
                        "channel": channel,
                        "message_id": msg.id,
                        "status": msg.status,
                        "provider_message_id": msg.provider_message_id,
                        "error": msg.error_detail,
                        "idempotent": msg.attempt_count == 1 and msg.status != "QUEUED",
                    }
                )

            return {"skipped": False, "rule_type": rule, "results": results}
        except Exception as exc:
            logger.exception("[FollowUp] process_call_completion failed (non-fatal)")
            return {"skipped": True, "reason": f"internal_error: {exc}"}

    async def send_test_message(
        self,
        db: Session,
        *,
        organization_id: str,
        channel: str = "WHATSAPP",
        to_phone: Optional[str] = None,
        include_pdf: bool = True,
    ) -> Dict[str, Any]:
        settings = self.get_or_create_settings(db, organization_id)
        org = db.query(Organization).filter(Organization.id == organization_id).first()
        if not org:
            return {"success": False, "error": "Organization not found"}
        phone = to_phone or settings.test_phone
        if not phone:
            return {"success": False, "error": "Provide a test phone number"}

        channel = channel.upper()
        if channel not in ("WHATSAPP", "SMS", "BOTH"):
            return {"success": False, "error": "channel must be WHATSAPP, SMS, or BOTH"}

        from app.services.platform_permissions import whatsapp_enabled
        if channel in ("WHATSAPP", "BOTH") and not whatsapp_enabled(org):
            return {"success": False, "error": "WhatsApp is not included in your organization's plan."}

        channels = ["WHATSAPP", "SMS"] if channel == "BOTH" else [channel]
        out = []
        for ch in channels:
            idem = f"{organization_id}:TEST:{ch}:{normalize_e164(phone)}:{uuid.uuid4().hex[:8]}"
            # For WA tests, PDF is sent when brochure URL exists (include_pdf flag reserved for future)
            _ = include_pdf
            msg = await self._send_channel(
                db,
                settings=settings,
                org=org,
                channel=ch,
                rule_type="TEST",
                to_phone=phone,
                name=org.contact_name or "Test User",
                requirement="Follow-up test",
                appointment_time=None,
                call_session_id=None,
                lead_id=None,
                idempotency_key=idem,
            )
            out.append(
                {
                    "channel": ch,
                    "message_id": msg.id,
                    "status": msg.status,
                    "provider_message_id": msg.provider_message_id,
                    "error": msg.error_detail,
                    "preview": msg.body_preview,
                }
            )
        success = any(r["status"] == "SENT" for r in out)
        return {"success": success, "results": out}

    async def process_voice_call_completion(self, db: Session, call: Any, detail: Dict[str, Any]) -> Dict[str, Any]:
        """Post-call follow-up for a finished voice-platform call, from its final call detail.

        Sends the items requested during the call (brochure, location) or site visit location.
        """
        if str(detail.get("status") or "").lower() != "completed":
            return {"skipped": True, "reason": "Call not completed"}
        if detail.get("dnc_requested"):
            return {"skipped": True, "reason": "Caller asked not to be contacted"}

        booking = detail.get("booking") if isinstance(detail.get("booking"), dict) else None
        raw_requests = detail.get("whatsapp_requests") or []
        requested_items: List[str] = []
        for it in raw_requests:
            clean_it = str(it).lower().strip()
            if clean_it in ("details", "packages", "package_details", "enquiry", "inquiry"):
                clean_it = "brochure"
            elif clean_it in ("address", "directions", "map", "maps"):
                clean_it = "location"
            if clean_it and clean_it not in requested_items:
                requested_items.append(clean_it)

        outcome_u = str(detail.get("outcome") or call.outcome or "").upper()
        lead_meta = detail.get("lead") if isinstance(detail.get("lead"), dict) else {}
        try:
            score_num = float(lead_meta.get("score") or detail.get("call_score") or 0)
        except (TypeError, ValueError):
            score_num = 0.0
        has_booking = bool(booking) or "APPOINTMENT" in outcome_u or "BOOKED" in outcome_u

        settings = self.get_or_create_settings(db, call.organization_id)
        if not settings.enabled:
            return {"skipped": True, "reason": "Follow-up disabled for this client"}

        if has_booking and "location" not in requested_items and "appointment" not in requested_items:
            location_available = bool(
                (settings.maps_url or "").strip() or (settings.site_visit_address or "").strip()
            )
            if settings.rule_site_visit_send_location and location_available:
                requested_items.append("location")
            elif settings.rule_appointment_send_confirmation:
                requested_items.append("appointment")

        is_enquiry_or_interested = any(
            kw in outcome_u for kw in ("INTERESTED", "QUALIFIED", "CALLBACK", "HOT", "ENQUIRY", "INQUIRY")
        ) or score_num >= 6.0
        if settings.rule_interested_send_brochure and is_enquiry_or_interested and "brochure" not in requested_items:
            if (settings.brochure_pdf_url or settings.website_url or "").strip():
                requested_items.append("brochure")

        if not requested_items:
            return {"skipped": True, "reason": "No follow-up requested on the call"}

        lead = db.query(Lead).filter(Lead.id == call.lead_id).first() if call.lead_id else None
        if not lead:
            return {"skipped": True, "reason": "Call has no lead"}

        if not lead.phone or not normalize_e164(lead.phone):
            return {"skipped": True, "reason": "Invalid phone number"}

        org = db.query(Organization).filter(Organization.id == call.organization_id).first()
        if not org:
            return {"skipped": True, "reason": "Organization not found"}

        from app.services.platform_permissions import whatsapp_enabled
        if not whatsapp_enabled(org):
            return {
                "skipped": True,
                "reason": "WhatsApp not in plan",
                "results": [{"channel": "WHATSAPP", "skipped": True, "reason": "WhatsApp not in plan"}],
            }

        if not self._client_whatsapp_ready(settings):
            return {
                "skipped": True,
                "reason": "WhatsApp not configured",
                "results": [{"channel": "WHATSAPP", "skipped": True, "reason": "WhatsApp not configured"}],
            }

        lead_fields = lead.custom_fields if isinstance(lead.custom_fields, dict) else {}
        if lead_fields.get("opt_out") or lead_fields.get("messaging_consent") is False:
            return {"skipped": True, "reason": "Lead opted out of messaging"}
        explicit_call_wa_consent = bool(raw_requests) or (
            has_booking and str(getattr(call, "call_source", "") or "").upper() == "NUMBER_CALL"
        )
        if (
            settings.require_messaging_consent
            and not explicit_call_wa_consent
            and not lead_has_messaging_consent(lead, require_explicit=True)
        ):
            return {"skipped": True, "reason": "Lead messaging consent missing"}

        appointment_time = None
        if booking:
            appointment_time = str(booking.get("datetime") or booking.get("scheduled_at") or "") or None

        items_to_send: List[str] = []
        for it in requested_items:
            if it not in items_to_send:
                items_to_send.append(it)

        results: List[Dict[str, Any]] = []
        for item in items_to_send:
            if item in ("brochure", "details", "packages", "package_details"):
                brochure_link = (
                    settings.brochure_pdf_url
                    or settings.website_url
                    or (org.website_url if org else "")
                    or ""
                ).strip()
                if not brochure_link:
                    logger.info("[FollowUp] Skipping %s follow-up for org %s (call %s): no brochure or website link configured", item, call.organization_id, call.id)
                    results.append({"item": item, "skipped": True, "reason": "No brochure link configured"})
                    continue
                rule_type = "BROCHURE"
            elif item == "location":
                location_link = (
                    settings.maps_url
                    or (f"https://maps.google.com/?q={settings.site_visit_address.replace(' ', '+')}" if settings.site_visit_address else "")
                    or settings.site_visit_address
                    or ""
                ).strip()
                if not location_link:
                    logger.info("[FollowUp] Skipping location follow-up for org %s (call %s): no maps link or site visit address configured", call.organization_id, call.id)
                    results.append({"item": "location", "skipped": True, "reason": "No location link configured"})
                    continue
                rule_type = "LOCATION"
            elif item == "appointment":
                rule_type = "APPOINTMENT_BOOKED"
            else:
                continue

            idem = f"{call.organization_id}:{call.id}:{rule_type}:WHATSAPP"
            msg = await self._send_channel(
                db,
                settings=settings,
                org=org,
                channel="WHATSAPP",
                rule_type=rule_type,
                to_phone=lead.phone,
                name=lead.name,
                requirement=lead.requirement or "",
                appointment_time=appointment_time,
                call_session_id=call.id,
                lead_id=lead.id,
                idempotency_key=idem,
            )
            results.append(
                {
                    "item": item,
                    "channel": "WHATSAPP",
                    "message_id": msg.id,
                    "status": msg.status,
                    "provider_message_id": msg.provider_message_id,
                    "error": msg.error_detail,
                    "idempotent": msg.attempt_count == 1 and msg.status != "QUEUED",
                }
            )

        return {"skipped": False, "results": results}

    def list_messages(
        self,
        db: Session,
        organization_id: str,
        *,
        limit: int = 50,
        call_session_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        q = db.query(FollowUpMessage).filter(FollowUpMessage.organization_id == organization_id)
        if call_session_id:
            q = q.filter(FollowUpMessage.call_session_id == call_session_id)
        rows = q.order_by(FollowUpMessage.created_at.desc()).limit(limit).all()
        return [
            {
                "id": m.id,
                "call_session_id": m.call_session_id,
                "lead_id": m.lead_id,
                "channel": m.channel,
                "content_type": m.content_type,
                "rule_type": m.rule_type,
                "to_phone": m.to_phone,
                "body_preview": m.body_preview,
                "status": m.status,
                "provider": m.provider,
                "provider_message_id": m.provider_message_id,
                "error_detail": m.error_detail,
                "attempt_count": m.attempt_count,
                "created_at": m.created_at.isoformat() if m.created_at else None,
                "sent_at": m.sent_at.isoformat() if m.sent_at else None,
                "delivered_at": m.delivered_at.isoformat() if m.delivered_at else None,
            }
            for m in rows
        ]

    def update_delivery_status(
        self,
        db: Session,
        *,
        provider_message_id: str,
        status: str,
        error: Optional[str] = None,
    ) -> Optional[FollowUpMessage]:
        msg = (
            db.query(FollowUpMessage)
            .filter(FollowUpMessage.provider_message_id == provider_message_id)
            .first()
        )
        if not msg:
            return None
        status_u = status.upper()
        mapping = {
            "SENT": "SENT",
            "DELIVERED": "DELIVERED",
            "READ": "READ",
            "FAILED": "FAILED",
            "UNDELIVERED": "FAILED",
            "QUEUED": "QUEUED",
        }
        msg.status = mapping.get(status_u, status_u)
        if error:
            msg.error_detail = error[:1000]
        if msg.status == "DELIVERED":
            msg.delivered_at = datetime.now(timezone.utc)
        msg.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(msg)
        return msg


follow_up_service = FollowUpService()


async def run_voice_call_follow_up(call_id: str) -> Dict[str, Any]:
    """Send the follow-up for one finished voice call, in its own DB session."""
    from app.core.database import SessionLocal
    from app.models.models import CallSession

    db = SessionLocal()
    try:
        call = db.query(CallSession).filter(CallSession.id == call_id).first()
        if not call:
            return {"skipped": True, "reason": "Call not found"}
        if not call.voice_snapshot and call.voice_call_id:
            from app.services import voice_service_client as voice_service

            voice_res = voice_service.get_call(call.voice_call_id, org_id=call.organization_id)
            if voice_res.ok and isinstance(voice_res.data, dict):
                call.voice_snapshot = voice_res.data
                call.voice_snapshot_at = datetime.now(timezone.utc)
                db.commit()
        if not call.voice_snapshot:
            return {"skipped": True, "reason": "No final voice result"}
        return await follow_up_service.process_voice_call_completion(db, call, call.voice_snapshot)
    except Exception:
        # Never break call syncing because of a follow-up problem.
        logger.exception("[FollowUp] Voice follow-up failed for call %s", call_id)
        return {"skipped": True, "reason": "error"}
    finally:
        db.close()


def schedule_voice_call_follow_up(call_id: str) -> None:
    """Fire-and-forget from sync or async code: the send runs on its own thread and event loop."""
    import asyncio
    import threading

    threading.Thread(
        target=lambda: asyncio.run(run_voice_call_follow_up(call_id)),
        name=f"follow-up-{call_id}",
        daemon=True,
    ).start()
