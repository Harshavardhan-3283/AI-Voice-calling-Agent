"""Client and admin portal authentication endpoints."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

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

router = APIRouter(tags=["Auth"])


class LoginRequest(BaseModel):
    email: str = Field(min_length=3)
    password: str = Field(min_length=1)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v, required=True) or ""


class SignupRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    business_name: Optional[str] = None
    plan: Optional[str] = "growth"  # starter | growth | business
    price: Optional[str] = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v, required=True) or ""

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return require_non_empty(v, "Name")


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
    }
    if db is not None and org is not None:
        from app.services.plan_quota_service import is_subscription_org, quota_snapshot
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

    if not user or not verify_password(payload.password, user.password_hash):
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


@router.post("/signup")
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    email = payload.email.strip().lower()
    existing_user = db.query(User).filter(User.email.ilike(email)).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists. Please sign in instead.",
        )

    now = datetime.now(timezone.utc)
    org_count = db.query(Organization).count()
    client_id = f"CLI-{100 + org_count + 1}"
    display_name = (payload.business_name or payload.name or "My Business").strip()
    slug_base = display_name.lower().replace(" ", "-").replace(".", "")
    slug = f"{slug_base[:30]}-{uuid.uuid4().hex[:4]}"

    # Landing subscription plans → stamp plan + quota; permissions unlock only after admin approve
    from app.services.plan_quota_service import apply_subscription_plan
    from app.services.subscription_plans import (
        get_plan,
        resolve_plan_key,
        trusted_price_label,
    )
    from app.services.platform_permissions import normalize_platform_permissions

    plan_tier = resolve_plan_key(payload.plan or "growth")
    plan = get_plan(plan_tier)
    trusted_amount = trusted_price_label(plan_tier)  # never trust client-submitted price
    included = int(plan["included_minutes"])
    concurrency = int(plan.get("max_bulk_calling") or 0) or None

    new_org = Organization(
        id=client_id,
        name=display_name,
        slug=slug,
        api_key=f"kn_live_{uuid.uuid4().hex}",
        industry="General Business",
        plan_tier=plan_tier,
        monthly_budget_inr=0.0,
        daily_call_quota=included,
        concurrency_limit=concurrency,
        billing_status="ACTIVE",
        status="ACTIVE",
        is_access_approved=False,  # Restricted until admin approves enquiry
        subscription_status="PENDING_APPROVAL",
        contact_name=payload.name.strip(),
        contact_email=email,
        # Deny-all until approval applies plan entitlements
        platform_permissions=normalize_platform_permissions(None),
        created_at=now,
    )
    apply_subscription_plan(new_org, plan_tier)
    db.add(new_org)

    new_user = User(
        id=f"usr_{int(time.time())}_{uuid.uuid4().hex[:4]}",
        organization_id=client_id,
        name=payload.name.strip(),
        email=email,
        role="ADMIN",
        password_hash=hash_password(payload.password),
        must_change_password=False,
        created_at=now,
    )
    db.add(new_user)

    # Automatically provision default project & agent config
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
    }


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
