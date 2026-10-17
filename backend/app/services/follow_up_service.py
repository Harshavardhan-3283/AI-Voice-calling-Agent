"""Post-call follow-up automation: rules, idempotency, WhatsApp/SMS, Firebase."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.firebase import get_firestore_client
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
        self._sync_settings_firebase(row, secrets_present=False)
        return row

    def serialize_settings(self, row: FollowUpSettings) -> Dict[str, Any]:
        secrets = row.secrets or {}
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
                "configured": bool(row.whatsapp_configured),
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
        row.whatsapp_configured = bool(
            row.whatsapp_phone_number_id and secrets.get("whatsapp_access_token")
        ) or whatsapp_service.is_configured()
        if (row.sms_provider or "").upper() == "TWILIO":
            row.sms_configured = bool(secrets.get("twilio_account_sid") and secrets.get("twilio_auth_token"))
        else:
            row.sms_configured = bool(secrets.get("sms_auth_key"))

        row.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
        self._sync_settings_firebase(row, secrets_present=bool(secrets))
        return row

    def _sync_settings_firebase(self, row: FollowUpSettings, secrets_present: bool) -> None:
        try:
            fs = get_firestore_client()
            if not fs:
                return
            public = self.serialize_settings(row)
            # Never write secrets to Firestore client-readable docs
            public.pop("whatsapp", None)
            public["whatsapp_configured"] = bool(row.whatsapp_configured)
            public["sms_configured"] = bool(row.sms_configured)
            public["secrets_present"] = secrets_present
            fs.collection("follow_up_settings").document(row.organization_id).set(
                {**public, "updated_at": datetime.now(timezone.utc).isoformat()},
                merge=True,
            )
        except Exception as exc:
            logger.warning("[FollowUp] Firestore settings sync: %s", exc)

    def _sync_message_firebase(self, msg: FollowUpMessage) -> None:
        try:
            fs = get_firestore_client()
            if not fs:
                return
            fs.collection("follow_up_messages").document(msg.id).set(
                {
                    "id": msg.id,
                    "organization_id": msg.organization_id,
                    "call_session_id": msg.call_session_id,
                    "lead_id": msg.lead_id,
                    "idempotency_key": msg.idempotency_key,
                    "channel": msg.channel,
                    "content_type": msg.content_type,
                    "rule_type": msg.rule_type,
                    "to_phone": msg.to_phone,
                    "body_preview": (msg.body_preview or "")[:500],
                    "status": msg.status,
                    "provider": msg.provider,
                    "provider_message_id": msg.provider_message_id,
                    "error_detail": msg.error_detail,
                    "attempt_count": msg.attempt_count,
                    "created_at": msg.created_at.isoformat() if msg.created_at else None,
                    "sent_at": msg.sent_at.isoformat() if msg.sent_at else None,
                    "delivered_at": msg.delivered_at.isoformat() if msg.delivered_at else None,
                },
                merge=True,
            )
            if msg.call_session_id:
                fs.collection("call_sessions").document(msg.call_session_id).collection(
                    "follow_ups"
                ).document(msg.id).set(
                    {"message_id": msg.id, "channel": msg.channel, "status": msg.status},
                    merge=True,
                )
        except Exception as exc:
            logger.warning("[FollowUp] Firestore message sync: %s", exc)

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
            "APPOINTMENT_BOOKED": "appointment_text",
            "SITE_VISIT": "site_visit_text",
            "TEST": "interested_text",
        }.get(rule_type, "interested_text")
        tpl = templates.get(key) or DEFAULT_TEMPLATES.get(key, "")
        brochure = settings.brochure_pdf_url or ""
        website = settings.website_url or ""
        maps = settings.maps_url or ""
        if settings.site_visit_address and rule_type == "SITE_VISIT" and not maps:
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
        send_pdf = rule_type in ("INTERESTED", "TEST") and bool(brochure)
        return body, "TEXT", send_pdf

    def _wa_template_name(self, settings: FollowUpSettings, rule_type: str) -> Optional[str]:
        templates = settings.templates or {}
        key = {
            "INTERESTED": "wa_template_interested",
            "APPOINTMENT_BOOKED": "wa_template_appointment",
            "SITE_VISIT": "wa_template_site_visit",
            "TEST": "wa_template_interested",
        }.get(rule_type)
        name = templates.get(key) if key else None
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
        result: Dict[str, Any] = {"success": False, "status": "FAILED", "error": "Unknown channel"}

        try:
            if channel == "WHATSAPP":
                token = secrets.get("whatsapp_access_token")
                pnid = settings.whatsapp_phone_number_id
                tpl = self._wa_template_name(settings, rule_type)
                result = await whatsapp_service.send_post_call_whatsapp(
                    to_phone=to_phone,
                    customer_name=name,
                    organization_name=org.name,
                    requirement=requirement,
                    appointment_time=appointment_time,
                    brochure_url=settings.brochure_pdf_url or "",
                    location_url=settings.maps_url or "",
                    website_url=settings.website_url or "",
                    custom_body=body,
                    phone_number_id=pnid,
                    access_token=token,
                    send_pdf=send_pdf and not tpl,
                    template_name=tpl,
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
        self._sync_message_firebase(msg)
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

            results = []
            for channel in self._channels_for(settings):
                # Skip channel if not configured
                if channel == "WHATSAPP" and not (
                    settings.whatsapp_configured or whatsapp_service.is_configured()
                ):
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
        self._sync_message_firebase(msg)
        return msg


follow_up_service = FollowUpService()
