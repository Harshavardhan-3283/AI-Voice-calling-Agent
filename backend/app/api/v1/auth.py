"""Client and admin portal authentication endpoints."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

import logging
import time
import uuid

from app.core.database import get_db
from app.core.deps import get_current_admin, get_current_user
from app.core.validation import normalize_email, require_non_empty
from app.models.models import AdminUser, AgentConfig, Organization, Project, User
from app.services.auth_service import (
    create_access_token,
    create_admin_access_token,
    hash_password,
    verify_password,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Auth"])


class LoginRequest(BaseModel):
    email: str = Field(min_length=3)
    password: str = Field(min_length=1)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v, required=True) or ""


def _normalize_account_type(v: Optional[str]) -> str:
    """Signup UI: Business | Individual → COMPANY | INDIVIDUAL (matches enquiry API)."""
    raw = (v or "COMPANY").strip().upper()
    if raw in ("INDIVIDUAL", "PERSONAL", "INDIV"):
        return "INDIVIDUAL"
    return "COMPANY"


class SignupRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    name: Optional[str] = None  # optional — derived from email when omitted
    business_name: Optional[str] = None
    account_type: Optional[str] = "COMPANY"
    plan: Optional[str] = "growth"  # starter | growth | business
    price: Optional[str] = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v, required=True) or ""

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not str(v).strip():
            return None
        return require_non_empty(v, "Name")

    @field_validator("account_type")
    @classmethod
    def validate_account_type(cls, v: Optional[str]) -> str:
        return _normalize_account_type(v)


class GoogleExchangeRequest(BaseModel):
    ticket: str = Field(min_length=16, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=128)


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


def _user_payload(user: User, org: Optional[Organization] = None, db: Optional[Session] = None) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "organization_id": user.organization_id,
        "organization_name": org.name if org else None,
        "must_change_password": bool(user.must_change_password),
        "avatar_url": user.avatar_url,
        "phone": user.phone or "",
        "status": (user.status or "ACTIVE").upper(),
        "google_linked": bool((getattr(user, "google_sub", None) or "").strip()),
        "is_access_approved": _org_access_approved(org),
        "subscription_status": getattr(org, "subscription_status", "ACTIVE") if org else "ACTIVE",
        "plan_tier": getattr(org, "plan_tier", "GROWTH") if org else "GROWTH",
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
        from app.services.plan_quota_service import (
            ensure_subscription_calling_window,
            is_subscription_org,
            quota_snapshot,
        )
        from app.services.platform_permissions import normalize_platform_permissions
        from app.services.subscription_plans import apply_plan_entitlements, get_plan, resolve_plan_key

        # Landing-page subscription orgs: keep platform_permissions aligned to plan catalog
        if is_subscription_org(org) and _org_access_approved(org):
            plan_key = resolve_plan_key(org.plan_tier)
            plan = get_plan(plan_key)
            current = getattr(org, "platform_permissions", None) or {}
            needs_sync = (
                not isinstance(current, dict)
                or current.get("subscription_plan_id") != plan["id"]
                or bool(current.get("sub_users_enabled")) != bool(plan.get("sub_users_enabled"))
                or bool(current.get("whatsapp_integration")) != bool(plan.get("whatsapp_integration"))
                or bool(current.get("website_integrations")) != bool(plan.get("website_integrations"))
            )
            if needs_sync:
                apply_plan_entitlements(org, plan_key)
                try:
                    db.add(org)
                    db.commit()
                    db.refresh(org)
                except Exception:
                    db.rollback()
            # Ensure 30-day calling window exists for approved subscription tenants
            ensure_subscription_calling_window(db, org)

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
        payload.update({
            "is_super_admin": is_super_admin(user),
            "client_role_id": user.client_role_id,
            "client_role_name": role.name if role else ("Super Admin" if is_super_admin(user) else None),
            "permissions": resolve_permissions(db, user),
        })
    return payload


@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user:
        # Case-insensitive fallback for legacy seed emails
        user = db.query(User).filter(User.email.ilike(email)).first()

    if not user:
        # Common mix-up: Super Admin credentials belong on :3001, not the client portal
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
                    "Client Portal needs a client user created via Master Creations or signup."
                ),
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.password_hash:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This account uses Google sign-in. Use Continue with Google.",
        )

    if not verify_password(payload.password, user.password_hash):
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
    # Deactivated clients may still sign in to view historical records;
    # new outbound calls are blocked elsewhere.

    user.last_login = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)

    token = create_access_token(
        user_id=user.id,
        email=user.email,
        organization_id=user.organization_id,
        role=user.role or "ADMIN",
        must_change_password=bool(user.must_change_password),
    )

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
) -> Dict[str, Any]:
    org = db.query(Organization).filter(Organization.id == user.organization_id).first()
    token = create_access_token(
        user_id=user.id,
        email=user.email,
        organization_id=user.organization_id,
        role=user.role or "ADMIN",
        must_change_password=bool(user.must_change_password),
    )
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
    name = (identity.get("name") or "").strip() or (email.split("@")[0] if email else "Google User")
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

    mode_n = (mode or "signup").strip().lower()
    if mode_n not in ("signup", "login", "link"):
        mode_n = "signup"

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

    if mode_n == "login":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No account found for this Google email. Create an account first.",
        )

    # New client signup — role is always client org ADMIN (not platform AdminUser)
    result = _provision_subscription_account(
        db,
        name=name,
        email=email,
        password_hash=None,
        business_name=None,
        account_type="COMPANY",
        plan=plan,
        avatar_url=picture,
        google_sub=sub,
        google_issuer=issuer,
    )
    result["created"] = True
    result["message"] = (
        "Account created with Google. Submit your subscription access request to continue."
    )
    return result


def _provision_subscription_account(
    db: Session,
    *,
    name: str,
    email: str,
    password_hash: Optional[str],
    business_name: Optional[str],
    account_type: str,
    plan: Optional[str],
    avatar_url: Optional[str] = None,
    google_sub: Optional[str] = None,
    google_issuer: Optional[str] = None,
) -> Dict[str, Any]:
    """Create org + admin user + default project for a landing-page signup."""
    from app.services.plan_quota_service import apply_subscription_plan
    from app.services.subscription_plans import (
        get_plan,
        resolve_plan_key,
        trusted_price_label,
    )
    from app.services.platform_permissions import normalize_platform_permissions

    now = datetime.now(timezone.utc)
    org_count = db.query(Organization).count()
    client_id = f"CLI-{100 + org_count + 1}"
    acc = _normalize_account_type(account_type)
    contact = (name or "").strip() or "Account Owner"
    if acc == "INDIVIDUAL":
        display_name = contact
    else:
        display_name = (business_name or contact or "My Business").strip()
    slug_base = display_name.lower().replace(" ", "-").replace(".", "")
    slug = f"{slug_base[:30]}-{uuid.uuid4().hex[:4]}"

    plan_tier = resolve_plan_key(plan or "growth")
    plan_meta = get_plan(plan_tier)
    trusted_amount = trusted_price_label(plan_tier)
    included = int(plan_meta["included_minutes"])
    concurrency = int(plan_meta.get("max_bulk_calling") or 0) or None

    new_org = Organization(
        id=client_id,
        name=display_name,
        slug=slug,
        api_key=f"kn_live_{uuid.uuid4().hex}",
        industry="Individual" if acc == "INDIVIDUAL" else "General Business",
        plan_tier=plan_tier,
        monthly_budget_inr=0.0,
        daily_call_quota=included,
        concurrency_limit=concurrency,
        billing_status="ACTIVE",
        status="ACTIVE",
        is_access_approved=False,
        subscription_status="PENDING_APPROVAL",
        contact_name=contact,
        contact_email=email,
        platform_permissions=normalize_platform_permissions(None),
        created_at=now,
    )
    apply_subscription_plan(new_org, plan_tier)
    db.add(new_org)

    new_user = User(
        id=f"usr_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=client_id,
        name=contact,
        email=email,
        role="ADMIN",  # client Super Admin of *this* org only — never platform AdminUser
        password_hash=password_hash,
        must_change_password=False,
        avatar_url=avatar_url,
        google_sub=(google_sub or None),
        google_issuer=(google_issuer or None) if google_sub else None,
        created_at=now,
    )
    db.add(new_user)

    default_project = Project(
        id=f"prj_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=client_id,
        name=f"{display_name} Workspace",
        code=f"PRJ-{org_count + 1}",
        description="Main AI calling workspace",
        is_default=True,
        status="ACTIVE",
        color="#059669",
        training_profile={"collect_fields": []},
        created_at=now,
    )
    db.add(default_project)

    default_agent = AgentConfig(
        id=f"agt_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=client_id,
        project_id=default_project.id,
        name="AI Calling Assistant",
        language="English",
        system_instructions=f"You are the AI Calling Assistant for {display_name}.",
    )
    db.add(default_agent)

    db.commit()
    db.refresh(new_org)
    db.refresh(new_user)

    token = create_access_token(
        user_id=new_user.id,
        email=new_user.email,
        organization_id=new_org.id,
        role="ADMIN",
        must_change_password=False,
    )

    return {
        "success": True,
        "message": "Account created successfully. Submit your subscription access request to continue.",
        "access_token": token,
        "token_type": "bearer",
        "must_change_password": False,
        "user": _user_payload(new_user, new_org, db),
        "selected_plan": plan_tier,
        "subscription_amount": trusted_amount,
        "account_type": acc,
    }


@router.post("/signup")
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    email = payload.email.strip().lower()
    existing_user = db.query(User).filter(User.email.ilike(email)).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists. Please sign in instead.",
        )

    derived_name = (payload.name or "").strip() or email.split("@")[0].replace(".", " ").replace("_", " ").strip()
    if not derived_name:
        derived_name = "Account Owner"
    return _provision_subscription_account(
        db,
        name=derived_name,
        email=email,
        password_hash=hash_password(payload.password),
        business_name=(payload.business_name or "").strip() or None,
        account_type=payload.account_type or "COMPANY",
        plan=payload.plan,
    )


@router.get("/google/start")
def google_oauth_start(
    mode: str = Query("signup"),
    plan: Optional[str] = Query(None),
    return_to: Optional[str] = Query(None),
) -> RedirectResponse:
    """Begin Google OAuth 2.0 authorization-code flow (CSRF-protected state)."""
    from app.services import google_oauth_service as goog

    mode_n = (mode or "signup").strip().lower()
    if mode_n not in ("signup", "login"):
        # Linking must use authenticated /google/link/start
        mode_n = "signup"
    dest = (return_to or "").strip() or goog.default_return_to(mode_n)
    if not goog.is_safe_client_return_url(dest):
        dest = goog.default_return_to(mode_n)
    state = goog.create_oauth_state(mode=mode_n, plan=plan, return_to=dest)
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
        mode = state_data.get("mode") or "signup"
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
    created = bool(entry.get("created"))
    return _session_payload_for_user(
        db,
        user,
        created=created,
        message=(
            "Account created with Google. Submit your subscription access request to continue."
            if created
            else "Signed in with Google."
        ),
    )


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )

    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from the one-time password",
        )

    if len(payload.new_password.strip()) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be at least 8 characters",
        )

    current_user.password_hash = hash_password(payload.new_password)
    current_user.must_change_password = False
    current_user.password_changed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(current_user)

    org = db.query(Organization).filter(Organization.id == current_user.organization_id).first()
    token = create_access_token(
        user_id=current_user.id,
        email=current_user.email,
        organization_id=current_user.organization_id,
        role=current_user.role or "ADMIN",
        must_change_password=False,
    )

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
        "portal": "admin",
    }


@router.post("/admin/login")
def admin_login(payload: LoginRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    from app.services.admin_bootstrap import (
        ensure_admin_passwords,
        primary_admin_email,
        resolve_primary_admin_password,
    )

    email = payload.email.strip().lower()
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

    if not admin or not verify_password(pwd, admin.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin email or password",
        )
    if (admin.status or "").upper() != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin account is deactivated",
        )

    admin.last_login = datetime.now(timezone.utc)
    db.commit()
    db.refresh(admin)

    token = create_admin_access_token(
        admin_id=admin.id,
        email=admin.email,
        role=admin.role or "ADMIN",
    )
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
    current_admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if not verify_password(payload.current_password, current_admin.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect",
        )
    current_admin.password_hash = hash_password(payload.new_password)
    db.commit()
    return {
        "success": True,
        "message": "Admin password updated successfully",
    }
