"""Post-call WhatsApp follow-ups for real voice-platform calls (no network: WhatsApp is faked)."""
from __future__ import annotations

import asyncio
import uuid

import pytest

from app.api.v1.calls import _sync_voice_snapshot
from app.core.database import Base, SessionLocal, engine
from app.core.schema_migrate import ensure_all_schema
from app.models.models import Application, CallSession, FollowUpMessage, FollowUpSettings, Lead, Organization
from app.services import follow_up_service as follow_up
from app.services.whatsapp_service import whatsapp_service

Base.metadata.create_all(bind=engine)
ensure_all_schema()


@pytest.fixture
def sent(monkeypatch):
    """Capture WhatsApp sends; the platform's own env credentials must never be used."""
    calls: list[dict] = []

    async def fake_send(**kwargs):
        calls.append(kwargs)
        return {"success": True, "status": "SENT", "provider_message_id": f"wamid.{len(calls)}"}

    monkeypatch.setattr(whatsapp_service, "send_post_call_whatsapp", fake_send)
    monkeypatch.setattr(whatsapp_service, "meta_phone_number_id", "PLATFORM_NUMBER_ID")
    monkeypatch.setattr(whatsapp_service, "meta_access_token", "platform-token")
    return calls


@pytest.fixture
def scheduled(monkeypatch):
    """Run scheduled follow-ups explicitly instead of on a background thread."""
    ids: list[str] = []
    monkeypatch.setattr(follow_up, "schedule_voice_call_follow_up", lambda call_id: ids.append(call_id))
    return ids


def _setup(*, own_number: bool = True, whatsapp_in_plan: bool = True) -> str:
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
            whatsapp_phone_number_id="CLIENT_NUMBER_ID" if own_number else None,
            secrets={"whatsapp_access_token": "client-token"} if own_number else {},
            whatsapp_configured=own_number,
            templates={
                "wa_template_interested": "brochure_v1",
                "wa_template_appointment": "appointment_v1",
                "wa_template_site_visit": "site_visit_v1",
                "wa_template_language": "te",
            },
            maps_url="https://maps.example/vennela",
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


def test_site_visit_booked_on_a_real_call_sends_the_clients_template_once(sent, scheduled):
    call_id = _setup()
    _finish(call_id, {"booking": {"datetime": "2026-11-02T16:00:00+05:30", "title": "Site visit"}, "lead": {"score": "HOT"}})

    assert scheduled == [call_id]
    asyncio.run(follow_up.run_voice_call_follow_up(call_id))

    assert len(sent) == 1
    assert sent[0]["template_name"] == "site_visit_v1"
    assert sent[0]["template_language"] == "te"
    assert sent[0]["phone_number_id"] == "CLIENT_NUMBER_ID" and sent[0]["access_token"] == "client-token"
    assert sent[0]["appointment_time"] == "2026-11-02T16:00:00+05:30"
    assert [m.status for m in _messages(call_id)] == ["SENT"]

    # A second final sync (e.g. opening the call later) never sends again.
    _finish(call_id, {"booking": {"datetime": "2026-11-02T16:00:00+05:30"}})
    asyncio.run(follow_up.run_voice_call_follow_up(call_id))
    assert len(sent) == 1


def test_interested_lead_gets_the_brochure_template(sent, scheduled):
    call_id = _setup()
    _finish(call_id, {"lead": {"score": "WARM"}})
    asyncio.run(follow_up.run_voice_call_follow_up(call_id))
    assert [s["template_name"] for s in sent] == ["brochure_v1"]


@pytest.mark.parametrize(
    "detail",
    [
        {"lead": {"score": "COLD"}},  # no booking or interest
        {"booking": {"datetime": "2026-11-02T16:00:00+05:30"}, "dnc_requested": True},  # asked not to be contacted
    ],
)
def test_no_follow_up_without_interest_or_after_a_dnc_request(sent, scheduled, detail):
    call_id = _setup()
    _finish(call_id, detail)
    asyncio.run(follow_up.run_voice_call_follow_up(call_id))
    assert sent == [] and _messages(call_id) == []


def test_never_sends_from_the_platform_number_or_outside_the_plan(sent, scheduled):
    without_number = _setup(own_number=False)
    _finish(without_number, {"lead": {"score": "HOT"}})
    result = asyncio.run(follow_up.run_voice_call_follow_up(without_number))
    assert result["results"][0]["reason"] == "WhatsApp not configured"

    not_in_plan = _setup(whatsapp_in_plan=False)
    _finish(not_in_plan, {"lead": {"score": "HOT"}})
    result = asyncio.run(follow_up.run_voice_call_follow_up(not_in_plan))
    assert result["results"][0]["reason"] == "WhatsApp not in plan"

    assert sent == []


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
