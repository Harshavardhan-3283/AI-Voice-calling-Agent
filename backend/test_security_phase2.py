"""Phase 2 security control verification tests (H-01, M-01, M-02, M-04)."""
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.models import CallRecording, CallSession, Lead, Organization
from app.services.recording_tokens import create_recording_token
from app.main import app


client = TestClient(app)


def test_h01_security_headers_and_embed_exception():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
    assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    csp = res.headers.get("content-security-policy") or ""
    assert "frame-ancestors 'none'" in csp

    embed = client.get("/embed/lead-form.js")
    assert embed.status_code == 200
    assert embed.headers.get("x-frame-options") != "DENY"
    embed_csp = embed.headers.get("content-security-policy") or ""
    assert "frame-ancestors *" in embed_csp


def test_m01_public_leads_cors_omits_allow_credentials():
    preflight = client.options(
        "/api/v1/public/leads",
        headers={"Origin": "https://client-website.example"},
    )
    assert preflight.status_code == 204
    assert preflight.headers.get("access-control-allow-origin") == "https://client-website.example"
    assert "access-control-allow-credentials" not in preflight.headers


def test_m02_storage_blocks_unallowlisted_external_redirect_and_allows_trusted_host(monkeypatch):
    import time

    monkeypatch.setattr(settings, "RECORDING_ALLOWED_HOSTS", "cdn.trusted-recordings.example")
    monkeypatch.setattr(settings, "APP_ENV", "production")

    db = SessionLocal()
    try:
        org = Organization(id="org_m02_test", name="M02 Org", slug="org-m02-test")
        lead = Lead(id="lead_m02_test", organization_id=org.id, name="Test", phone="+919848011122")
        call = CallSession(
            id="call_m02_test",
            call_code="CALL-M02",
            organization_id=org.id,
            lead_id=lead.id,
        )
        evil_rec = CallRecording(
            id="rec_m02_evil",
            call_session_id=call.id,
            storage_key="https://evil.example.com/payload.wav",
            format="wav",
        )
        good_rec = CallRecording(
            id="rec_m02_good",
            call_session_id=call.id,
            storage_key="https://cdn.trusted-recordings.example/audio/clip.wav",
            format="wav",
        )
        for existing_model, pk in ((CallRecording, "rec_m02_evil"), (CallRecording, "rec_m02_good"), (CallSession, "call_m02_test"), (Lead, "lead_m02_test"), (Organization, "org_m02_test")):
            row = db.query(existing_model).filter(existing_model.id == pk).first()
            if row:
                db.delete(row)
        db.commit()
        db.add_all([org, lead, call, evil_rec, good_rec])
        db.commit()

        exp = int(time.time()) + 300
        evil_token = create_recording_token("rec_m02_evil", exp)
        evil_res = client.get(f"/api/v1/storage/recordings/rec_m02_evil/stream?token={evil_token}")
        assert evil_res.status_code == 404

        good_token = create_recording_token("rec_m02_good", exp)
        good_res = client.get(
            f"/api/v1/storage/recordings/rec_m02_good/stream?token={good_token}",
            follow_redirects=False,
        )
        assert good_res.status_code == 307
        assert good_res.headers.get("location") == "https://cdn.trusted-recordings.example/audio/clip.wav"
    finally:
        for existing_model, pk in ((CallRecording, "rec_m02_evil"), (CallRecording, "rec_m02_good"), (CallSession, "call_m02_test"), (Lead, "lead_m02_test"), (Organization, "org_m02_test")):
            row = db.query(existing_model).filter(existing_model.id == pk).first()
            if row:
                db.delete(row)
        db.commit()
        db.close()


def test_m04_oversized_json_payload_returns_413(monkeypatch):
    monkeypatch.setattr(settings, "MAX_REQUEST_BODY_BYTES", 65536)
    huge_payload = '{"junk":"' + ("a" * 80000) + '"}'
    res = client.post(
        "/api/v1/auth/login",
        content=huge_payload,
        headers={"Content-Type": "application/json"},
    )
    assert res.status_code == 413
