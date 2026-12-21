"""Client and admin portal authentication endpoints."""
from __future__ import annotations

import hmac
import logging
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import _bearer, get_current_admin, get_current_user
from app.core.validation import normalize_email, validate_password_strength
from app.models.models import AdminUser, Organization, PasswordResetToken, User
from app.services.audit_service import extract_client_meta, log_audit_event
from app.services.auth_service import (
    build_totp_uri,
    create_access_token,
    create_admin_access_token,
    create_mfa_challenge_token,
    create_refresh_session,
    decode_access_token,
    decrypt_mfa_secret,
    encrypt_mfa_secret,
    generate_recovery_codes,
    generate_totp_secret,
    hash_opaque_token,
    hash_password,
    needs_password_rehash,
    revoke_subject_sessions,
    rotate_refresh_session,
    verify_and_consume_recovery_code,
    verify_password,
    verify_totp_code,
)
from app.services.rate_limiter import check_rate_limit

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Auth"])

_CLIENT_REFRESH_COOKIE = "crm_client_refresh"
_ADMIN_REFRESH_COOKIE = "crm_admin_refresh"
_CSRF_COOKIE = "crm_csrf_token"

# Dummy hash used to keep non-existent/passwordless login timing comparable
_DUMMY_HASH = hash_password("RotateeDummyTimingGuard#2026!")
_FAIL_LOCK = threading.Lock()
_FAILED_LOGINS: Dict[str, List[float]] = {}


def _client_ip(request: Optional[Request]) -> str:
    if request is None:
        return "unknown"
    fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    return fwd or (request.client.host if request.client else "unknown")


def _enforce_login_rate_and_lockout(request: Optional[Request], portal: str, email: str) -> None:
    ip = _client_ip(request)
    ip_limit = max(1, int(getattr(settings, "LOGIN_IP_RATE_PER_MIN", 20)))
    allowed, retry_ip = check_rate_limit(f"login_ip:{portal}", ip, limit=ip_limit, window_seconds=60)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts from this network. Please try again later.",
            headers={"Retry-After": str(retry_ip)},
        )

    max_attempts = int(getattr(settings, "LOGIN_MAX_ATTEMPTS", 5))
    lockout_sec = max(60, int(getattr(settings, "LOGIN_LOCKOUT_SECONDS", 900)))
    if max_attempts <= 0:
        return

    now = time.time()
    key = f"{portal}:{email}"
    with _FAIL_LOCK:
        stamps = [ts for ts in _FAILED_LOGINS.get(key, []) if ts > now - lockout_sec]
        _FAILED_LOGINS[key] = stamps
        if len(stamps) >= max_attempts:
            retry_after = max(1, int(stamps[0] + lockout_sec - now))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Account temporarily locked due to too many failed attempts. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )


def _record_login_failure(db: Session, request: Optional[Request], portal: str, email: str, organization_id: Optional[str] = None, user_id: Optional[str] = None) -> None:
    lockout_sec = max(60, int(getattr(settings, "LOGIN_LOCKOUT_SECONDS", 900)))
    max_attempts = int(getattr(settings, "LOGIN_MAX_ATTEMPTS", 5))
    now = time.time()
    key = f"{portal}:{email}"
    count = 0
    if max_attempts > 0:
        with _FAIL_LOCK:
            stamps = [ts for ts in _FAILED_LOGINS.get(key, []) if ts > now - lockout_sec]
            stamps.append(now)
            _FAILED_LOGINS[key] = stamps
            count = len(stamps)

    log_audit_event(
        db,
        action="LOGIN_LOCKED" if (max_attempts > 0 and count >= max_attempts) else "LOGIN_FAILED",
        module="Auth",
        organization_id=organization_id,
        user_id=user_id,
        user_name=email,
        status="FAILURE",
        request=request,
        details={"portal": portal, "email": email, "recent_failures": count},
        auto_commit=True,
    )


def _clear_login_failures(portal: str, email: str) -> None:
    with _FAIL_LOCK:
        _FAILED_LOGINS.pop(f"{portal}:{email}", None)


def _set_auth_cookies(response: Optional[Response], *, subject_type: str, raw_refresh: str) -> None:
    if response is None:
        return
    cookie_name = _ADMIN_REFRESH_COOKIE if subject_type == "ADMIN" else _CLIENT_REFRESH_COOKIE
    max_age = max(60, int(getattr(settings, "REFRESH_TOKEN_EXPIRE_MINUTES", 10080))) * 60
    secure = bool(getattr(settings, "COOKIE_SECURE", False))
    response.set_cookie(
        key=cookie_name,
        value=raw_refresh,
        httponly=True,
        secure=secure,
        samesite="lax",
        max_age=max_age,
        path="/api/v1/auth",
    )
    response.set_cookie(
        key=_CSRF_COOKIE,
        value=secrets.token_urlsafe(24),
        httponly=False,
        secure=secure,
        samesite="lax",
        max_age=max_age,
        path="/",
    )


def _clear_auth_cookies(response: Optional[Response], *, subject_type: str) -> None:
    if response is None:
        return
    cookie_name = _ADMIN_REFRESH_COOKIE if subject_type == "ADMIN" else _CLIENT_REFRESH_COOKIE
    response.delete_cookie(key=cookie_name, path="/api/v1/auth")
    response.delete_cookie(key=_CSRF_COOKIE, path="/")


def _verify_cookie_csrf(request: Request) -> None:
    cookie_val = (request.cookies.get(_CSRF_COOKIE) or "").strip()
    header_val = (request.headers.get("x-csrf-token") or "").strip()
    if not cookie_val or not header_val or not hmac.compare_digest(cookie_val, header_val):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing or invalid CSRF token.",
        )


class LoginRequest(BaseModel):
    email: str = Field(min_length=3)
    password: str = Field(min_length=1)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v, required=True) or ""


class GoogleExchangeRequest(BaseModel):
    ticket: str = Field(min_length=16, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=1, max_length=128)


class MfaVerifyRequest(BaseModel):
    challenge_token: str = Field(min_length=10)
    code: str = Field(min_length=4, max_length=32)


class MfaCodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=12)


class MfaDisableRequest(BaseModel):
    current_password: str = Field(min_length=1)
    code: str = Field(min_length=4, max_length=32)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3)
    portal: str = Field(default="client")

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v, required=True) or ""


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: Optional[str] = None


def _org_access_approved(org: Optional[Organization]) -> bool:
    """False until admin approves landing-page subscription signups; True for admin-created clients."""
    if org is None:
        return True
    status = (getattr(org, "subscription_status", None) or "").upper()
    if status in ("PENDING_APPROVAL", "REJECTED", "PENDING"):
        return False
    raw = getattr(org, "is_access_approved", None)
    if raw is None:
        return True
    return bool(raw)


def _assert_org_active(org: Optional[Organization]) -> None:
    if org is not None and (org.status or "ACTIVE").upper() != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User organization is deactivated. Contact your platform administrator.",
        )


def _user_payload(user: User, org: Optional[Organization] = None, db: Optional[Session] = None) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "organization_id": user.organization_id,
        "organization_name": org.name if org else None,
        "must_change_password": bool(user.must_change_password),
        "mfa_enabled": bool(getattr(user, "mfa_enabled", False)),
        "avatar_url": user.avatar_url,
        "phone": user.phone or "",
        "status": (user.status or "ACTIVE").upper(),
        "google_linked": bool((getattr(user, "google_sub", None) or "").strip()),
        "is_access_approved": _org_access_approved(org),
        "subscription_status": getattr(org, "subscription_status", "ACTIVE") if org else "ACTIVE",
        "plan_tier": getattr(org, "plan_tier", "PAY_AS_YOU_GO") if org else "PAY_AS_YOU_GO",
        "billing_mode": getattr(org, "billing_mode", "PAYG") if org else "PAYG",
        "included_minutes": getattr(org, "included_minutes", None) if org else None,
        "rate_per_minute": float(getattr(org, "rate_per_minute", 0) or 0) if org else 0,
        "has_billing": True,
        "is_payg": True,
        "is_subscription": False,
        "minutes_used": 0,
        "minutes_remaining": None,
        "quota_exhausted": False,
        "subscription_activated_at": None,
        "subscription_expires_at": None,
        "subscription_expired": False,
        "subscription_days_remaining": None,
        "subscription_validity_days": 30,
    }
    if db is not None and org is not None:
        from app.services.plan_quota_service import quota_snapshot
        from app.services.platform_permissions import normalize_platform_permissions

        snap = quota_snapshot(db, org)
        payload.update({
            "billing_mode": snap["billing_mode"],
            "included_minutes": snap["included_minutes"],
            "rate_per_minute": snap["rate_per_minute"],
            "has_billing": snap["has_billing"],
            "is_payg": snap["is_payg"],
            "is_subscription": snap["is_subscription"],
            "minutes_used": snap["minutes_used"],
            "minutes_remaining": snap["minutes_remaining"],
            "quota_exhausted": snap["quota_exhausted"],
            "subscription_activated_at": snap.get("subscription_activated_at"),
            "subscription_expires_at": snap.get("subscription_expires_at"),
            "subscription_expired": snap.get("subscription_expired", False),
            "subscription_days_remaining": snap.get("subscription_days_remaining"),
            "subscription_validity_days": snap.get("subscription_validity_days", 30),
            "platform_permissions": normalize_platform_permissions(
                getattr(org, "platform_permissions", None)
            ),
        })
    elif org is not None:
        from app.services.platform_permissions import normalize_platform_permissions

        payload["platform_permissions"] = normalize_platform_permissions(
            getattr(org, "platform_permissions", None)
        )
    if db is not None:
        from app.services.team_service import is_super_admin, resolve_permissions

        role = user.client_role
        has_project_number = True
        if org is not None:
            from app.models.models import Project
            from app.services.project_service import ensure_default_project

            ensure_default_project(db, org.id)
            has_project_number = bool(
                db.query(Project.id)
                .filter(
                    Project.organization_id == org.id,
                    Project.status != "ARCHIVED",
                    Project.receiving_phone_number.isnot(None),
                    Project.receiving_phone_number != "",
                )
                .first()
            )
        payload.update({
            "is_super_admin": is_super_admin(user),
            "client_role_id": user.client_role_id,
            "client_role_name": role.name if role else ("Super Admin" if is_super_admin(user) else None),
            "permissions": resolve_permissions(db, user),
            "has_project_number": has_project_number,
        })
    return payload


def _issue_client_session(
    db: Session,
    user: User,
    org: Optional[Organization],
    *,
    request: Optional[Request] = None,
    response: Optional[Response] = None,
) -> Tuple[str, str]:
    meta = extract_client_meta(request)
    sid, raw_refresh = create_refresh_session(
        db,
        subject_type="USER",
        subject_id=user.id,
        organization_id=user.organization_id,
        ip_address=meta["ip_address"],
        user_agent=meta["user_agent"],
    )
    token = create_access_token(
        user_id=user.id,
        email=user.email,
        organization_id=user.organization_id,
        role=user.role or "ADMIN",
        must_change_password=bool(user.must_change_password),
        token_version=int(getattr(user, "token_version", 1) or 1),
        session_id=sid,
    )
    _set_auth_cookies(response, subject_type="USER", raw_refresh=raw_refresh)
    return token, sid


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    email = payload.email.strip().lower()
    _enforce_login_rate_and_lockout(request, "client", email)

    strict_enum = bool(getattr(settings, "AUTH_ENUMERATION_STRICT", True))
    user = db.query(User).filter(User.email == email).first()
    if not user:
        user = db.query(User).filter(User.email.ilike(email)).first()

    if not user:
        verify_password(payload.password, _DUMMY_HASH)
        _record_login_failure(db, request, "client", email)
        if not strict_enum:
            admin = (
                db.query(AdminUser).filter(AdminUser.email == email).first()
                or db.query(AdminUser).filter(AdminUser.email.ilike(email)).first()
            )
            if admin:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=(
                        "This email is a Company Admin account. "
                        "Sign in at the Admin portal (http://localhost:3001), not the Client Portal. "
                        "Client Portal needs a Pay as you go client user created via Master Creations."
                    ),
                )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.password_hash:
        verify_password(payload.password, _DUMMY_HASH)
        _record_login_failure(db, request, "client", email, organization_id=user.organization_id, user_id=user.id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password" if strict_enum else "This account uses Google sign-in. Use Continue with Google.",
        )

    if not verify_password(payload.password, user.password_hash):
        _record_login_failure(db, request, "client", email, organization_id=user.organization_id, user_id=user.id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if (user.status or "ACTIVE").upper() != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is deactivated. Contact your client Super Admin.",
        )

    org = db.query(Organization).filter(Organization.id == user.organization_id).first()
    _assert_org_active(org)
    from app.services.plan_quota_service import is_subscription_org
    if org is not None and is_subscription_org(org):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Subscription plans are disabled in Phase 1. Only admin-created Pay as you go accounts can sign in.",
        )

    _clear_login_failures("client", email)
    if needs_password_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    if bool(getattr(user, "mfa_enabled", False)) and getattr(user, "mfa_secret_encrypted", None):
        challenge = create_mfa_challenge_token(
            subject_type="USER",
            subject_id=user.id,
            email=user.email,
        )
        db.commit()
        return {
            "mfa_required": True,
            "challenge_token": challenge,
            "email": user.email,
        }

    user.last_login = datetime.now(timezone.utc)
    token, sid = _issue_client_session(db, user, org, request=request, response=response)
    log_audit_event(
        db,
        action="LOGIN_SUCCESS",
        module="Auth",
        organization_id=user.organization_id,
        user_id=user.id,
        user_name=user.name,
        resource_id=sid,
        request=request,
        details={"portal": "client", "method": "password"},
    )
    db.commit()
    db.refresh(user)

    return {
        "access_token": token,
        "token_type": "bearer",
        "must_change_password": bool(user.must_change_password),
        "user": _user_payload(user, org, db),
    }


def _session_payload_for_user(
    db: Session,
    user: User,
    *,
    created: bool = False,
    message: str = "Signed in with Google.",
    request: Optional[Request] = None,
    response: Optional[Response] = None,
) -> Dict[str, Any]:
    org = db.query(Organization).filter(Organization.id == user.organization_id).first()
    token, _sid = _issue_client_session(db, user, org, request=request, response=response)
    db.commit()
    return {
        "success": True,
        "message": message,
        "access_token": token,
        "token_type": "bearer",
        "must_change_password": bool(user.must_change_password),
        "user": _user_payload(user, org, db),
        "created": created,
    }


def _complete_google_identity(
    db: Session,
    *,
    identity: Dict[str, Any],
    mode: str,
    plan: Optional[str],
    link_user_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolve Google identity to a *client* User. Never creates AdminUser.

    Account linking by email alone is forbidden. Linking requires mode=link with an
    authenticated user id in OAuth state, plus verified email matching that user.
    """
    from app.services.google_oauth_service import GOOGLE_ISSUERS

    sub = (identity.get("sub") or "").strip()
    issuer = (identity.get("issuer") or "https://accounts.google.com").strip()
    if issuer not in GOOGLE_ISSUERS and issuer != "https://accounts.google.com":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google token issuer mismatch.",
        )
    issuer = "https://accounts.google.com"
    email = (identity.get("email") or "").strip().lower()
    email_verified = bool(identity.get("email_verified"))
    picture = identity.get("picture")

    if not sub:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google identity is missing a stable subject.",
        )
    if not email_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google email is not verified. Cannot continue with Google.",
        )
    if not email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google account did not return an email address.",
        )

    # Platform admins must use the Admin portal — never grant admin via Google client signup
    admin_hit = (
        db.query(AdminUser).filter(AdminUser.email == email).first()
        or db.query(AdminUser).filter(AdminUser.email.ilike(email)).first()
    )
    if admin_hit:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "This email belongs to a Company Admin account. "
                "Sign in at the Admin portal, not with Google on the Client Portal."
            ),
        )

    mode_n = (mode or "login").strip().lower()
    if mode_n not in ("login", "link"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-signup is disabled in Phase 1. Accounts are created by admin only.",
        )

    by_sub = (
        db.query(User)
        .filter(User.google_sub == sub, User.google_issuer == issuer)
        .first()
    )

    # --- Explicit authenticated link flow (never email-only merge) ---
    if mode_n == "link":
        if not (link_user_id or "").strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Google account linking requires an authenticated session.",
            )
        target = db.query(User).filter(User.id == link_user_id.strip()).first()
        if not target:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found for Google linking.",
            )
        if (target.status or "ACTIVE").upper() != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your account is deactivated. Contact your client Super Admin.",
            )
        link_org = db.query(Organization).filter(Organization.id == target.organization_id).first()
        _assert_org_active(link_org)
        if (target.email or "").strip().lower() != email:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Google email must match your account email to link.",
            )
        if by_sub and by_sub.id != target.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This Google account is already linked to a different user.",
            )
        existing_sub = (target.google_sub or "").strip()
        if existing_sub and existing_sub != sub:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This email is already linked to a different Google account.",
            )
        target.google_sub = sub
        target.google_issuer = issuer
        if picture and not target.avatar_url:
            target.avatar_url = picture
        # Do not touch subscription / approval fields
        db.commit()
        db.refresh(target)
        return _session_payload_for_user(
            db,
            target,
            created=False,
            message="Google account linked successfully.",
        )

    if by_sub:
        if (by_sub.status or "ACTIVE").upper() != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your account is deactivated. Contact your client Super Admin.",
            )
        sub_org = db.query(Organization).filter(Organization.id == by_sub.organization_id).first()
        _assert_org_active(sub_org)
        from app.services.plan_quota_service import is_subscription_org
        if sub_org is not None and is_subscription_org(sub_org):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Subscription plans are disabled in Phase 1. Only Pay as you go accounts can sign in.",
            )
        if picture and not by_sub.avatar_url:
            by_sub.avatar_url = picture
        by_sub.last_login = datetime.now(timezone.utc)
        # Login must not reactivate subscriptions or change billing status
        db.commit()
        db.refresh(by_sub)
        return _session_payload_for_user(db, by_sub, created=False)

    by_email = db.query(User).filter(User.email.ilike(email)).first()
    if by_email:
        existing_sub = (by_email.google_sub or "").strip()
        if existing_sub and existing_sub != sub:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This email is already linked to a different Google account.",
            )
        # Email match alone is not enough to link or sign in
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "An account with this email already exists. "
                "Sign in with your password, then link Google from Profile."
            ),
        )

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="No account found for this Google email. Client accounts are created by admin only.",
    )


@router.get("/google/start")
def google_oauth_start(
    mode: str = Query("login"),
    plan: Optional[str] = Query(None),
    return_to: Optional[str] = Query(None),
) -> RedirectResponse:
    """Begin Google OAuth 2.0 authorization-code flow (login only in Phase 1)."""
    from app.services import google_oauth_service as goog

    mode_n = (mode or "login").strip().lower()
    if mode_n != "login":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-signup is disabled in Phase 1. Accounts are created by admin only.",
        )
    dest = (return_to or "").strip() or goog.default_return_to(mode_n)
    if not goog.is_safe_client_return_url(dest):
        dest = goog.default_return_to(mode_n)
    state = goog.create_oauth_state(mode=mode_n, plan=None, return_to=dest)
    return RedirectResponse(url=goog.build_google_authorize_url(state), status_code=302)


@router.post("/google/link/start")
def google_oauth_link_start(
    return_to: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Authenticated clients start Google linking (no email-only merge)."""
    from app.services import google_oauth_service as goog

    if (current_user.status or "ACTIVE").upper() != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is deactivated. Contact your client Super Admin.",
        )
    dest = (return_to or "").strip() or goog.default_return_to("link")
    if not goog.is_safe_client_return_url(dest):
        dest = goog.default_return_to("link")
    state = goog.create_oauth_state(
        mode="link",
        plan=None,
        return_to=dest,
        link_user_id=current_user.id,
    )
    return {
        "success": True,
        "authorize_url": goog.build_google_authorize_url(state),
    }


@router.get("/google/callback")
def google_oauth_callback(
    db: Session = Depends(get_db),
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
) -> RedirectResponse:
    """Google redirect URI — exchange code, mint one-time ticket, redirect to client portal."""
    from app.services import google_oauth_service as goog

    fallback = goog.default_return_to("login")
    return_to = fallback
    try:
        if not state:
            raise HTTPException(status_code=400, detail="Missing OAuth state.")
        state_data = goog.parse_oauth_state(state)
        return_to = state_data.get("return_to") or fallback
        if not goog.is_safe_client_return_url(return_to):
            return_to = fallback
        mode = state_data.get("mode") or "login"
        plan = state_data.get("plan")
        expected_nonce = state_data.get("nonce")
        link_user_id = state_data.get("link_user_id")

        if error:
            err_code = "cancelled" if error == "access_denied" else "auth_failed"
            return RedirectResponse(
                url=goog.append_query(return_to, google_error=err_code),
                status_code=302,
            )
        if not code:
            return RedirectResponse(
                url=goog.append_query(return_to, google_error="missing_code"),
                status_code=302,
            )

        token_payload = goog.exchange_code_for_tokens(code)
        id_token = token_payload.get("id_token")
        if not id_token:
            return RedirectResponse(
                url=goog.append_query(return_to, google_error="no_id_token"),
                status_code=302,
            )
        identity = goog.verify_google_id_token(id_token, expected_nonce=expected_nonce)
        session = _complete_google_identity(
            db,
            identity=identity,
            mode=mode,
            plan=plan,
            link_user_id=link_user_id,
        )
        if mode == "link":
            return RedirectResponse(
                url=goog.append_query(return_to, google_linked="1"),
                status_code=302,
            )
        ticket = goog.mint_exchange_ticket(
            user_id=session["user"]["id"],
            created=bool(session.get("created")),
        )
        # Do not put access tokens in the redirect URL
        return RedirectResponse(
            url=goog.append_query(return_to, google_ticket=ticket),
            status_code=302,
        )
    except HTTPException as exc:
        detail = str(exc.detail or "auth_failed")
        code_map = {
            "deactivated": "deactivated",
            "different Google": "email_conflict",
            "already linked to a different": "email_conflict",
            "Admin": "admin_email",
            "No account found": "no_account",
            "not verified": "unverified_email",
            "not configured": "not_configured",
            "already exists": "account_exists",
            "must match your account email": "email_mismatch",
            "nonce mismatch": "auth_failed",
            "expired": "auth_failed",
        }
        err = "auth_failed"
        for needle, mapped in code_map.items():
            if needle.lower() in detail.lower():
                err = mapped
                break
        logger.info("Google OAuth callback rejected: %s", err)
        safe = return_to if goog.is_safe_client_return_url(return_to) else fallback
        return RedirectResponse(url=goog.append_query(safe, google_error=err), status_code=302)
    except Exception:
        logger.exception("Google OAuth callback failed")
        safe = return_to if goog.is_safe_client_return_url(return_to) else fallback
        return RedirectResponse(
            url=goog.append_query(safe, google_error="auth_failed"),
            status_code=302,
        )


@router.post("/google/exchange")
def google_oauth_exchange(
    payload: GoogleExchangeRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Exchange a one-time Google OAuth ticket for the normal client JWT session."""
    from app.services import google_oauth_service as goog

    entry = goog.consume_exchange_ticket(payload.ticket.strip())
    user = db.query(User).filter(User.id == entry["user_id"]).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found for Google sign-in ticket.",
        )
    if (user.status or "ACTIVE").upper() != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is deactivated. Contact your client Super Admin.",
        )
    org = db.query(Organization).filter(Organization.id == user.organization_id).first()
    _assert_org_active(org)
    from app.services.plan_quota_service import is_subscription_org
    if org is not None and is_subscription_org(org):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Subscription plans are disabled in Phase 1. Only admin-created Pay as you go accounts can sign in.",
        )
    log_audit_event(
        db,
        action="LOGIN_SUCCESS",
        module="Auth",
        organization_id=user.organization_id,
        user_id=user.id,
        user_name=user.name,
        request=request,
        details={"portal": "client", "method": "google"},
    )
    return _session_payload_for_user(
        db,
        user,
        created=False,
        message="Signed in with Google.",
        request=request,
        response=response,
    )


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    if not verify_password(payload.current_password, current_user.password_hash):
        log_audit_event(
            db,
            action="PASSWORD_CHANGE",
            module="Auth",
            organization_id=current_user.organization_id,
            user_id=current_user.id,
            user_name=current_user.name,
            status="FAILURE",
            request=request,
            details={"reason": "incorrect_current_password"},
            auto_commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )

    try:
        validate_password_strength(
            payload.new_password,
            min_len=8,
            require_complexity=False,
            current_password=payload.current_password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    current_user.password_hash = hash_password(payload.new_password)
    current_user.must_change_password = False
    current_user.password_changed_at = datetime.now(timezone.utc)
    revoke_subject_sessions(
        db,
        subject_type="USER",
        subject_id=current_user.id,
        bump_token_version=True,
    )
    org = db.query(Organization).filter(Organization.id == current_user.organization_id).first()
    token, sid = _issue_client_session(db, current_user, org, request=request, response=response)
    log_audit_event(
        db,
        action="PASSWORD_CHANGE",
        module="Auth",
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        user_name=current_user.name,
        resource_id=sid,
        request=request,
    )
    db.commit()
    db.refresh(current_user)

    return {
        "success": True,
        "message": "Password updated successfully",
        "access_token": token,
        "token_type": "bearer",
        "must_change_password": False,
        "user": _user_payload(current_user, org, db),
    }


@router.get("/me")
def me(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    org = db.query(Organization).filter(Organization.id == current_user.organization_id).first()
    return _user_payload(current_user, org, db)


@router.get("/profile")
def get_client_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Logged-in client profile: account + business details for the Settings page."""
    from app.services.platform_permissions import normalize_platform_permissions

    org = db.query(Organization).filter(Organization.id == current_user.organization_id).first()
    org_payload = None
    if org:
        raw_perms = getattr(org, "platform_permissions", None)
        org_payload = {
            "id": org.id,
            "name": org.name,
            "slug": org.slug,
            "business_type": org.industry,
            "address": org.address,
            "contact_name": org.contact_name,
            "contact_email": org.contact_email,
            "contact_phone": org.contact_phone,
            "timezone": org.timezone,
            "business_hours_start": org.business_hours_start,
            "business_hours_end": org.business_hours_end,
            "status": org.status,
            "billing_status": org.billing_status,
            "website_url": org.website_url,
            "receiving_phone_number": org.receiving_phone_number,
            "created_at": org.created_at.isoformat() if org.created_at else None,
            "rate_per_minute": float(org.rate_per_minute or 0),
            "billing_mode": getattr(org, "billing_mode", None) or "PAYG",
            "platform_permissions": (
                normalize_platform_permissions(raw_perms) if raw_perms is not None else None
            ),
        }
    return {
        "user": _user_payload(current_user, org, db),
        "organization": org_payload,
    }


# ==========================================
# PLATFORM ADMIN AUTH
# ==========================================

def _admin_payload(admin: AdminUser) -> Dict[str, Any]:
    return {
        "id": admin.id,
        "name": admin.name,
        "email": admin.email,
        "role": admin.role,
        "status": admin.status,
        "mfa_enabled": bool(getattr(admin, "mfa_enabled", False)),
        "portal": "admin",
    }


def _issue_admin_session(
    db: Session,
    admin: AdminUser,
    *,
    request: Optional[Request] = None,
    response: Optional[Response] = None,
) -> Tuple[str, str]:
    meta = extract_client_meta(request)
    sid, raw_refresh = create_refresh_session(
        db,
        subject_type="ADMIN",
        subject_id=admin.id,
        organization_id=None,
        ip_address=meta["ip_address"],
        user_agent=meta["user_agent"],
    )
    token = create_admin_access_token(
        admin_id=admin.id,
        email=admin.email,
        role=admin.role or "ADMIN",
        token_version=int(getattr(admin, "token_version", 1) or 1),
        session_id=sid,
    )
    _set_auth_cookies(response, subject_type="ADMIN", raw_refresh=raw_refresh)
    return token, sid


@router.post("/admin/login")
def admin_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    from app.services.admin_bootstrap import (
        ensure_admin_passwords,
        primary_admin_email,
        resolve_primary_admin_password,
    )

    email = payload.email.strip().lower()
    _enforce_login_rate_and_lockout(request, "admin", email)
    pwd = payload.password

    admin = db.query(AdminUser).filter(AdminUser.email == email).first()
    if not admin:
        admin = db.query(AdminUser).filter(AdminUser.email.ilike(email)).first()

    # Empty DB after schema wipe: create primary admin from .env only when
    # the login credentials match those env values (no hardcoded fallbacks).
    if not admin:
        env_email = primary_admin_email()
        env_pwd = resolve_primary_admin_password()
        if env_email and env_pwd and email == env_email and pwd == env_pwd:
            if ensure_admin_passwords():
                db.expire_all()
                admin = (
                    db.query(AdminUser).filter(AdminUser.email.ilike(email)).first()
                )

    if not admin:
        verify_password(pwd, _DUMMY_HASH)
        _record_login_failure(db, request, "admin", email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid administrator email or password.",
        )

    if not verify_password(pwd, admin.password_hash):
        _record_login_failure(db, request, "admin", email, user_id=admin.id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid administrator email or password.",
        )
    if (admin.status or "").upper() != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This administrator account is deactivated. Please contact platform support.",
        )

    _clear_login_failures("admin", email)
    if needs_password_rehash(admin.password_hash):
        admin.password_hash = hash_password(pwd)

    if bool(getattr(admin, "mfa_enabled", False)) and getattr(admin, "mfa_secret_encrypted", None):
        challenge = create_mfa_challenge_token(
            subject_type="ADMIN",
            subject_id=admin.id,
            email=admin.email,
        )
        db.commit()
        return {
            "mfa_required": True,
            "challenge_token": challenge,
            "email": admin.email,
        }

    admin.last_login = datetime.now(timezone.utc)
    token, sid = _issue_admin_session(db, admin, request=request, response=response)
    log_audit_event(
        db,
        action="ADMIN_LOGIN_SUCCESS",
        module="Auth",
        user_id=admin.id,
        user_name=admin.name,
        resource_id=sid,
        request=request,
        details={"portal": "admin"},
    )
    db.commit()
    db.refresh(admin)

    return {
        "access_token": token,
        "token_type": "bearer",
        "admin": _admin_payload(admin),
    }


@router.get("/admin/me")
def admin_me(current_admin: AdminUser = Depends(get_current_admin)) -> Dict[str, Any]:
    return _admin_payload(current_admin)


@router.post("/admin/change-password")
def admin_change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    current_admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if not verify_password(payload.current_password, current_admin.password_hash):
        log_audit_event(
            db,
            action="ADMIN_PASSWORD_CHANGE",
            module="Auth",
            user_id=current_admin.id,
            user_name=current_admin.name,
            status="FAILURE",
            request=request,
            details={"reason": "incorrect_current_password"},
            auto_commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect",
        )
    try:
        validate_password_strength(
            payload.new_password,
            min_len=12,
            require_complexity=True,
            current_password=payload.current_password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    current_admin.password_hash = hash_password(payload.new_password)
    revoke_subject_sessions(
        db,
        subject_type="ADMIN",
        subject_id=current_admin.id,
        bump_token_version=True,
    )
    token, sid = _issue_admin_session(db, current_admin, request=request, response=response)
    log_audit_event(
        db,
        action="ADMIN_PASSWORD_CHANGE",
        module="Auth",
        user_id=current_admin.id,
        user_name=current_admin.name,
        resource_id=sid,
        request=request,
    )
    db.commit()
    return {
        "success": True,
        "message": "Admin password updated successfully",
        "access_token": token,
        "token_type": "bearer",
    }


# ==========================================
# REFRESH ROTATION, LOGOUT, MFA & PASSWORD RESET
# ==========================================

def _extract_refresh_cookie_or_body(
    request: Request,
    cookie_name: str,
    payload: Optional[RefreshRequest],
) -> Tuple[str, bool]:
    cookie_tok = (request.cookies.get(cookie_name) or "").strip()
    if cookie_tok:
        _verify_cookie_csrf(request)
        return cookie_tok, True
    body_tok = (payload.refresh_token or "").strip() if payload else ""
    if body_tok:
        return body_tok, False
    return "", False


@router.post("/refresh")
def refresh_client_session(
    request: Request,
    response: Response,
    payload: Optional[RefreshRequest] = None,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    raw_refresh, from_cookie = _extract_refresh_cookie_or_body(request, _CLIENT_REFRESH_COOKIE, payload)
    meta = extract_client_meta(request)
    rotated = rotate_refresh_session(
        db,
        raw_refresh,
        ip_address=meta["ip_address"],
        user_agent=meta["user_agent"],
    )
    if not rotated:
        _clear_auth_cookies(response, subject_type="USER")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh session.")
    old_sess, new_sid, new_raw_refresh = rotated
    if old_sess.subject_type != "USER":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh session scope.")

    user = db.query(User).filter(User.id == old_sess.subject_id).first()
    if not user or (user.status or "ACTIVE").upper() != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account unavailable.")
    org = db.query(Organization).filter(Organization.id == user.organization_id).first()
    _assert_org_active(org)

    token = create_access_token(
        user_id=user.id,
        email=user.email,
        organization_id=user.organization_id,
        role=user.role or "ADMIN",
        must_change_password=bool(user.must_change_password),
        token_version=int(getattr(user, "token_version", 1) or 1),
        session_id=new_sid,
    )
    if from_cookie or True:
        _set_auth_cookies(response, subject_type="USER", raw_refresh=new_raw_refresh)
    db.commit()
    return {
        "access_token": token,
        "token_type": "bearer",
        "must_change_password": bool(user.must_change_password),
        "user": _user_payload(user, org, db),
    }


@router.post("/admin/refresh")
def refresh_admin_session(
    request: Request,
    response: Response,
    payload: Optional[RefreshRequest] = None,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    raw_refresh, _from_cookie = _extract_refresh_cookie_or_body(request, _ADMIN_REFRESH_COOKIE, payload)
    meta = extract_client_meta(request)
    rotated = rotate_refresh_session(
        db,
        raw_refresh,
        ip_address=meta["ip_address"],
        user_agent=meta["user_agent"],
    )
    if not rotated:
        _clear_auth_cookies(response, subject_type="ADMIN")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired administrator refresh session.")
    old_sess, new_sid, new_raw_refresh = rotated
    if old_sess.subject_type != "ADMIN":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid administrator refresh scope.")

    admin = db.query(AdminUser).filter(AdminUser.id == old_sess.subject_id).first()
    if not admin or (admin.status or "").upper() != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Administrator account unavailable.")

    token = create_admin_access_token(
        admin_id=admin.id,
        email=admin.email,
        role=admin.role or "ADMIN",
        token_version=int(getattr(admin, "token_version", 1) or 1),
        session_id=new_sid,
    )
    _set_auth_cookies(response, subject_type="ADMIN", raw_refresh=new_raw_refresh)
    db.commit()
    return {
        "access_token": token,
        "token_type": "bearer",
        "admin": _admin_payload(admin),
    }


@router.post("/logout")
def logout_client(
    request: Request,
    response: Response,
    credentials=Depends(_bearer),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    sid: Optional[str] = None
    subject_id: Optional[str] = None
    org_id: Optional[str] = None
    if credentials and credentials.credentials:
        try:
            pl = decode_access_token(credentials.credentials)
            subject_id = pl.get("sub")
            org_id = pl.get("organization_id")
            sid = pl.get("sid")
        except Exception:
            pass
    if subject_id:
        revoke_subject_sessions(
            db,
            subject_type="USER",
            subject_id=subject_id,
            session_id=sid,
            bump_token_version=(sid is None),
        )
        log_audit_event(
            db,
            action="LOGOUT",
            module="Auth",
            organization_id=org_id,
            user_id=subject_id,
            resource_id=sid,
            request=request,
        )
        db.commit()
    _clear_auth_cookies(response, subject_type="USER")
    return {"success": True, "message": "Signed out cleanly."}


@router.post("/admin/logout")
def logout_admin(
    request: Request,
    response: Response,
    credentials=Depends(_bearer),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    sid: Optional[str] = None
    admin_id: Optional[str] = None
    if credentials and credentials.credentials:
        try:
            pl = decode_access_token(credentials.credentials)
            if pl.get("type") == "admin_access":
                admin_id = pl.get("sub")
                sid = pl.get("sid")
        except Exception:
            pass
    if admin_id:
        revoke_subject_sessions(
            db,
            subject_type="ADMIN",
            subject_id=admin_id,
            session_id=sid,
            bump_token_version=(sid is None),
        )
        log_audit_event(
            db,
            action="ADMIN_LOGOUT",
            module="Auth",
            user_id=admin_id,
            resource_id=sid,
            request=request,
        )
        db.commit()
    _clear_auth_cookies(response, subject_type="ADMIN")
    return {"success": True, "message": "Administrator signed out cleanly."}


@router.post("/mfa/verify")
def verify_mfa_challenge(
    payload: MfaVerifyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _enforce_login_rate_and_lockout(request, "mfa", "challenge")
    try:
        ch = decode_access_token(payload.challenge_token)
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="MFA challenge expired or invalid.")
    if ch.get("type") != "mfa_challenge":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid MFA challenge token.")

    subject_type = ch.get("subject_type")
    subject_id = ch.get("sub")
    subject = (
        db.query(AdminUser).filter(AdminUser.id == subject_id).first()
        if subject_type == "ADMIN"
        else db.query(User).filter(User.id == subject_id).first()
    )
    if not subject or not bool(getattr(subject, "mfa_enabled", False)):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="MFA is not active for this account.")

    secret = decrypt_mfa_secret(getattr(subject, "mfa_secret_encrypted", None))
    valid = bool(secret and verify_totp_code(secret, payload.code))
    used_recovery = False
    if not valid:
        used_recovery = verify_and_consume_recovery_code(subject, payload.code)
        valid = used_recovery
    if not valid:
        log_audit_event(
            db,
            action="MFA_VERIFY",
            module="Auth",
            organization_id=getattr(subject, "organization_id", None),
            user_id=subject.id,
            user_name=subject.name,
            status="FAILURE",
            request=request,
            auto_commit=True,
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid MFA verification code.")

    subject.last_login = datetime.now(timezone.utc)
    if subject_type == "ADMIN":
        token, sid = _issue_admin_session(db, subject, request=request, response=response)
        log_audit_event(
            db,
            action="ADMIN_LOGIN_SUCCESS",
            module="Auth",
            user_id=subject.id,
            user_name=subject.name,
            resource_id=sid,
            request=request,
            details={"method": "recovery" if used_recovery else "totp"},
        )
        db.commit()
        return {"access_token": token, "token_type": "bearer", "admin": _admin_payload(subject)}

    org = db.query(Organization).filter(Organization.id == subject.organization_id).first()
    _assert_org_active(org)
    token, sid = _issue_client_session(db, subject, org, request=request, response=response)
    log_audit_event(
        db,
        action="LOGIN_SUCCESS",
        module="Auth",
        organization_id=subject.organization_id,
        user_id=subject.id,
        user_name=subject.name,
        resource_id=sid,
        request=request,
        details={"method": "recovery" if used_recovery else "totp"},
    )
    db.commit()
    return {
        "access_token": token,
        "token_type": "bearer",
        "must_change_password": bool(subject.must_change_password),
        "user": _user_payload(subject, org, db),
    }


def _begin_mfa_setup(db: Session, subject: Any, email: str) -> Dict[str, Any]:
    secret = generate_totp_secret()
    subject.mfa_secret_encrypted = encrypt_mfa_secret(secret)
    db.commit()
    return {
        "secret": secret,
        "otpauth_uri": build_totp_uri(secret, email),
        "mfa_enabled": bool(getattr(subject, "mfa_enabled", False)),
    }


def _enable_mfa_for_subject(db: Session, subject: Any, code: str, request: Request, org_id: Optional[str]) -> Dict[str, Any]:
    secret = decrypt_mfa_secret(getattr(subject, "mfa_secret_encrypted", None))
    if not secret or not verify_totp_code(secret, code):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid 6-digit authenticator code.")
    plain_codes, hashed_codes = generate_recovery_codes()
    subject.mfa_enabled = True
    subject.mfa_recovery_hashes = hashed_codes
    log_audit_event(
        db,
        action="MFA_ENABLED",
        module="Auth",
        organization_id=org_id,
        user_id=subject.id,
        user_name=subject.name,
        request=request,
    )
    db.commit()
    return {"success": True, "mfa_enabled": True, "recovery_codes": plain_codes}


def _disable_mfa_for_subject(db: Session, subject: Any, payload: MfaDisableRequest, request: Request, org_id: Optional[str]) -> Dict[str, Any]:
    if not verify_password(payload.current_password, subject.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Current password is incorrect.")
    secret = decrypt_mfa_secret(getattr(subject, "mfa_secret_encrypted", None))
    ok = bool(secret and verify_totp_code(secret, payload.code)) or verify_and_consume_recovery_code(subject, payload.code)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid MFA code or recovery code.")
    subject.mfa_enabled = False
    subject.mfa_secret_encrypted = None
    subject.mfa_recovery_hashes = None
    log_audit_event(
        db,
        action="MFA_DISABLED",
        module="Auth",
        organization_id=org_id,
        user_id=subject.id,
        user_name=subject.name,
        request=request,
    )
    db.commit()
    return {"success": True, "mfa_enabled": False}


@router.post("/mfa/setup")
def client_mfa_setup(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Dict[str, Any]:
    return _begin_mfa_setup(db, current_user, current_user.email)


@router.post("/mfa/enable")
def client_mfa_enable(
    payload: MfaCodeRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return _enable_mfa_for_subject(db, current_user, payload.code, request, current_user.organization_id)


@router.post("/mfa/disable")
def client_mfa_disable(
    payload: MfaDisableRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return _disable_mfa_for_subject(db, current_user, payload, request, current_user.organization_id)


@router.post("/admin/mfa/setup")
def admin_mfa_setup(current_admin: AdminUser = Depends(get_current_admin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    return _begin_mfa_setup(db, current_admin, current_admin.email)


@router.post("/admin/mfa/enable")
def admin_mfa_enable(
    payload: MfaCodeRequest,
    request: Request,
    current_admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return _enable_mfa_for_subject(db, current_admin, payload.code, request, None)


@router.post("/admin/mfa/disable")
def admin_mfa_disable(
    payload: MfaDisableRequest,
    request: Request,
    current_admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return _disable_mfa_for_subject(db, current_admin, payload, request, None)


@router.post("/forgot-password")
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    from app.services.email_service import send_password_reset_email

    ip = _client_ip(request)
    allowed, retry = check_rate_limit("forgot_pwd_ip", ip, limit=5, window_seconds=60)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many password reset requests. Please try again later.",
            headers={"Retry-After": str(retry)},
        )

    portal = (payload.portal or "client").strip().lower()
    email = payload.email.strip().lower()
    subject_type = "ADMIN" if portal == "admin" else "USER"
    subject = (
        db.query(AdminUser).filter(AdminUser.email.ilike(email), AdminUser.status == "ACTIVE").first()
        if subject_type == "ADMIN"
        else db.query(User).filter(User.email.ilike(email), User.status == "ACTIVE").first()
    )

    if subject is not None:
        raw_token = secrets.token_urlsafe(32)
        meta = extract_client_meta(request)
        row = PasswordResetToken(
            subject_type=subject_type,
            subject_id=subject.id,
            email=email,
            token_hash=hash_opaque_token(raw_token),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
            ip_address=meta["ip_address"],
        )
        db.add(row)
        log_audit_event(
            db,
            action="PASSWORD_RESET_REQUEST",
            module="Auth",
            organization_id=getattr(subject, "organization_id", None),
            user_id=subject.id,
            user_name=subject.name,
            resource_id=row.id,
            request=request,
        )
        db.commit()

        base_url = (
            settings.FRONTEND_ADMIN_URL
            if subject_type == "ADMIN"
            else settings.FRONTEND_CLIENT_URL
        ).rstrip("/")
        reset_path = "/admin/login" if subject_type == "ADMIN" else "/login"
        reset_url = f"{base_url}{reset_path}?reset_token={raw_token}"
        send_password_reset_email(
            to_email=subject.email,
            recipient_name=subject.name,
            reset_url=reset_url,
            expires_minutes=15,
        )

    return {
        "success": True,
        "message": "If an active account exists for that email, password reset instructions have been sent.",
    }


@router.post("/reset-password")
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    tok_hash = hash_opaque_token(payload.token.strip())
    rec = db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == tok_hash).first()
    if not rec or rec.used_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset link is invalid or has already been used.")
    exp = rec.expires_at
    if exp is not None:
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= datetime.now(timezone.utc):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset link has expired. Please request a new one.")

    is_admin = rec.subject_type == "ADMIN"
    try:
        validate_password_strength(
            payload.new_password,
            min_len=12 if is_admin else 8,
            require_complexity=is_admin,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    subject = (
        db.query(AdminUser).filter(AdminUser.id == rec.subject_id).first()
        if is_admin
        else db.query(User).filter(User.id == rec.subject_id).first()
    )
    if not subject or (subject.status or "ACTIVE").upper() != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Account is not active.")

    subject.password_hash = hash_password(payload.new_password)
    if hasattr(subject, "must_change_password"):
        subject.must_change_password = False
    if hasattr(subject, "password_changed_at"):
        subject.password_changed_at = datetime.now(timezone.utc)
    rec.used_at = datetime.now(timezone.utc)

    revoke_subject_sessions(
        db,
        subject_type=rec.subject_type,
        subject_id=subject.id,
        bump_token_version=True,
    )
    _clear_login_failures("admin" if is_admin else "client", subject.email.lower())
    log_audit_event(
        db,
        action="PASSWORD_RESET_COMPLETE",
        module="Auth",
        organization_id=getattr(subject, "organization_id", None),
        user_id=subject.id,
        user_name=subject.name,
        resource_id=rec.id,
        request=request,
    )
    db.commit()
    return {"success": True, "message": "Password reset successfully. Please sign in with your new password."}
