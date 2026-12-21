"""Failing-first security tests for POST /api/v1/voice/events and POST /api/v1/applications/simulate."""

import hashlib
import hmac
import json
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.models.models import AdminUser, Organization, Project, User
from app.services.auth_service import create_access_token, create_admin_access_token


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    if previous is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous


def _seed_orgs_and_users(db):
    org_a = Organization(
        id="org_sim_a",
        name="Sim Alpha",
        slug="sim-alpha",
        api_key="key_sim_alpha_123",
        is_access_approved=True,
        platform_permissions={"features": {"website_integrations": True}},
    )
    org_b = Organization(
        id="org_sim_b",
        name="Sim Beta",
        slug="sim-beta",
        api_key="key_sim_beta_456",
        is_access_approved=True,
        platform_permissions={"features": {"website_integrations": True}},
    )
    db.add_all([org_a, org_b])

    proj_a = Project(id="proj_sim_a", organization_id="org_sim_a", name="Alpha Default", is_default=True)
    proj_b = Project(id="proj_sim_b", organization_id="org_sim_b", name="Beta Default", is_default=True)
    db.add_all([proj_a, proj_b])

    user_a_admin = User(
        id="usr_sim_a_admin",
        organization_id="org_sim_a",
        name="Alpha Admin",
        email="alpha-admin@example.com",
        role="ADMIN",
        status="ACTIVE",
        must_change_password=False,
    )
    user_a_operator = User(
        id="usr_sim_a_op",
        organization_id="org_sim_a",
        name="Alpha Operator",
        email="alpha-op@example.com",
        role="OPERATOR",
        status="ACTIVE",
        must_change_password=False,
    )
    # Deliberately make the first user in org_b an OPERATOR to verify platform admin JWT is not blocked
    user_b_operator = User(
        id="usr_sim_b_op",
        organization_id="org_sim_b",
        name="Beta Operator",
        email="beta-op@example.com",
        role="OPERATOR",
        status="ACTIVE",
        must_change_password=False,
    )
    sys_admin = AdminUser(
        id="sys_sim_admin",
        name="Platform Super Admin",
        email="platform-admin@example.com",
        role="SUPER_ADMIN",
        status="ACTIVE",
    )
    db.add_all([user_a_admin, user_a_operator, user_b_operator, sys_admin])
    db.commit()


def _signed_voice_headers(raw_body: bytes, secret: str, event_id: str = "evt_test_1") -> dict:
    ts = int(time.time())
    sig = hmac.new(secret.encode("utf-8"), f"{ts}.".encode("utf-8") + raw_body, hashlib.sha256).hexdigest()
    return {
        "X-Voice-Event-Id": event_id,
        "X-Voice-Timestamp": str(ts),
        "X-Voice-Signature": sig,
        "Content-Type": "application/json",
    }


def test_voice_events_rejects_fallback_secret_when_no_secret_set(client, db_session, monkeypatch):
    """Requests signed with the removed fallback secret must fail closed when no secret is set."""
    monkeypatch.delenv("VOICE_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("VOICE_SERVICE_KEY", raising=False)
    monkeypatch.setattr(settings, "VOICE_WEBHOOK_SECRET", "")
    monkeypatch.setattr(settings, "VOICE_SERVICE_KEY", "")

    raw_body = json.dumps({"type": "call.completed", "payload": {}}).encode("utf-8")
    headers = _signed_voice_headers(raw_body, "fallback-voice-webhook-secret", event_id="evt_fallback_1")

    res = client.post("/api/v1/voice/events", headers=headers, content=raw_body)
    assert res.status_code == 503


def test_voice_events_requires_configured_secret_and_rejects_fallback_even_when_configured(
    client, db_session, monkeypatch
):
    monkeypatch.delenv("VOICE_WEBHOOK_SECRET", raising=False)
    monkeypatch.setattr(settings, "VOICE_WEBHOOK_SECRET", "")
    monkeypatch.setattr(settings, "VOICE_SERVICE_KEY", "real-configured-secret")

    raw_body = json.dumps({"type": "call.completed", "payload": {}}).encode("utf-8")

    fallback_headers = _signed_voice_headers(raw_body, "fallback-voice-webhook-secret", event_id="evt_fallback_2")
    assert client.post("/api/v1/voice/events", headers=fallback_headers, content=raw_body).status_code == 403

    valid_headers = _signed_voice_headers(raw_body, "real-configured-secret", event_id="evt_real_1")
    ok_res = client.post("/api/v1/voice/events", headers=valid_headers, content=raw_body)
    assert ok_res.status_code == 200
    assert ok_res.json()["status"] == "processed"


def test_applications_simulate_requires_admin_jwt_and_org_access(client, db_session):
    """Unauthenticated requests, API-key-only requests, non-admins, and cross-org admins must fail."""
    _seed_orgs_and_users(db_session)

    # Unauthenticated with organization_id must return 401
    unauth = client.post("/api/v1/applications/simulate?organization_id=org_sim_a")
    assert unauth.status_code == 401

    # X-API-Key alone without admin JWT must return 401
    api_key_only = client.post(
        "/api/v1/applications/simulate?organization_id=org_sim_a",
        headers={"X-API-Key": "key_sim_alpha_123"},
    )
    assert api_key_only.status_code == 401

    # Non-admin client user (OPERATOR) must be forbidden (403)
    op_token = create_access_token(
        user_id="usr_sim_a_op",
        email="alpha-op@example.com",
        organization_id="org_sim_a",
        role="OPERATOR",
        must_change_password=False,
    )
    op_res = client.post(
        "/api/v1/applications/simulate?organization_id=org_sim_a",
        headers={"Authorization": f"Bearer {op_token}"},
    )
    assert op_res.status_code == 403

    # Cross-org client admin (Org A admin targeting Org B) must be forbidden (403)
    admin_a_token = create_access_token(
        user_id="usr_sim_a_admin",
        email="alpha-admin@example.com",
        organization_id="org_sim_a",
        role="ADMIN",
        must_change_password=False,
    )
    cross_res = client.post(
        "/api/v1/applications/simulate?organization_id=org_sim_b",
        headers={"Authorization": f"Bearer {admin_a_token}"},
    )
    assert cross_res.status_code == 403

    # Own-org client admin succeeds (200) without triggering a call
    own_res = client.post(
        "/api/v1/applications/simulate?organization_id=org_sim_a",
        headers={"Authorization": f"Bearer {admin_a_token}"},
    )
    assert own_res.status_code == 200
    assert own_res.json()["success"] is True

    # Platform admin succeeds for target org (200)
    plat_token = create_admin_access_token(
        admin_id="sys_sim_admin",
        email="platform-admin@example.com",
        role="SUPER_ADMIN",
    )
    plat_res = client.post(
        "/api/v1/applications/simulate?organization_id=org_sim_b",
        headers={"Authorization": f"Bearer {plat_token}"},
    )
    assert plat_res.status_code == 200
    assert plat_res.json()["success"] is True
