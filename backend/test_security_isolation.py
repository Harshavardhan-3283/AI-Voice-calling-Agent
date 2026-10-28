"""P0 security regression tests — no live calls or messages."""
import os

ADMIN_PASSWORD = os.environ["ADMIN_BOOTSTRAP_PASSWORD"]  # set by conftest.py
from fastapi.testclient import TestClient
from app.main import app
from app.core.schema_migrate import ensure_all_schema
from app.core.database import Base, engine, SessionLocal
from app.services.admin_bootstrap import ensure_admin_passwords
from app.services.seed_data import seed_database, ensure_test_organization
from app.models.models import Organization, User
from app.services.auth_service import hash_password, create_access_token

Base.metadata.create_all(bind=engine)
ensure_all_schema()
seed_database()
ensure_admin_passwords()
ensure_test_organization("org_test_iso_a", "ISO Tenant A", "iso-tenant-a")
ensure_test_organization("org_test_iso_b", "ISO Tenant B", "iso-tenant-b")

client = TestClient(app)


def _ensure_client_user(email: str, org_id: str, password: str = "ClientPass123!") -> None:
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if not user:
            user = User(
                id=f"usr_test_{email.split('@')[0]}",
                organization_id=org_id,
                name="Test User",
                email=email,
                role="ADMIN",
                password_hash=hash_password(password),
                must_change_password=False,
            )
            db.add(user)
        else:
            user.password_hash = hash_password(password)
            user.must_change_password = False
            user.organization_id = org_id
        db.commit()
    finally:
        db.close()


def test_admin_requires_auth():
    r = client.get("/api/v1/company/overview")
    assert r.status_code == 401, r.text
    print("[PASS] unauthenticated /company/overview -> 401")


def test_admin_login_and_access():
    r = client.post(
        "/api/v1/auth/admin/login",
        json={"email": os.environ["ADMIN_BOOTSTRAP_EMAIL"], "password": ADMIN_PASSWORD},
    )
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    r2 = client.get(
        "/api/v1/company/overview",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r2.status_code == 200, r2.text
    assert "top_kpis" in r2.json()
    print("[PASS] admin login + /company/overview")


def test_client_token_cannot_access_admin():
    _ensure_client_user("iso_a@test.local", "org_test_iso_a")
    r = client.post(
        "/api/v1/auth/login",
        json={"email": "iso_a@test.local", "password": "ClientPass123!"},
    )
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    r2 = client.get(
        "/api/v1/company/overview",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r2.status_code == 403, r2.text
    print("[PASS] client token blocked from admin APIs")


def test_tenant_isolation_calls():
    db = SessionLocal()
    orgs = db.query(Organization).limit(2).all()
    db.close()
    assert len(orgs) >= 2
    org_a, org_b = orgs[0].id, orgs[1].id
    _ensure_client_user("iso_tenant_a@test.local", org_a)
    r = client.post(
        "/api/v1/auth/login",
        json={"email": "iso_tenant_a@test.local", "password": "ClientPass123!"},
    )
    token = r.json()["access_token"]
    # Spoof other org
    r2 = client.get(
        f"/api/v1/calls?organization_id={org_b}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r2.status_code == 403, r2.text
    # Own org (or omitted) works
    r3 = client.get(
        "/api/v1/calls?limit=5",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r3.status_code == 200, r3.text
    for row in r3.json():
        assert row.get("organization_id") == org_a
    print("[PASS] tenant isolation on /calls")


def test_form_submit_requires_api_key():
    r = client.post(
        "/api/v1/applications/submit",
        json={
            "customer_name": "No Key Lead",
            "phone": "9876500001",
            "form_name": "Audit",
            "auto_call": False,
        },
    )
    assert r.status_code == 401, r.text
    print("[PASS] form submit without API key -> 401")


def test_form_submit_invalid_key():
    r = client.post(
        "/api/v1/applications/submit",
        json={
            "customer_name": "Bad Key",
            "phone": "9876500002",
            "api_key": "kn_live_invalid_key_xxxxxx",
            "auto_call": False,
        },
    )
    assert r.status_code == 401, r.text
    print("[PASS] form submit invalid API key -> 401")


def test_unauthenticated_calls_rejected():
    r = client.get("/api/v1/calls")
    assert r.status_code == 401, r.text
    print("[PASS] unauthenticated /calls -> 401")


def test_form_submit_valid_key_creates_lead():
    db = SessionLocal()
    org = db.query(Organization).filter(Organization.api_key.isnot(None)).first()
    db.close()
    assert org and org.api_key
    phone = f"98765{str(int(__import__('time').time()) % 100000).zfill(5)}"
    r = client.post(
        "/api/v1/applications/submit",
        headers={"X-API-Key": org.api_key},
        json={
            "customer_name": "Valid Key Lead",
            "phone": phone,
            "form_name": "Security Test Form",
            "event_id": f"sec_evt_{phone}",
            "auto_call": False,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body.get("success") is True
    assert body.get("application_id")
    # Idempotent replay
    r2 = client.post(
        "/api/v1/applications/submit",
        headers={"X-API-Key": org.api_key},
        json={
            "customer_name": "Valid Key Lead",
            "phone": phone,
            "form_name": "Security Test Form",
            "event_id": f"sec_evt_{phone}",
            "auto_call": False,
        },
    )
    assert r2.status_code == 200, r2.text
    assert r2.json().get("duplicate") is True
    print("[PASS] valid API key creates lead + idempotent duplicate")


def test_inbound_unmatched_did_rejected():
    r = client.post(
        "/api/v1/webhooks/telephony",
        json={
            "event": "ANSWERED",
            "Direction": "inbound",
            "To": "+910000000000",
            "From": "+919876543210",
            "CallUUID": f"uuid_unmatched_{__import__('time').time()}",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body.get("routed") is False
    print("[PASS] unmatched inbound DID not routed to default org")


def test_recording_token_forged_rejected():
    r = client.get("/api/v1/storage/recordings/rec_fake/stream?token=auth_token_sig_forged")
    assert r.status_code == 403, r.text
    print("[PASS] forged recording token -> 403")


if __name__ == "__main__":
    test_admin_requires_auth()
    test_admin_login_and_access()
    test_client_token_cannot_access_admin()
    test_tenant_isolation_calls()
    test_form_submit_requires_api_key()
    test_form_submit_invalid_key()
    test_unauthenticated_calls_rejected()
    test_form_submit_valid_key_creates_lead()
    test_inbound_unmatched_did_rejected()
    test_recording_token_forged_rejected()
    print("\nAll security isolation tests passed.")
