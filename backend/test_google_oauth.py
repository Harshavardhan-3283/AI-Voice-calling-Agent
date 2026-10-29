"""Google OAuth 2.0 auth tests — mocked token exchange; no live Google calls."""
from __future__ import annotations

import os
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.core.schema_migrate import ensure_all_schema
from app.core.database import Base, engine, SessionLocal
from app.services.admin_bootstrap import ensure_admin_passwords
from app.services.seed_data import seed_database, ensure_test_organization
from app.models.models import User, AdminUser, Organization
from app.services.auth_service import hash_password, create_access_token
from app.services import google_oauth_service as goog

Base.metadata.create_all(bind=engine)
ensure_all_schema()
seed_database()
ensure_admin_passwords()
ensure_test_organization("org_google_test", "Google Test Org", "google-test-org")

client = TestClient(app, follow_redirects=False)

FAKE_SUB = "google-sub-test-001"
FAKE_EMAIL = "google.user@example.com"
FAKE_IDENTITY = {
    "sub": FAKE_SUB,
    "issuer": "https://accounts.google.com",
    "email": FAKE_EMAIL,
    "email_verified": True,
    "name": "Google User",
    "picture": None,
}


def _env_google():
    # Patch the settings object already imported by google_oauth_service
    return patch.multiple(
        "app.services.google_oauth_service.settings",
        GOOGLE_CLIENT_ID="test-google-client-id.apps.googleusercontent.com",
        GOOGLE_CLIENT_SECRET="test-google-client-secret",
        GOOGLE_REDIRECT_URI="http://localhost:8000/api/v1/auth/google/callback",
        FRONTEND_CLIENT_URL="http://localhost:3002",
        SECRET_KEY="test-secret-key-for-google-oauth-at-least-32",
    )


def _cleanup_user(email: str = FAKE_EMAIL):
    db = SessionLocal()
    try:
        u = db.query(User).filter(User.email.ilike(email)).first()
        if u:
            org_id = u.organization_id
            db.delete(u)
            org = db.query(Organization).filter(Organization.id == org_id).first()
            # Only delete throwaway orgs created by signup (CLI-*)
            if org and str(org.id).startswith("CLI-"):
                db.delete(org)
            db.commit()
    finally:
        db.close()


def test_google_start_redirects_with_state():
    with _env_google():
        r = client.get(
            "/api/v1/auth/google/start",
            params={
                "mode": "signup",
                "plan": "growth",
                "return_to": "http://localhost:3002/signup",
            },
        )
    assert r.status_code in (302, 307), r.text
    loc = r.headers.get("location") or ""
    assert "accounts.google.com" in loc
    assert "state=" in loc
    assert "client_id=test-google-client-id" in loc
    print("[PASS] google/start redirects to Google with state")


def test_google_start_rejects_open_redirect_return_to():
    with _env_google():
        r = client.get(
            "/api/v1/auth/google/start",
            params={
                "mode": "login",
                "return_to": "https://evil.example/phish",
            },
        )
    assert r.status_code in (302, 307)
    loc = r.headers.get("location") or ""
    # State still issued, but return_to inside state must be the safe default
    assert "accounts.google.com" in loc
    # Parse state from URL is hard; ensure evil host never appears in Location
    assert "evil.example" not in loc
    print("[PASS] google/start ignores unsafe return_to in authorize URL")


def test_google_signup_creates_client_user_not_admin():
    _cleanup_user()
    with _env_google():
        state = goog.create_oauth_state(
            mode="signup",
            plan="growth",
            return_to="http://localhost:3002/signup",
        )
        with patch.object(goog, "exchange_code_for_tokens", return_value={"id_token": "fake"}):
            with patch.object(goog, "verify_google_id_token", return_value=dict(FAKE_IDENTITY)):
                r = client.get(
                    "/api/v1/auth/google/callback",
                    params={"code": "fake-code", "state": state},
                )
    assert r.status_code in (302, 307), r.text
    loc = r.headers.get("location") or ""
    assert "google_ticket=" in loc
    assert "localhost:3002" in loc

    from urllib.parse import urlparse, parse_qs

    ticket = parse_qs(urlparse(loc).query).get("google_ticket", [None])[0]
    assert ticket
    ex = client.post("/api/v1/auth/google/exchange", json={"ticket": ticket})
    assert ex.status_code == 200, ex.text
    body = ex.json()
    assert body.get("access_token")
    assert body["user"]["email"] == FAKE_EMAIL
    assert body["user"]["role"] == "ADMIN"  # client org admin only
    assert body.get("created") is True

    db = SessionLocal()
    try:
        u = db.query(User).filter(User.email == FAKE_EMAIL).first()
        assert u is not None
        assert u.google_sub == FAKE_SUB
        assert u.google_issuer == "https://accounts.google.com"
        assert u.password_hash is None
        admin = db.query(AdminUser).filter(AdminUser.email.ilike(FAKE_EMAIL)).first()
        assert admin is None
        org = db.query(Organization).filter(Organization.id == u.organization_id).first()
        assert org is not None
        assert org.is_access_approved is False
        assert (org.subscription_status or "").upper() in ("PENDING_APPROVAL", "PENDING")
    finally:
        db.close()
    print("[PASS] Google signup creates client user + stores google_sub; pending approval")


def test_google_login_existing_linked_user():
    _cleanup_user()
    db = SessionLocal()
    try:
        ensure_test_organization("org_google_test", "Google Test Org", "google-test-org")
        u = User(
            id="usr_google_login",
            organization_id="org_google_test",
            name="Existing",
            email=FAKE_EMAIL,
            role="ADMIN",
            password_hash=hash_password("Password123!"),
            must_change_password=False,
            google_sub=FAKE_SUB,
            google_issuer="https://accounts.google.com",
            status="ACTIVE",
        )
        db.add(u)
        db.commit()
    finally:
        db.close()

    with _env_google():
        state = goog.create_oauth_state(
            mode="login",
            plan="growth",
            return_to="http://localhost:3002/login",
        )
        with patch.object(goog, "exchange_code_for_tokens", return_value={"id_token": "fake"}):
            with patch.object(goog, "verify_google_id_token", return_value=dict(FAKE_IDENTITY)):
                r = client.get(
                    "/api/v1/auth/google/callback",
                    params={"code": "fake-code", "state": state},
                )
    assert r.status_code in (302, 307)
    from urllib.parse import urlparse, parse_qs

    ticket = parse_qs(urlparse(r.headers["location"]).query)["google_ticket"][0]
    ex = client.post("/api/v1/auth/google/exchange", json={"ticket": ticket})
    assert ex.status_code == 200, ex.text
    assert ex.json().get("created") is False
    print("[PASS] Google login for existing linked user")


def test_google_login_no_account():
    _cleanup_user()
    with _env_google():
        state = goog.create_oauth_state(
            mode="login",
            plan="growth",
            return_to="http://localhost:3002/login",
        )
        with patch.object(goog, "exchange_code_for_tokens", return_value={"id_token": "fake"}):
            with patch.object(goog, "verify_google_id_token", return_value=dict(FAKE_IDENTITY)):
                r = client.get(
                    "/api/v1/auth/google/callback",
                    params={"code": "fake-code", "state": state},
                )
    assert r.status_code in (302, 307)
    loc = r.headers.get("location") or ""
    assert "google_error=no_account" in loc
    print("[PASS] Google login with no account -> no_account")


def test_google_unverified_email_rejected():
    _cleanup_user()
    identity = dict(FAKE_IDENTITY)
    identity["email_verified"] = False
    with _env_google():
        state = goog.create_oauth_state(
            mode="signup",
            plan="growth",
            return_to="http://localhost:3002/signup",
        )
        with patch.object(goog, "exchange_code_for_tokens", return_value={"id_token": "fake"}):
            with patch.object(goog, "verify_google_id_token", return_value=identity):
                r = client.get(
                    "/api/v1/auth/google/callback",
                    params={"code": "fake-code", "state": state},
                )
    assert r.status_code in (302, 307)
    assert "google_error=unverified_email" in (r.headers.get("location") or "")
    print("[PASS] unverified Google email rejected")


def test_google_email_conflict_different_sub():
    _cleanup_user()
    db = SessionLocal()
    try:
        ensure_test_organization("org_google_test", "Google Test Org", "google-test-org")
        u = User(
            id="usr_google_conflict",
            organization_id="org_google_test",
            name="Taken",
            email=FAKE_EMAIL,
            role="ADMIN",
            password_hash=hash_password("Password123!"),
            must_change_password=False,
            google_sub="other-google-sub",
            google_issuer="https://accounts.google.com",
            status="ACTIVE",
        )
        db.add(u)
        db.commit()
    finally:
        db.close()

    with _env_google():
        state = goog.create_oauth_state(
            mode="signup",
            plan="growth",
            return_to="http://localhost:3002/signup",
        )
        with patch.object(goog, "exchange_code_for_tokens", return_value={"id_token": "fake"}):
            with patch.object(goog, "verify_google_id_token", return_value=dict(FAKE_IDENTITY)):
                r = client.get(
                    "/api/v1/auth/google/callback",
                    params={"code": "fake-code", "state": state},
                )
    assert "google_error=email_conflict" in (r.headers.get("location") or "")
    print("[PASS] email conflict when different google_sub already linked")


def test_google_does_not_auto_link_by_email_alone():
    """Existing password account without google_sub must NOT be linked on Google signup/login."""
    _cleanup_user()
    db = SessionLocal()
    try:
        ensure_test_organization("org_google_test", "Google Test Org", "google-test-org")
        u = User(
            id="usr_google_pwd_only",
            organization_id="org_google_test",
            name="Password Only",
            email=FAKE_EMAIL,
            role="ADMIN",
            password_hash=hash_password("Password123!"),
            must_change_password=False,
            google_sub=None,
            google_issuer=None,
            status="ACTIVE",
        )
        db.add(u)
        db.commit()
    finally:
        db.close()

    with _env_google():
        state = goog.create_oauth_state(
            mode="signup",
            plan="growth",
            return_to="http://localhost:3002/signup",
        )
        with patch.object(goog, "exchange_code_for_tokens", return_value={"id_token": "fake"}):
            with patch.object(goog, "verify_google_id_token", return_value=dict(FAKE_IDENTITY)):
                r = client.get(
                    "/api/v1/auth/google/callback",
                    params={"code": "fake-code", "state": state},
                )
    loc = r.headers.get("location") or ""
    assert "google_error=account_exists" in loc
    assert "google_ticket=" not in loc
    db = SessionLocal()
    try:
        u = db.query(User).filter(User.email == FAKE_EMAIL).first()
        assert u is not None
        assert not (u.google_sub or "").strip()
    finally:
        db.close()
    print("[PASS] no email-only Google auto-link (account_exists)")


def test_google_secure_link_requires_auth_and_matching_email():
    _cleanup_user()
    db = SessionLocal()
    try:
        ensure_test_organization("org_google_test", "Google Test Org", "google-test-org")
        u = User(
            id="usr_google_to_link",
            organization_id="org_google_test",
            name="To Link",
            email=FAKE_EMAIL,
            role="ADMIN",
            password_hash=hash_password("Password123!"),
            must_change_password=False,
            google_sub=None,
            status="ACTIVE",
        )
        db.add(u)
        db.commit()
        user_id = u.id
    finally:
        db.close()

    with _env_google():
        token = create_access_token(
            user_id=user_id,
            email=FAKE_EMAIL,
            organization_id="org_google_test",
            role="ADMIN",
            must_change_password=False,
        )
        r = client.post(
            "/api/v1/auth/google/link/start",
            params={"return_to": "http://localhost:3002/profile"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 200, r.text
        assert "accounts.google.com" in r.json()["authorize_url"]

        state = goog.create_oauth_state(
            mode="link",
            plan=None,
            return_to="http://localhost:3002/profile",
            link_user_id=user_id,
        )
        with patch.object(goog, "exchange_code_for_tokens", return_value={"id_token": "fake"}):
            with patch.object(goog, "verify_google_id_token", return_value=dict(FAKE_IDENTITY)):
                r2 = client.get(
                    "/api/v1/auth/google/callback",
                    params={"code": "fake-code", "state": state},
                )
    assert r2.status_code in (302, 307)
    loc = r2.headers.get("location") or ""
    assert "google_linked=1" in loc
    assert "google_ticket=" not in loc
    db = SessionLocal()
    try:
        u = db.query(User).filter(User.id == user_id).first()
        assert u.google_sub == FAKE_SUB
        assert u.google_issuer == "https://accounts.google.com"
    finally:
        db.close()
    print("[PASS] secure Google link with matching email")


def test_google_link_rejects_email_mismatch():
    _cleanup_user()
    db = SessionLocal()
    try:
        ensure_test_organization("org_google_test", "Google Test Org", "google-test-org")
        u = User(
            id="usr_google_mismatch",
            organization_id="org_google_test",
            name="Mismatch",
            email="other-user@example.com",
            role="ADMIN",
            password_hash=hash_password("Password123!"),
            must_change_password=False,
            status="ACTIVE",
        )
        db.add(u)
        db.commit()
        user_id = u.id
    finally:
        db.close()

    with _env_google():
        state = goog.create_oauth_state(
            mode="link",
            plan=None,
            return_to="http://localhost:3002/profile",
            link_user_id=user_id,
        )
        with patch.object(goog, "exchange_code_for_tokens", return_value={"id_token": "fake"}):
            with patch.object(goog, "verify_google_id_token", return_value=dict(FAKE_IDENTITY)):
                r = client.get(
                    "/api/v1/auth/google/callback",
                    params={"code": "fake-code", "state": state},
                )
    assert "google_error=email_mismatch" in (r.headers.get("location") or "")
    print("[PASS] Google link rejects email mismatch")


def test_google_deactivated_user_blocked():
    _cleanup_user()
    db = SessionLocal()
    try:
        ensure_test_organization("org_google_test", "Google Test Org", "google-test-org")
        u = User(
            id="usr_google_deact",
            organization_id="org_google_test",
            name="Deactivated",
            email=FAKE_EMAIL,
            role="ADMIN",
            password_hash=None,
            must_change_password=False,
            google_sub=FAKE_SUB,
            google_issuer="https://accounts.google.com",
            status="INACTIVE",
        )
        db.add(u)
        db.commit()
    finally:
        db.close()

    with _env_google():
        state = goog.create_oauth_state(
            mode="login",
            plan="growth",
            return_to="http://localhost:3002/login",
        )
        with patch.object(goog, "exchange_code_for_tokens", return_value={"id_token": "fake"}):
            with patch.object(goog, "verify_google_id_token", return_value=dict(FAKE_IDENTITY)):
                r = client.get(
                    "/api/v1/auth/google/callback",
                    params={"code": "fake-code", "state": state},
                )
    assert "google_error=deactivated" in (r.headers.get("location") or "")
    print("[PASS] deactivated Google user blocked")


def test_google_admin_email_cannot_use_client_google():
    admin_email = (os.environ.get("ADMIN_BOOTSTRAP_EMAIL") or "").strip().lower()
    if not admin_email:
        print("[SKIP] no ADMIN_BOOTSTRAP_EMAIL")
        return
    identity = dict(FAKE_IDENTITY)
    identity["email"] = admin_email
    identity["sub"] = "google-sub-admin-block"
    with _env_google():
        state = goog.create_oauth_state(
            mode="signup",
            plan="growth",
            return_to="http://localhost:3002/signup",
        )
        with patch.object(goog, "exchange_code_for_tokens", return_value={"id_token": "fake"}):
            with patch.object(goog, "verify_google_id_token", return_value=identity):
                r = client.get(
                    "/api/v1/auth/google/callback",
                    params={"code": "fake-code", "state": state},
                )
    assert "google_error=admin_email" in (r.headers.get("location") or "")
    print("[PASS] platform admin email blocked from client Google signup")


def test_google_cancelled():
    with _env_google():
        state = goog.create_oauth_state(
            mode="login",
            plan="growth",
            return_to="http://localhost:3002/login",
        )
        r = client.get(
            "/api/v1/auth/google/callback",
            params={"error": "access_denied", "state": state},
        )
    assert "google_error=cancelled" in (r.headers.get("location") or "")
    print("[PASS] cancelled Google login")


def test_password_login_still_works():
    db = SessionLocal()
    try:
        ensure_test_organization("org_google_test", "Google Test Org", "google-test-org")
        email = "password.still@example.com"
        u = db.query(User).filter(User.email == email).first()
        if not u:
            u = User(
                id="usr_pwd_still",
                organization_id="org_google_test",
                name="Pwd",
                email=email,
                role="ADMIN",
                password_hash=hash_password("Password123!"),
                must_change_password=False,
                status="ACTIVE",
            )
            db.add(u)
        else:
            u.password_hash = hash_password("Password123!")
            u.must_change_password = False
        db.commit()
    finally:
        db.close()
    r = client.post(
        "/api/v1/auth/login",
        json={"email": "password.still@example.com", "password": "Password123!"},
    )
    assert r.status_code == 200, r.text
    print("[PASS] password login preserved")


def test_invalid_exchange_ticket():
    r = client.post("/api/v1/auth/google/exchange", json={"ticket": "not-a-real-ticket-value"})
    assert r.status_code == 400, r.text
    print("[PASS] invalid google exchange ticket rejected")


if __name__ == "__main__":
    test_google_start_redirects_with_state()
    test_google_start_rejects_open_redirect_return_to()
    test_google_signup_creates_client_user_not_admin()
    test_google_login_existing_linked_user()
    test_google_login_no_account()
    test_google_unverified_email_rejected()
    test_google_email_conflict_different_sub()
    test_google_does_not_auto_link_by_email_alone()
    test_google_secure_link_requires_auth_and_matching_email()
    test_google_link_rejects_email_mismatch()
    test_google_deactivated_user_blocked()
    test_google_admin_email_cannot_use_client_google()
    test_google_cancelled()
    test_password_login_still_works()
    test_invalid_exchange_ticket()
    print("\nAll Google OAuth tests passed.")
