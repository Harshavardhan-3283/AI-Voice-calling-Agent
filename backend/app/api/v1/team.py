"""Client-portal team management: roles + sub-admin users (own org only)."""
from __future__ import annotations

import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_client_org_id
from app.core.validation import normalize_email, normalize_phone, require_non_empty
from app.models.models import ClientRole, Organization, Project, User
from app.services.auth_service import hash_password
from app.services.team_service import (
    PAGE_CATALOG,
    can_manage_team,
    ensure_system_role,
    is_super_admin,
    sanitize_permissions,
    serialize_project_option,
    serialize_role,
    serialize_user,
)

router = APIRouter(tags=["Client Team"])


class PermissionsPayload(BaseModel):
    pages: dict = {}
    projects: Any = "ALL"  # "ALL" | list of project ids
    project_permissions: Optional[dict] = None


class RolePayload(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: Optional[str] = ""
    permissions: PermissionsPayload = PermissionsPayload()


class UserCreatePayload(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    email: str = Field(min_length=3, max_length=255)
    phone: Optional[str] = ""
    password: Optional[str] = None
    client_role_id: str = Field(min_length=1)
    permissions: Optional[PermissionsPayload] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return require_non_empty(v, "Name")

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v, required=True) or ""

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not str(v).strip():
            return ""
        return normalize_phone(str(v), required=True) or ""


class UserUpdatePayload(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    client_role_id: Optional[str] = None
    status: Optional[str] = None  # ACTIVE | INACTIVE
    permissions: Optional[PermissionsPayload] = None  # per-user "Edit Permissions" override
    clear_permission_overrides: bool = False

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not str(v).strip():
            return v
        return normalize_phone(str(v), required=True)


def _require_manager(db: Session, user: User) -> None:
    if not can_manage_team(db, user):
        raise HTTPException(status_code=403, detail="Only the client Super Admin (or a user with Manage Users & Roles permission) can manage users and roles")


def _org_projects(db: Session, org_id: str) -> List[Project]:
    return (
        db.query(Project)
        .filter(Project.organization_id == org_id, Project.status != "ARCHIVED")
        .order_by(Project.is_default.desc(), Project.created_at.asc())
        .all()
    )


def _permissions_for_write(db: Session, org_id: str, payload: PermissionsPayload) -> dict:
    valid_ids = {p.id for p in _org_projects(db, org_id)}
    return sanitize_permissions(payload.model_dump(), valid_project_ids=valid_ids)


@router.get("/overview")
def team_overview(
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    _require_manager(db, current_user)
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if org:
        from app.services.platform_permissions import assert_sub_users_enabled

        assert_sub_users_enabled(org)
    ensure_system_role(db, org_id)
    from app.services.project_service import ensure_default_project

    ensure_default_project(db, org_id)
    roles = (
        db.query(ClientRole)
        .filter(ClientRole.organization_id == org_id)
        .order_by(ClientRole.is_system.desc(), ClientRole.created_at.asc())
        .all()
    )
    users = (
        db.query(User)
        .filter(User.organization_id == org_id)
        .order_by(User.created_at.asc())
        .all()
    )
    return {
        "organization_id": org_id,
        "me": serialize_user(db, current_user),
        "permission_catalog": PAGE_CATALOG,
        "projects": [serialize_project_option(p) for p in _org_projects(db, org_id)],
        "roles": [serialize_role(db, r) for r in roles],
        "users": [serialize_user(db, u) for u in users],
    }


# ── Roles ────────────────────────────────────────────────────────────────

@router.post("/roles")
def create_role(
    payload: RolePayload,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    _require_manager(db, current_user)
    from app.services.platform_permissions import assert_can_create_role

    org = db.query(Organization).filter(Organization.id == org_id).first()
    if org:
        assert_can_create_role(db, org)

    name = payload.name.strip()
    dup = (
        db.query(ClientRole)
        .filter(ClientRole.organization_id == org_id, ClientRole.name.ilike(name))
        .first()
    )
    if dup:
        raise HTTPException(status_code=409, detail=f"A role named '{name}' already exists")
    role = ClientRole(
        id=f"crole_{int(time.time())}_{uuid.uuid4().hex[:6]}",
        organization_id=org_id,
        name=name,
        description=(payload.description or "").strip(),
        permissions=_permissions_for_write(db, org_id, payload.permissions),
        is_system=False,
    )
    db.add(role)
    db.commit()
    db.refresh(role)
    return {"success": True, "role": serialize_role(db, role)}


@router.patch("/roles/{role_id}")
def update_role(
    role_id: str,
    payload: RolePayload,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    _require_manager(db, current_user)
    role = db.query(ClientRole).filter(ClientRole.id == role_id, ClientRole.organization_id == org_id).first()
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")
    if role.is_system:
        raise HTTPException(status_code=400, detail="System roles are locked (Super Admin always has full access)")
    name = payload.name.strip()
    dup = (
        db.query(ClientRole)
        .filter(ClientRole.organization_id == org_id, ClientRole.name.ilike(name), ClientRole.id != role.id)
        .first()
    )
    if dup:
        raise HTTPException(status_code=409, detail=f"A role named '{name}' already exists")
    role.name = name
    role.description = (payload.description or "").strip()
    role.permissions = _permissions_for_write(db, org_id, payload.permissions)
    role.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(role)
    return {"success": True, "role": serialize_role(db, role)}


@router.delete("/roles/{role_id}")
def delete_role(
    role_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    _require_manager(db, current_user)
    role = db.query(ClientRole).filter(ClientRole.id == role_id, ClientRole.organization_id == org_id).first()
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")
    if role.is_system:
        raise HTTPException(status_code=400, detail="System roles are locked and cannot be deleted")
    assigned = db.query(User).filter(User.organization_id == org_id, User.client_role_id == role.id).count()
    if assigned:
        raise HTTPException(status_code=400, detail=f"{assigned} user(s) still use this role — reassign them first")
    db.delete(role)
    db.commit()
    return {"success": True, "message": "Role deleted"}


# ── Users (sub-admins) ───────────────────────────────────────────────────

@router.post("/users")
def create_user(
    payload: UserCreatePayload,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    _require_manager(db, current_user)
    from app.services.platform_permissions import assert_can_create_user

    org = db.query(Organization).filter(Organization.id == org_id).first()
    if org:
        assert_can_create_user(db, org)

    email = payload.email.strip().lower()
    if db.query(User).filter(User.email.ilike(email)).first():
        raise HTTPException(status_code=409, detail="A user with this email already exists")
    role = db.query(ClientRole).filter(ClientRole.id == payload.client_role_id, ClientRole.organization_id == org_id).first()
    if not role:
        raise HTTPException(status_code=404, detail="Selected role not found — create the role first")
    if role.is_system:
        raise HTTPException(status_code=400, detail="Super Admin role cannot be assigned — choose a custom role for sub-admins")
    temp_password = (payload.password or "").strip()
    generated = False
    if len(temp_password) < 8:
        temp_password = f"Temp@{secrets.token_hex(4)}"
        generated = True
    permission_overrides = None
    if payload.permissions is not None:
        permission_overrides = _permissions_for_write(db, org_id, payload.permissions)
    user = User(
        id=f"usr_{int(time.time())}_{uuid.uuid4().hex[:6]}",
        organization_id=org_id,
        name=payload.name.strip(),
        email=email,
        phone=(payload.phone or "").strip() or None,
        role="SUB_ADMIN",
        status="ACTIVE",
        client_role_id=role.id,
        permission_overrides=permission_overrides,
        password_hash=hash_password(temp_password),
        must_change_password=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    org = db.query(Organization).filter(Organization.id == org_id).first()
    org_name = org.name if org else settings.PROJECT_NAME

    from app.core.config import settings
    from app.services.email_service import send_user_onboarding_email

    login_url = f"{settings.FRONTEND_CLIENT_URL}/login" if settings.FRONTEND_CLIENT_URL else "http://localhost:3002/login"
    email_sent = False
    email_detail = "Email skipped"
    if not settings.SKIP_ONBOARDING_EMAIL:
        email_sent, email_detail = send_user_onboarding_email(
            to_email=user.email,
            user_name=user.name,
            organization_name=org_name,
            role_name=role.name,
            temp_password=temp_password,
            login_url=login_url,
        )
    else:
        email_detail = "Onboarding email disabled via SKIP_ONBOARDING_EMAIL setting."

    msg = (
        f"Sub-admin created. Credentials email sent to {user.email}."
        if email_sent
        else "Sub-admin created. Share the temporary password — they must change it on first login."
    )

    return {
        "success": True,
        "message": msg,
        "temp_password": temp_password if generated else None,
        "email_sent": email_sent,
        "email_detail": email_detail,
        "user": serialize_user(db, user),
    }


@router.patch("/users/{user_id}")
def update_user(
    user_id: str,
    payload: UserUpdatePayload,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    _require_manager(db, current_user)
    user = db.query(User).filter(User.id == user_id, User.organization_id == org_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    target_is_super = is_super_admin(user)
    if payload.name is not None and payload.name.strip():
        user.name = payload.name.strip()
    if payload.phone is not None:
        user.phone = payload.phone.strip() or None
    if payload.status is not None:
        if target_is_super:
            raise HTTPException(status_code=400, detail="The Super Admin account cannot be deactivated")
        status = payload.status.strip().upper()
        if status not in ("ACTIVE", "INACTIVE"):
            raise HTTPException(status_code=400, detail="Status must be ACTIVE or INACTIVE")
        user.status = status
    if payload.client_role_id is not None and not target_is_super:
        role = db.query(ClientRole).filter(ClientRole.id == payload.client_role_id, ClientRole.organization_id == org_id).first()
        if not role:
            raise HTTPException(status_code=404, detail="Selected role not found")
        if role.is_system:
            raise HTTPException(status_code=400, detail="Super Admin role cannot be assigned to sub-admins")
        user.client_role_id = role.id
    if payload.clear_permission_overrides:
        user.permission_overrides = None
    elif payload.permissions is not None:
        if target_is_super:
            raise HTTPException(status_code=400, detail="Super Admin always has full access — permissions cannot be restricted")
        user.permission_overrides = _permissions_for_write(db, org_id, payload.permissions)
    db.commit()
    db.refresh(user)
    return {"success": True, "user": serialize_user(db, user)}


@router.delete("/users/{user_id}")
def deactivate_user(
    user_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    _require_manager(db, current_user)
    user = db.query(User).filter(User.id == user_id, User.organization_id == org_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if is_super_admin(user):
        raise HTTPException(status_code=400, detail="The Super Admin account cannot be deactivated")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account")
    user.status = "INACTIVE"
    db.commit()
    return {"success": True, "message": "User deactivated"}
