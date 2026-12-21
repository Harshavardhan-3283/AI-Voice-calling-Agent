"""Phase 3 security verification tests (H-02, H-03, H-04, H-05, H-06, M-03, L-01, L-02)."""
from __future__ import annotations

import hashlib
import time
import uuid

import pyotp
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.websocket import manager, notify_ws_revocation
from app.core.config import check_startup_settings, settings
from app.core.database import SessionLocal
from app.models.models import (
    AdminUser,
    AuditLog,
    ClientRole,
    Organization,
    PasswordResetToken,
    User,
    UserSession,
)
from app.services.audit_service import log_audit_event
from app.services.auth_service import (
    create_access_token,
    create_admin_access_token,
    hash_password,
    verify_password,
)


def _legacy_pbkdf2_hash(password: str, salt: str = "legacysalt123", iterations: int = 100000) -> str:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"
from app.services import rate_limiter


def _clear_rate_limits():
    with rate_limiter._LOCK:
        rate_limiter._WINDOWS.clear()
from app.main import app


client = TestClient(app)


def _cleanup_entities(db, *, org_ids=(), user_ids=(), admin_ids=()):
    if user_ids:
        db.query(UserSession).filter(UserSession.subject_id.in_(user_ids)).delete(synchronize_session=False)
        db.query(PasswordResetToken).filter(PasswordResetToken.subject_id.in_(user_ids)).delete(synchronize_session=False)
        db.query(AuditLog).filter(AuditLog.user_id.in_(user_ids)).delete(synchronize_session=False)
        db.query(User).filter(User.id.in_(user_ids)).delete(synchronize_session=False)
    if admin_ids:
        db.query(UserSession).filter(UserSession.subject_id.in_(admin_ids)).delete(synchronize_session=False)
        db.query(PasswordResetToken).filter(PasswordResetToken.subject_id.in_(admin_ids)).delete(synchronize_session=False)
        db.query(AuditLog).filter(AuditLog.user_id.in_(admin_ids)).delete(synchronize_session=False)
        db.query(AdminUser).filter(AdminUser.id.in_(admin_ids)).delete(synchronize_session=False)
    if org_ids:
        db.query(AuditLog).filter(AuditLog.organization_id.in_(org_ids)).delete(synchronize_session=False)
        db.query(ClientRole).filter(ClientRole.organization_id.in_(org_ids)).delete(synchronize_session=False)
        db.query(Organization).filter(Organization.id.in_(org_ids)).delete(synchronize_session=False)
    db.commit()


def test_h02_websocket_auth_active_admin_and_tenant_revocation():
    _clear_rate_limits()
    uid = uuid.uuid4().hex[:6]
    org_a_id = f"org_p3_a_{uid}"
    user_a_id = f"usr_p3_a_{uid}"
    admin_inactive_id = f"adm_p3_inact_{uid}"
    admin_active_id = f"adm_p3_act_{uid}"

    db = SessionLocal()
    try:
        org_a = Organization(id=org_a_id, name="Phase3 Org A", slug=f"p3-a-{uid}", status="ACTIVE")
        user_a = User(
            id=user_a_id,
            organization_id=org_a_id,
            name="User A",
            email=f"user_a_{uid}@example.com",
            role="ADMIN",
            status="ACTIVE",
            token_version=1,
            password_hash=hash_password("UserPass!1234"),
            must_change_password=False,
        )
        adm_inactive = AdminUser(
            id=admin_inactive_id,
            name="Inactive Admin",
            email=f"adm_inact_{uid}@example.com",
            role="ADMIN",
            status="DEACTIVATED",
            token_version=1,
            password_hash=hash_password("AdminPass!12345"),
        )
        adm_active = AdminUser(
            id=admin_active_id,
            name="Active Admin",
            email=f"adm_act_{uid}@example.com",
            role="ADMIN",
            status="ACTIVE",
            token_version=1,
            password_hash=hash_password("AdminPass!12345"),
        )
        db.add_all([org_a, user_a, adm_inactive, adm_active])
        db.commit()

        # 1. Missing token rejected
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/live-calls"):
                pass

        # 2. Inactive AdminUser rejected
        inactive_tok = create_admin_access_token(
            admin_id=admin_inactive_id,
            email=adm_inactive.email,
            role="ADMIN",
            token_version=1,
        )
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f"/ws/live-calls?token={inactive_tok}"):
                pass

        # 3. Active Admin connects cleanly
        active_admin_tok = create_admin_access_token(
            admin_id=admin_active_id,
            email=adm_active.email,
            role="ADMIN",
            token_version=1,
        )
        with client.websocket_connect(f"/ws/live-calls?token={active_admin_tok}") as ws_adm:
            assert len(manager.active_connections) >= 1
            ws_adm.close()

        # 4. Client user connects, then token_version / revocation disconnects cleanly
        user_tok = create_access_token(
            user_id=user_a_id,
            email=user_a.email,
            organization_id=org_a_id,
            role="ADMIN",
            must_change_password=False,
            token_version=1,
        )
        with client.websocket_connect(f"/ws/live-calls?token={user_tok}") as ws_user:
            init_msg = ws_user.receive_json()
            assert init_msg["type"] == "INITIAL_STATE"
            notify_ws_revocation(subject_id=user_a_id, reason="Test forced revocation")
            with pytest.raises(WebSocketDisconnect):
                ws_user.receive_json()
    finally:
        _cleanup_entities(db, org_ids=(org_a_id,), user_ids=(user_a_id,), admin_ids=(admin_inactive_id, admin_active_id))
        db.close()


def test_h03_m03_l01_l02_auth_hardening_argon2_lockout_and_admin_policy(monkeypatch):
    _clear_rate_limits()
    uid = uuid.uuid4().hex[:6]
    org_id = f"org_p3_auth_{uid}"
    legacy_user_id = f"usr_p3_leg_{uid}"
    admin_id = f"adm_p3_pol_{uid}"
    legacy_email = f"legacy_{uid}@example.com"
    admin_email = f"admin_{uid}@example.com"

    db = SessionLocal()
    try:
        org = Organization(id=org_id, name="Auth Hardening Org", slug=f"auth-hard-{uid}", status="ACTIVE")
        legacy_hash = _legacy_pbkdf2_hash("LegacyPass123!")
        assert legacy_hash.startswith("pbkdf2_sha256$")

        legacy_user = User(
            id=legacy_user_id,
            organization_id=org_id,
            name="Legacy User",
            email=legacy_email,
            role="ADMIN",
            status="ACTIVE",
            token_version=1,
            password_hash=legacy_hash,
            must_change_password=False,
        )
        adm = AdminUser(
            id=admin_id,
            name="Policy Admin",
            email=admin_email,
            role="SUPER_ADMIN",
            status="ACTIVE",
            token_version=1,
            password_hash=hash_password("StrongAdmin#12345"),
        )
        assert adm.password_hash.startswith("$argon2id$")
        db.add_all([org, legacy_user, adm])
        db.commit()

        # Uniform auth failure message for missing email vs wrong password
        r_missing = client.post("/api/v1/auth/login", json={"email": f"nobody_{uid}@example.com", "password": "wrong"})
        r_bad_pw = client.post("/api/v1/auth/login", json={"email": legacy_email, "password": "wrong"})
        assert r_missing.status_code == 401
        assert r_bad_pw.status_code == 401
        assert r_missing.json()["detail"] == r_bad_pw.json()["detail"] == "Invalid email or password"

        # Legacy PBKDF2 user logs in and gets automatically rehashed to Argon2id
        r_ok = client.post("/api/v1/auth/login", json={"email": legacy_email, "password": "LegacyPass123!"})
        assert r_ok.status_code == 200
        db.expire_all()
        reloaded = db.query(User).filter(User.id == legacy_user_id).first()
        assert reloaded.password_hash.startswith("$argon2id$")
        assert verify_password("LegacyPass123!", reloaded.password_hash)

        # Admin strong password policy enforcement (reject weak, allow 12+ complex)
        r_adm_login = client.post("/api/v1/auth/admin/login", json={"email": admin_email, "password": "StrongAdmin#12345"})
        assert r_adm_login.status_code == 200
        adm_tok = r_adm_login.json()["access_token"]

        r_weak = client.post(
            "/api/v1/auth/admin/change-password",
            headers={"Authorization": f"Bearer {adm_tok}"},
            json={"current_password": "StrongAdmin#12345", "new_password": "short"},
        )
        assert r_weak.status_code == 400

        # Brute-force account lockout
        _clear_rate_limits()
        monkeypatch.setattr(settings, "LOGIN_MAX_ATTEMPTS", 3)
        for _ in range(3):
            res_fail = client.post("/api/v1/auth/login", json={"email": legacy_email, "password": "wrong-password"})
            assert res_fail.status_code == 401
        res_locked = client.post("/api/v1/auth/login", json={"email": legacy_email, "password": "LegacyPass123!"})
        assert res_locked.status_code == 429

        # H-04 / L-02 startup config refuses AUTH_DEV_EXPOSE_OTP=true in production
        monkeypatch.setattr(settings, "APP_ENV", "production")
        monkeypatch.setattr(settings, "AUTH_DEV_EXPOSE_OTP", True)
        with pytest.raises(RuntimeError):
            check_startup_settings(settings, env={"SECRET_KEY": "a" * 40, "VOICE_API_SHARED_SECRET": "b" * 32, "RECORDING_TOKEN_SECRET": "c" * 32, "ALLOWED_ORIGINS": "https://app.example.com"})
    finally:
        _clear_rate_limits()
        _cleanup_entities(db, org_ids=(org_id,), user_ids=(legacy_user_id,), admin_ids=(admin_id,))
        db.close()


def test_h05_refresh_rotation_csrf_replay_and_logout_revocation():
    _clear_rate_limits()
    uid = uuid.uuid4().hex[:6]
    org_id = f"org_p3_sess_{uid}"
    user_id = f"usr_p3_sess_{uid}"
    email = f"sess_{uid}@example.com"

    db = SessionLocal()
    try:
        org = Organization(id=org_id, name="Session Org", slug=f"sess-org-{uid}", status="ACTIVE")
        user = User(
            id=user_id,
            organization_id=org_id,
            name="Session User",
            email=email,
            role="ADMIN",
            status="ACTIVE",
            token_version=1,
            password_hash=hash_password("SessionPass!123"),
            must_change_password=False,
        )
        db.add_all([org, user])
        db.commit()

        c = TestClient(app)
        login_res = c.post("/api/v1/auth/login", json={"email": email, "password": "SessionPass!123"})
        assert login_res.status_code == 200
        tok1 = login_res.json()["access_token"]
        old_refresh_cookie = c.cookies.get("crm_client_refresh")
        csrf_cookie = c.cookies.get("crm_csrf_token")
        assert old_refresh_cookie
        assert csrf_cookie

        # Refresh without CSRF header is blocked
        no_csrf = c.post("/api/v1/auth/refresh", json={})
        assert no_csrf.status_code == 403

        # Refresh with CSRF rotates cookie cleanly
        rot = c.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf_cookie}, json={})
        assert rot.status_code == 200
        tok2 = rot.json()["access_token"]
        new_csrf = c.cookies.get("crm_csrf_token")
        assert tok2 != tok1

        # Replaying old refresh token triggers replay family revocation -> 401
        replay_client = TestClient(app)
        replay_client.cookies.set("crm_client_refresh", old_refresh_cookie)
        replay_client.cookies.set("crm_csrf_token", new_csrf)
        replay_res = replay_client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": new_csrf}, json={})
        assert replay_res.status_code == 401

        # Re-login and verify /logout revokes session immediately
        c2 = TestClient(app)
        login2 = c2.post("/api/v1/auth/login", json={"email": email, "password": "SessionPass!123"})
        tok_live = login2.json()["access_token"]
        me_ok = c2.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_live}"})
        assert me_ok.status_code == 200

        out = c2.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {tok_live}"})
        assert out.status_code == 200
        me_revoked = c2.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_live}"})
        assert me_revoked.status_code == 401
    finally:
        _clear_rate_limits()
        _cleanup_entities(db, org_ids=(org_id,), user_ids=(user_id,))
        db.close()


def test_h04_totp_mfa_and_password_reset_and_h06_audit_redaction(monkeypatch):
    _clear_rate_limits()
    uid = uuid.uuid4().hex[:6]
    org_id = f"org_p3_mfa_{uid}"
    user_id = f"usr_p3_mfa_{uid}"
    email = f"mfa_{uid}@example.com"

    captured_reset_urls = []
    monkeypatch.setattr(
        "app.services.email_service.send_password_reset_email",
        lambda *, to_email, recipient_name="", reset_url="", expires_minutes=15: (captured_reset_urls.append(reset_url) or (True, "mocked")),
    )

    db = SessionLocal()
    try:
        org = Organization(id=org_id, name="MFA Org", slug=f"mfa-org-{uid}", status="ACTIVE")
        user = User(
            id=user_id,
            organization_id=org_id,
            name="MFA User",
            email=email,
            role="ADMIN",
            status="ACTIVE",
            token_version=1,
            password_hash=hash_password("MfaPass!12345"),
            must_change_password=False,
        )
        db.add_all([org, user])
        db.commit()

        login_res = client.post("/api/v1/auth/login", json={"email": email, "password": "MfaPass!12345"})
        assert login_res.status_code == 200
        access_tok = login_res.json()["access_token"]

        setup_res = client.post("/api/v1/auth/mfa/setup", headers={"Authorization": f"Bearer {access_tok}"})
        assert setup_res.status_code == 200
        secret = setup_res.json()["secret"]
        assert "otpauth://" in setup_res.json()["otpauth_uri"]

        code = pyotp.TOTP(secret).now()
        enable_res = client.post(
            "/api/v1/auth/mfa/enable",
            headers={"Authorization": f"Bearer {access_tok}"},
            json={"code": code},
        )
        assert enable_res.status_code == 200
        recovery_codes = enable_res.json()["recovery_codes"]
        assert len(recovery_codes) >= 6

        # Subsequent login returns mfa_required challenge (not an access token)
        mfa_login = client.post("/api/v1/auth/login", json={"email": email, "password": "MfaPass!12345"})
        assert mfa_login.status_code == 200
        assert mfa_login.json()["mfa_required"] is True
        ch_tok = mfa_login.json()["challenge_token"]
        assert "access_token" not in mfa_login.json()

        # Challenge token rejected by protected endpoints
        me_with_ch = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {ch_tok}"})
        assert me_with_ch.status_code == 401

        # Verify via one-time recovery code succeeds and consumes it
        ver_res = client.post("/api/v1/auth/mfa/verify", json={"challenge_token": ch_tok, "code": recovery_codes[0]})
        assert ver_res.status_code == 200
        tok_after_mfa = ver_res.json()["access_token"]

        # Forgot + Reset password flow
        fp_res = client.post("/api/v1/auth/forgot-password", json={"email": email})
        assert fp_res.status_code == 200
        assert len(captured_reset_urls) == 1
        raw_reset_token = captured_reset_urls[0].split("reset_token=")[-1]

        rp_res = client.post(
            "/api/v1/auth/reset-password",
            json={"token": raw_reset_token, "new_password": "NewResetPass!999"},
        )
        assert rp_res.status_code == 200

        # Old token revoked upon reset
        old_me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_after_mfa}"})
        assert old_me.status_code == 401

        # Audit redaction verification
        entry = log_audit_event(
            db,
            action="TEST_REDACTION",
            module="Security",
            organization_id=org_id,
            user_id=user_id,
            details={"password": "should-never-appear", "authorization": "Bearer abc", "phone": "+919848012345"},
            auto_commit=True,
        )
        assert entry.details["password"] == "[REDACTED]"
        assert entry.details["authorization"] == "[REDACTED]"
        assert entry.details["phone"] == "***2345"
    finally:
        _clear_rate_limits()
        _cleanup_entities(db, org_ids=(org_id,), user_ids=(user_id,))
        db.close()
