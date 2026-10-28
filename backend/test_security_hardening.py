"""Security hardening (voice platform items C2/C3): tenant scoping, admin-only system routes,
signed webhooks, authenticated live-call WebSocket, no default secrets. No live calls or messages."""
import hashlib
import hmac
import json
import os

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import is_leaked_default, production_problems, settings
from app.core.database import Base, SessionLocal, engine
from app.core.schema_migrate import ensure_all_schema
from app.main import app
from app.models.models import AdminUser, Lead, User
from app.services.admin_bootstrap import ensure_admin_passwords
from app.services.auth_service import create_access_token, create_admin_access_token, hash_password
from app.services.seed_data import ensure_test_organization, seed_database

Base.metadata.create_all(bind=engine)
ensure_all_schema()
seed_database()
ensure_admin_passwords()
ensure_test_organization("org_test_hard_a", "Hardening Tenant A", "hard-tenant-a")
ensure_test_organization("org_test_hard_b", "Hardening Tenant B", "hard-tenant-b")

client = TestClient(app)


def _client_token(org_id: str) -> str:
    db = SessionLocal()
    try:
        uid = f"usr_hard_{org_id}"
        user = db.query(User).filter(User.id == uid).first()
        if not user:
            user = User(
                id=uid,
                organization_id=org_id,
                name="Hardening Test",
                email=f"{uid}@example.test",
                role="ADMIN",
                password_hash=hash_password("unused-" + uid),
                must_change_password=False,
            )
            db.add(user)
            db.commit()
        return create_access_token(
            user_id=uid,
            email=user.email,
            organization_id=org_id,
            role="ADMIN",
            must_change_password=False,
        )
    finally:
        db.close()


def _admin_token() -> str:
    db = SessionLocal()
    try:
        admin = db.query(AdminUser).first()
        assert admin is not None, "bootstrap admin must exist (ADMIN_BOOTSTRAP_PASSWORD set by conftest)"
        return create_admin_access_token(admin_id=admin.id, email=admin.email, role=admin.role)
    finally:
        db.close()


def _lead(org_id: str) -> str:
    db = SessionLocal()
    try:
        lead = Lead(organization_id=org_id, name="Timeline Lead", phone="+919000000001", source="Test")
        db.add(lead)
        db.commit()
        return lead.id
    finally:
        db.close()


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# --- C2: tenant scoping and authentication -------------------------------------------------


def test_lead_timeline_requires_login_and_own_tenant():
    lead_b = _lead("org_test_hard_b")
    assert client.get(f"/api/v1/leads/{lead_b}/timeline").status_code == 401
    r = client.get(f"/api/v1/leads/{lead_b}/timeline", headers=_auth(_client_token("org_test_hard_a")))
    assert r.status_code == 404, r.text  # other tenant's lead is invisible
    r = client.get(f"/api/v1/leads/{lead_b}/timeline", headers=_auth(_client_token("org_test_hard_b")))
    assert r.status_code == 200, r.text


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/v1/firebase/status"),
        ("post", "/api/v1/firebase/test-connection"),
        ("post", "/api/v1/firebase/sync"),
        ("get", "/api/v1/integrations/status"),
        ("post", "/api/v1/webhooks/telephony/inbound-simulate"),
    ],
)
def test_system_routes_are_platform_admin_only(method, path):
    kwargs = {"json": {}} if method == "post" else {}
    assert getattr(client, method)(path, **kwargs).status_code == 401
    r = getattr(client, method)(path, headers=_auth(_client_token("org_test_hard_a")), **kwargs)
    assert r.status_code in (401, 403), r.text


def test_admin_can_read_firebase_status():
    r = client.get("/api/v1/firebase/status", headers=_auth(_admin_token()))
    assert r.status_code == 200, r.text


def test_live_calls_websocket_requires_token():
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/ws/live-calls") as ws:
            ws.receive_json()
    assert exc.value.code == 1008
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/live-calls?token=not-a-jwt") as ws:
            ws.receive_json()
    token = _client_token("org_test_hard_a")
    with client.websocket_connect(f"/ws/live-calls?token={token}") as ws:
        assert ws.receive_json()["type"] == "INITIAL_STATE"


def test_ai_webhook_requires_signature_when_secret_is_set(monkeypatch):
    monkeypatch.setattr(settings, "TELEPHONY_WEBHOOK_SECRET", "hook-test-secret")
    body = json.dumps({"event": "SPEECH_RECOGNITION_TURN", "text": "x"}).encode()
    assert client.post("/api/v1/webhooks/ai", content=body).status_code == 401
    bad = client.post("/api/v1/webhooks/ai", content=body, headers={"X-Telephony-Signature": "00"})
    assert bad.status_code == 401
    sig = hmac.new(b"hook-test-secret", body, hashlib.sha256).hexdigest()
    ok = client.post("/api/v1/webhooks/ai", content=body, headers={"X-Telephony-Signature": sig})
    assert ok.status_code == 200, ok.text


def test_unsigned_webhooks_rejected_in_production(monkeypatch):
    monkeypatch.setattr(settings, "TELEPHONY_WEBHOOK_SECRET", "")
    monkeypatch.setattr(settings, "APP_ENV", "production")
    assert client.post("/api/v1/webhooks/ai", json={"event": "x"}).status_code == 503
    assert client.post("/api/v1/webhooks/telephony", json={"To": "+918000000000"}).status_code == 503


# --- C3: no default secrets ----------------------------------------------------------------


def test_production_refuses_missing_or_weak_secrets():
    problems = production_problems(settings, env={})
    assert any(p.startswith("SECRET_KEY") for p in problems)
    assert any(p.startswith("TELEPHONY_WEBHOOK_SECRET") for p in problems)
    strong = {"SECRET_KEY": "s" * 40, "TELEPHONY_WEBHOOK_SECRET": "w" * 32, "ADMIN_BOOTSTRAP_PASSWORD": "short"}
    problems = production_problems(settings, env=strong)
    assert not any(p.startswith("SECRET_KEY") for p in problems)
    assert any(p.startswith("ADMIN_BOOTSTRAP_PASSWORD") for p in problems)


def test_no_hardcoded_secret_default_in_settings():
    # The process key comes from the environment (conftest) or is random; never a former default.
    assert not is_leaked_default(settings.SECRET_KEY)
    assert len(settings.SECRET_KEY) >= 32


def test_admin_bootstrap_without_password_changes_nothing(monkeypatch):
    db = SessionLocal()
    try:
        admin = db.query(AdminUser).first()
        before = admin.password_hash if admin else None
    finally:
        db.close()
    monkeypatch.setenv("ADMIN_BOOTSTRAP_PASSWORD", "")
    monkeypatch.setenv("ADMIN_BOOTSTRAP_EMAIL", "")
    ensure_admin_passwords()
    db = SessionLocal()
    try:
        row = db.query(AdminUser).first()
        if before is not None:
            assert row is not None and row.password_hash == before
    finally:
        db.close()
    assert os.environ.get("ADMIN_BOOTSTRAP_PASSWORD") == ""
