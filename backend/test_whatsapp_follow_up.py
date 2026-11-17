"""Post-call WhatsApp follow-ups for real voice-platform calls (no network: WhatsApp is faked)."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import uuid

import pytest
from fastapi.testclient import TestClient

from app.api.v1.calls import _sync_voice_snapshot
from app.core.database import Base, SessionLocal, engine
from app.core.schema_migrate import ensure_all_schema
from app.main import app
from app.models.models import Application, CallSession, FollowUpMessage, FollowUpSettings, Lead, Organization
from app.services import follow_up_service as follow_up
from app.services.whatsapp_service import whatsapp_service

Base.metadata.create_all(bind=engine)
ensure_all_schema()


@pytest.fixture(autouse=True)
def platform_env(monkeypatch):
    """Set platform-wide WhatsApp env credentials and templates."""
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "PLATFORM_NUMBER_ID")
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "platform-token")
    monkeypatch.setenv("WHATSAPP_TEMPLATE_BROCHURE", "brochure_tpl")
    monkeypatch.setenv("WHATSAPP_TEMPLATE_LOCATION", "location_tpl")
    monkeypatch.setenv("WHATSAPP_TEMPLATE_SITE_VISIT", "site_visit_tpl")
    monkeypatch.setenv("WHATSAPP_TEMPLATE_LANGUAGE", "en")
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "test-secret")
    monkeypatch.setattr(whatsapp_service, "meta_phone_number_id", "PLATFORM_NUMBER_ID")
    monkeypatch.setattr(whatsapp_service, "meta_access_token", "platform-token")
    monkeypatch.setattr(whatsapp_service, "app_secret", "test-secret")


@pytest.fixture
def sent(monkeypatch):
    """Capture WhatsApp sends from the platform number."""
    calls: list[dict] = []

    async def fake_send(**kwargs):
        calls.append(kwargs)
        return {"success": True, "status": "SENT", "provider_message_id": f"wamid.{len(calls)}"}

    monkeypatch.setattr(whatsapp_service, "send_post_call_whatsapp", fake_send)
    return calls


@pytest.fixture
def scheduled(monkeypatch):
    """Run scheduled follow-ups explicitly instead of on a background thread."""
    ids: list[str] = []
    monkeypatch.setattr(follow_up, "schedule_voice_call_follow_up", lambda call_id: ids.append(call_id))
    return ids


def _setup(
    *,
    brochure_url: str = "https://example.com/brochure.pdf",
    maps_url: str = "https://maps.example/vennela",
    site_visit_address: str = "Plot 42, Jubilee Hills",
    whatsapp_in_plan: bool = True,
) -> str:
    """One client org with a lead, a website/manual form and a voice call. Returns the call id."""
    run = uuid.uuid4().hex[:8]
    org_id = f"org_wa_{run}"
    db = SessionLocal()
    try:
        db.add(Organization(
            id=org_id, name="Vennela Heights", slug=f"vennela-{run}",
            platform_permissions={"whatsapp_integration": whatsapp_in_plan},
        ))
        db.add(FollowUpSettings(
            organization_id=org_id, enabled=True, preferred_channel="WHATSAPP",
            brochure_pdf_url=brochure_url or None,
            website_url="https://vennela.example" if brochure_url else None,
            maps_url=maps_url or None,
            site_visit_address=site_visit_address or None,
            whatsapp_configured=True,
            whatsapp_phone_number_id=None,
            secrets={},
        ))
        lead = Lead(
            id=f"lead_{run}", organization_id=org_id, name="Ravi", phone=f"+9198{int(run, 16) % 10**8:08d}",
            requirement="3BHK", custom_fields={"messaging_consent": True},
        )
        db.add(lead)
        call = CallSession(
            id=f"call_{run}", organization_id=org_id, lead_id=lead.id, call_code=f"MAN-{run}",
            direction="OUTBOUND", call_source="INSTANT_MANUAL", voice_call_id=f"voice-{run}",
            form_submission_id=f"app_{run}", status="COMPLETED", outcome="COMPLETED",
        )
        db.add(call)
        db.flush()
        db.add(Application(
            id=f"app_{run}", organization_id=org_id, customer_name="Ravi", phone=lead.phone,
            form_name="Manual Lead Entry", platform_source="Manual Dialer",
            form_data={"target_goal": "Book Site Visit"}, call_session_id=call.id,
        ))
        db.commit()
        return call.id
    finally:
        db.close()


def _finish(call_id: str, detail: dict) -> None:
    """The voice platform's final call detail reaches the CRM (poller or call drawer)."""
    db = SessionLocal()
    try:
        call = db.query(CallSession).filter(CallSession.id == call_id).first()
        _sync_voice_snapshot(db, call, {"status": "completed", "final": True, "outcome": "conversation_complete", **detail})
    finally:
        db.close()


def _messages(call_id: str) -> list[FollowUpMessage]:
    db = SessionLocal()
    try:
        return db.query(FollowUpMessage).filter(FollowUpMessage.call_session_id == call_id).all()
    finally:
        db.close()


def test_brochure_requested_sends_brochure_template_with_client_link_and_builder_name(sent, scheduled):
    call_id = _setup()
    _finish(call_id, {"whatsapp_requests": ["brochure"]})

    assert scheduled == [call_id]
    asyncio.run(follow_up.run_voice_call_follow_up(call_id))

    assert len(sent) == 1
    assert sent[0]["template_name"] == "brochure_tpl"
    assert sent[0]["customer_name"] == "Ravi"
    assert sent[0]["organization_name"] == "Vennela Heights"
    assert sent[0]["link_url"] == "https://example.com/brochure.pdf"
    assert sent[0]["phone_number_id"] is None
    assert sent[0]["access_token"] is None
    assert [m.status for m in _messages(call_id)] == ["SENT"]


def test_details_requested_sends_brochure_details_template(sent, scheduled):
    call_id = _setup()
    _finish(call_id, {"whatsapp_requests": ["details"]})

    assert scheduled == [call_id]
    asyncio.run(follow_up.run_voice_call_follow_up(call_id))

    assert len(sent) == 1
    assert sent[0]["template_name"] == "brochure_tpl"
    assert sent[0]["customer_name"] == "Ravi"
    assert sent[0]["organization_name"] == "Vennela Heights"
    assert sent[0]["link_url"] == "https://example.com/brochure.pdf"
    assert [m.status for m in _messages(call_id)] == ["SENT"]


def test_location_requested_sends_location_template(sent, scheduled):
    call_id = _setup()
    _finish(call_id, {"whatsapp_requests": ["location"]})

    asyncio.run(follow_up.run_voice_call_follow_up(call_id))

    assert len(sent) == 1
    assert sent[0]["template_name"] == "location_tpl"
    assert sent[0]["customer_name"] == "Ravi"
    assert sent[0]["organization_name"] == "Vennela Heights"
    assert sent[0]["link_url"] == "https://maps.example/vennela"
    assert [m.status for m in _messages(call_id)] == ["SENT"]


def test_site_visit_booked_sends_location_template(sent, scheduled):
    call_id = _setup()
    _finish(call_id, {"booking": {"datetime": "2026-11-02T16:00:00+05:30", "title": "Site visit"}})

    asyncio.run(follow_up.run_voice_call_follow_up(call_id))

    assert len(sent) == 1
    assert sent[0]["template_name"] in ("site_visit_tpl", "location_tpl")
    assert sent[0]["link_url"] == "https://maps.example/vennela"
    assert sent[0]["appointment_time"] == "2026-11-02T16:00:00+05:30"
    assert [m.status for m in _messages(call_id)] == ["SENT"]


def test_nothing_requested_sends_nothing(sent, scheduled):
    call_id = _setup()
    _finish(call_id, {"lead": {"score": "HOT"}})  # HOT lead without explicit request or booking -> nothing
    asyncio.run(follow_up.run_voice_call_follow_up(call_id))
    assert sent == [] and _messages(call_id) == []

    call_id2 = _setup()
    _finish(call_id2, {"lead": {"score": "COLD"}})
    asyncio.run(follow_up.run_voice_call_follow_up(call_id2))
    assert sent == [] and _messages(call_id2) == []


def test_dnc_requested_sends_nothing(sent, scheduled):
    call_id = _setup()
    _finish(call_id, {"whatsapp_requests": ["brochure"], "dnc_requested": True})
    asyncio.run(follow_up.run_voice_call_follow_up(call_id))
    assert sent == [] and _messages(call_id) == []


def test_client_without_plan_sends_nothing(sent, scheduled):
    call_id = _setup(whatsapp_in_plan=False)
    _finish(call_id, {"whatsapp_requests": ["brochure"]})
    result = asyncio.run(follow_up.run_voice_call_follow_up(call_id))
    assert result["reason"] == "WhatsApp not in plan" or result["results"][0]["reason"] == "WhatsApp not in plan"
    assert sent == [] and _messages(call_id) == []


def test_sending_twice_for_same_call_produces_one_message(sent, scheduled):
    call_id = _setup()
    _finish(call_id, {"whatsapp_requests": ["brochure"]})

    asyncio.run(follow_up.run_voice_call_follow_up(call_id))
    assert len(sent) == 1
    assert len(_messages(call_id)) == 1

    # Second sync should be idempotent and skip sending
    _finish(call_id, {"whatsapp_requests": ["brochure"]})
    asyncio.run(follow_up.run_voice_call_follow_up(call_id))
    assert len(sent) == 1
    assert len(_messages(call_id)) == 1


def test_missing_client_link_skips_item_and_logs(sent, scheduled):
    call_id = _setup(brochure_url="")
    _finish(call_id, {"whatsapp_requests": ["brochure"]})

    result = asyncio.run(follow_up.run_voice_call_follow_up(call_id))
    assert result["results"][0]["skipped"] is True
    assert "no brochure" in result["results"][0]["reason"].lower()
    assert sent == [] and _messages(call_id) == []


def test_unfinished_and_failed_calls_schedule_nothing(scheduled):
    call_id = _setup()
    db = SessionLocal()
    try:
        call = db.query(CallSession).filter(CallSession.id == call_id).first()
        _sync_voice_snapshot(db, call, {"status": "in-progress"})
        _sync_voice_snapshot(db, call, {"status": "no-answer", "final": True})
    finally:
        db.close()
    assert scheduled == []


def test_webhook_signature_verification(monkeypatch):
    client = TestClient(app)
    body = b'{"entry":[{"changes":[{"value":{"statuses":[{"id":"wamid.123","status":"delivered"}]}}]}]}'
    secret = "test-secret"
    monkeypatch.setenv("WHATSAPP_APP_SECRET", secret)

    # 1. Valid signature -> 200
    valid_sig = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    res = client.post(
        "/api/v1/follow-up/webhooks/whatsapp",
        content=body,
        headers={"X-Hub-Signature-256": valid_sig, "Content-Type": "application/json"},
    )
    assert res.status_code == 200
    assert res.json() == {"success": True}

    # 2. Invalid signature -> 403
    res_bad = client.post(
        "/api/v1/follow-up/webhooks/whatsapp",
        content=body,
        headers={"X-Hub-Signature-256": "sha256=bad_sig_12345", "Content-Type": "application/json"},
    )
    assert res_bad.status_code == 403

    # 3. Missing signature -> 403
    res_missing = client.post(
        "/api/v1/follow-up/webhooks/whatsapp",
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert res_missing.status_code == 403

    # 4. In production with secret unset -> 403
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    from app.services.whatsapp_service import whatsapp_service
    monkeypatch.setattr(whatsapp_service, "app_secret", "")
    from app.core.config import settings as app_settings
    monkeypatch.setattr(app_settings, "APP_ENV", "production")
    monkeypatch.setattr(app_settings, "WHATSAPP_APP_SECRET", "")

    res_prod_no_secret = client.post(
        "/api/v1/follow-up/webhooks/whatsapp",
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert res_prod_no_secret.status_code == 403
