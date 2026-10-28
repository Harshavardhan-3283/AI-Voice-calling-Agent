"""Feature-flagged CRM -> voice-platform /service integration tests (no network)."""
from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.core.schema_migrate import ensure_all_schema
from app.main import app
from app.models.models import Organization, User
from app.services.auth_service import create_access_token, hash_password
from app.services import voice_service_client as voice

Base.metadata.create_all(bind=engine)
ensure_all_schema()
ORG = "org_test_voice_service"
client = TestClient(app)


def _token() -> str:
    db = SessionLocal()
    try:
        if not db.query(Organization).filter(Organization.id == ORG).first():
            db.add(Organization(id=ORG, name="Voice Service Homes", slug="voice-service-homes"))
        user = db.query(User).filter(User.id == "usr_test_voice_service").first()
        if not user:
            db.add(User(
                id="usr_test_voice_service", organization_id=ORG, name="Voice User",
                email="voice-service@example.test", role="ADMIN",
                password_hash=hash_password("unused"), must_change_password=False,
            ))
        db.commit()
        return create_access_token(
            user_id="usr_test_voice_service", email="voice-service@example.test",
            organization_id=ORG, role="ADMIN", must_change_password=False,
        )
    finally:
        db.close()


@pytest.fixture(autouse=True)
def _voice_enabled(monkeypatch):
    monkeypatch.setattr(settings, "VOICE_PLATFORM_ENABLED", True)
    monkeypatch.setattr(settings, "VOICE_API_URL", "http://voice.test")
    monkeypatch.setattr(settings, "VOICE_SERVICE_KEY", "test-only-key")
    monkeypatch.setattr(settings, "VOICE_ORG_ID", ORG)


def _request(payload: dict) -> Any:
    return client.post("/api/v1/leads/instant-call", headers={"Authorization": f"Bearer {_token()}"}, json=payload)


def test_service_instant_call_creates_one_crm_row_and_passes_consent(monkeypatch):
    received: list[dict] = []

    async def fake_create(payload: dict) -> voice.VoiceServiceResult:
        received.append(payload)
        return voice.VoiceServiceResult(True, 202, {"voice_call_id": "voice-abc", "status": "queued"})

    monkeypatch.setattr(voice, "create_instant_call", fake_create)
    response = _request({
        "name": "రవి కుమార్", "phone": "98765 43210", "event_id": "voice-service-success-1",
        "consent_given": True, "consent_text": "Confirmed in CRM", "consent_captured_by": "usr_test_voice_service",
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["voice_call_id"] == "voice-abc"
    assert received[0]["phone"] == "+919876543210"
    assert received[0]["consent"]["given"] is True
    assert received[0]["crm_call_id"] == body["call_id"]


def test_service_instant_call_requires_consent_and_valid_indian_mobile():
    no_consent = _request({"name": "Ravi", "phone": "9876543210"})
    assert no_consent.status_code == 422
    assert "consent" in no_consent.json()["detail"].lower()
    invalid = _request({"name": "Ravi", "phone": "5876543210", "consent_given": True})
    assert invalid.status_code == 422
    assert "valid Indian" in invalid.json()["detail"]


def test_final_voice_detail_is_snapshotted_and_recording_range_is_proxied(monkeypatch):
    async def fake_create(payload: dict) -> voice.VoiceServiceResult:
        return voice.VoiceServiceResult(True, 202, {"voice_call_id": "voice-final", "status": "queued"})

    monkeypatch.setattr(voice, "create_instant_call", fake_create)
    created = _request({"name": "Ravi", "phone": "9876543210", "event_id": "voice-service-final-1", "consent_given": True}).json()
    payload = {
        "status": "completed", "final": True, "outcome": "INTERESTED", "duration_seconds": 12,
        "summary": "సైట్ విజిట్ గురించి మాట్లాడారు", "lead_score": "High",
        "transcript": {"turns": [
            {"seq": 1, "speaker": "agent", "text": "నమస్తే", "started_ms": 0, "ended_ms": 1000},
            {"seq": 2, "speaker": "customer", "text": "చెప్పండి", "started_ms": 1200, "ended_ms": 1800},
        ]},
    }
    seen_orgs = []

    def fake_get_call(_id, org_id=None):
        seen_orgs.append(org_id)
        return voice.VoiceServiceResult(True, 200, payload)

    monkeypatch.setattr(voice, "get_call", fake_get_call)
    detail = client.get(f"/api/v1/calls/{created['call_id']}", headers={"Authorization": f"Bearer {_token()}"})
    assert detail.status_code == 200, detail.text
    assert [m["text"] for m in detail.json()["messages"]] == ["నమస్తే", "చెప్పండి"]
    # The platform only shows a call to its own organization, so the call's org must be sent.
    assert seen_orgs == [ORG]
    monkeypatch.setattr(voice, "get_call", lambda _id, org_id=None: pytest.fail("final call should read CRM snapshot"))
    assert client.get(f"/api/v1/calls/{created['call_id']}", headers={"Authorization": f"Bearer {_token()}"}).status_code == 200

    monkeypatch.setattr(
        voice, "get_recording",
        lambda _id, range_header, org_id=None: (
            (voice.VoiceServiceResult(True, 206, {}), b"bc", {"content-range": "bytes 1-2/3", "content-type": "audio/wav"})
            if org_id == ORG
            else pytest.fail(f"recording requested for org {org_id!r}, expected {ORG!r}")
        ),
    )
    recording = client.get(
        f"/api/v1/calls/{created['call_id']}/recording", headers={"Authorization": f"Bearer {_token()}", "Range": "bytes=1-2"}
    )
    assert recording.status_code == 206 and recording.content == b"bc"
    assert recording.headers["content-range"] == "bytes 1-2/3"
