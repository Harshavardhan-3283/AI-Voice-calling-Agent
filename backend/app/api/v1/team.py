"""Client-portal team management: roles + sub-admin users (own org only)."""
from __future__ import annotations

import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.websocket import notify_ws_revocation
from app.core.database import get_db
from app.core.deps import get_current_user, require_client_org_id
from app.core.validation import normalize_email, normalize_phone, require_non_empty
from app.models.models import ClientRole, Organization, Project, User
from app.services.audit_service import log_audit_event
from app.services.auth_service import hash_password, revoke_subject_sessions
from app.services.team_service import (
    PAGE_CATALOG,
    allowed_project_ids,
    can_manage_team,
    ensure_system_role,
    is_super_admin,
    page_allowed_for_project,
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


def _assert_org_active(db: Session, org_id: str) -> Optional[Organization]:
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if org is not None and (org.status or "ACTIVE").upper() != "ACTIVE":
        raise HTTPException(status_code=403, detail="User organization is deactivated. Contact your platform administrator.")
    return org


def _org_projects(db: Session, org_id: str) -> List[Project]:
    return (
        db.query(Project)
        .filter(Project.organization_id == org_id, Project.status != "ARCHIVED")
        .order_by(Project.is_default.desc(), Project.created_at.asc())
        .all()
    )


def _caller_projects(db: Session, org_id: str, current_user: User) -> List[Project]:
    all_projects = _org_projects(db, org_id)
    allowed = allowed_project_ids(db, current_user)
    if allowed is None:
        return all_projects
    allowed_set = set(allowed)
    return [p for p in all_projects if p.id in allowed_set]


def _assert_permissions_within_caller_scope(db: Session, current_user: User, perms: Any) -> None:
    if is_super_admin(current_user) or not isinstance(perms, dict):
        return
    allowed = allowed_project_ids(db, current_user)
    if allowed is not None:
        allowed_set = set(allowed)
        raw_projects = perms.get("projects", "ALL")
        if raw_projects == "ALL":
            raise HTTPException(
                status_code=403,
                detail="You can only grant access to projects assigned to your account.",
            )
        if isinstance(raw_projects, list) and any(str(pid) not in allowed_set for pid in raw_projects):
            raise HTTPException(
                status_code=403,
                detail="You cannot assign projects outside your workspace access.",
            )
        raw_proj_perms = perms.get("project_permissions") or {}
        if isinstance(raw_proj_perms, dict) and any(str(pid) not in allowed_set for pid in raw_proj_perms.keys()):
            raise HTTPException(
                status_code=403,
                detail="You cannot configure permissions for unassigned projects.",
            )

    normalized = sanitize_permissions(perms)
    for page_id, enabled in (normalized.get("pages") or {}).items():
        if enabled and not page_allowed_for_project(db, current_user, str(page_id), None):
            raise HTTPException(
                status_code=403,
                detail="You cannot grant permissions that your account does not hold.",
            )
    for pid, pmap in (normalized.get("project_permissions") or {}).items():
        if not isinstance(pmap, dict):
            continue
        for page_id, enabled in pmap.items():
            if enabled and not page_allowed_for_project(db, current_user, str(page_id), str(pid)):
                raise HTTPException(
                    status_code=403,
                    detail="You cannot grant project permissions that your account does not hold.",
                )


def _permissions_for_write(
    db: Session,
    org_id: str,
    payload: PermissionsPayload,
    current_user: Optional[User] = None,
) -> dict:
    valid_ids = {p.id for p in _org_projects(db, org_id)}
    if current_user is not None:
        _assert_permissions_within_caller_scope(db, current_user, payload.model_dump())
        allowed = allowed_project_ids(db, current_user)
        if allowed is not None:
            valid_ids &= set(allowed)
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
    allowed = allowed_project_ids(db, current_user)
    if allowed is not None:
        allowed_set = set(allowed)
        scoped_roles = []
        for r in roles:
            if r.is_system:
                scoped_roles.append(r)
                continue
            r_perms = sanitize_permissions(r.permissions)
            r_projs = r_perms.get("projects", "ALL")
            if r_projs != "ALL" and isinstance(r_projs, list) and set(r_projs).issubset(allowed_set):
                scoped_roles.append(r)
        roles = scoped_roles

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
        "projects": [serialize_project_option(p) for p in _caller_projects(db, org_id, current_user)],
        "roles": [serialize_role(db, r) for r in roles],
        "users": [serialize_user(db, u) for u in users],
    }


# ── Roles ────────────────────────────────────────────────────────────────

@router.post("/roles")
def create_role(
    payload: RolePayload,
    request: Request,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    _require_manager(db, current_user)
    from app.services.platform_permissions import assert_can_create_role

    org = _assert_org_active(db, org_id)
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
        permissions=_permissions_for_write(db, org_id, payload.permissions, current_user=current_user),
        is_system=False,
    )
    db.add(role)
    log_audit_event(
        db,
        action="Role Created",
        module="Team",
        organization_id=org_id,
        user_id=current_user.id,
        user_name=current_user.name,
        resource_id=role.id,
        request=request,
        new_value=role.name,
        auto_commit=False,
    )
    db.commit()
    db.refresh(role)
    return {"success": True, "role": serialize_role(db, role)}


@router.patch("/roles/{role_id}")
def update_role(
    role_id: str,
    payload: RolePayload,
    request: Request,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    _require_manager(db, current_user)
    _assert_org_active(db, org_id)
    role = db.query(ClientRole).filter(ClientRole.id == role_id, ClientRole.organization_id == org_id).first()
    if not role:
        raise HTTPException(status_code=404, detail="Role not found.")
    if role.is_system:
        raise HTTPException(status_code=400, detail="System roles are locked. Super Admin always has full access.")
    db_perms = sanitize_permissions(role.permissions)
    _assert_permissions_within_caller_scope(db, current_user, db_perms)
    name = payload.name.strip()
    dup = (
        db.query(ClientRole)
        .filter(ClientRole.organization_id == org_id, ClientRole.name.ilike(name), ClientRole.id != role.id)
        .first()
    )
    if dup:
        raise HTTPException(status_code=409, detail=f"A role named '{name}' already exists.")
    prev_name = role.name
    role.name = name
    role.description = (payload.description or "").strip()
    role.permissions = _permissions_for_write(db, org_id, payload.permissions, current_user=current_user)
    role.updated_at = datetime.now(timezone.utc)
    log_audit_event(
        db,
        action="Role Updated",
        module="Team",
        organization_id=org_id,
        user_id=current_user.id,
        user_name=current_user.name,
        resource_id=role.id,
        request=request,
        previous_value=prev_name,
        new_value=role.name,
        auto_commit=False,
    )
    assigned_user_ids = [
        row[0]
        for row in db.query(User.id).filter(User.organization_id == org_id, User.client_role_id == role.id).all()
    ]
    db.commit()
    db.refresh(role)
    for uid in assigned_user_ids:
        notify_ws_revocation(subject_id=uid, reason="Role permissions updated")
    return {"success": True, "role": serialize_role(db, role)}


@router.delete("/roles/{role_id}")
def delete_role(
    role_id: str,
    request: Request,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    _require_manager(db, current_user)
    _assert_org_active(db, org_id)
    role = db.query(ClientRole).filter(ClientRole.id == role_id, ClientRole.organization_id == org_id).first()
    if not role:
        raise HTTPException(status_code=404, detail="Role not found.")
    if role.is_system:
        raise HTTPException(status_code=400, detail="System roles are locked and cannot be deleted.")
    assigned = db.query(User).filter(User.organization_id == org_id, User.client_role_id == role.id).count()
    if assigned:
        raise HTTPException(
            status_code=400,
            detail=f"{assigned} user(s) are still assigned to this role. Please reassign them before deleting.",
        )
    role_name = role.name
    db.delete(role)
    log_audit_event(
        db,
        action="Role Deleted",
        module="Team",
        organization_id=org_id,
        user_id=current_user.id,
        user_name=current_user.name,
        resource_id=role_id,
        request=request,
        previous_value=role_name,
        auto_commit=False,
    )
    db.commit()
    return {"success": True, "message": "Role deleted"}


# ── Users (sub-admins) ───────────────────────────────────────────────────

@router.post("/users")
def create_user(
    payload: UserCreatePayload,
    request: Request,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    _require_manager(db, current_user)
    from app.services.platform_permissions import assert_can_create_user

    org = _assert_org_active(db, org_id)
    if org:
        assert_can_create_user(db, org)

    from app.services.account_guards import assert_unique_client_email

    email = assert_unique_client_email(db, payload.email.strip().lower())
    role = db.query(ClientRole).filter(ClientRole.id == payload.client_role_id, ClientRole.organization_id == org_id).first()
    if not role:
        raise HTTPException(status_code=404, detail="The selected role was not found. Please create the role first.")
    if role.is_system:
        raise HTTPException(
            status_code=400,
            detail="The Super Admin role cannot be assigned directly. Please choose a custom role for sub-admins.",
        )
    if payload.permissions is None:
        _assert_permissions_within_caller_scope(db, current_user, sanitize_permissions(role.permissions))
    temp_password = (payload.password or "").strip()
    generated = False
    if len(temp_password) < 8:
        temp_password = f"Temp@{secrets.token_hex(4)}"
        generated = True
    permission_overrides = None
    if payload.permissions is not None:
        permission_overrides = _permissions_for_write(db, org_id, payload.permissions, current_user=current_user)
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
    log_audit_event(
        db,
        action="Sub-Admin Created",
        module="Team",
        organization_id=org_id,
        user_id=current_user.id,
        user_name=current_user.name,
        resource_id=user.id,
        request=request,
        details={"target_user_id": user.id, "role_id": role.id, "role_name": role.name},
        auto_commit=False,
    )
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
    request: Request,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    _require_manager(db, current_user)
    _assert_org_active(db, org_id)
    user = db.query(User).filter(User.id == user_id, User.organization_id == org_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    target_is_super = is_super_admin(user)
    revoked_or_perm_changed = False
    if payload.name is not None and payload.name.strip():
        user.name = payload.name.strip()
    if payload.phone is not None:
        user.phone = payload.phone.strip() or None
    if payload.status is not None:
        if target_is_super:
            raise HTTPException(status_code=400, detail="The Super Admin account cannot be deactivated.")
        status = payload.status.strip().upper()
        if status not in ("ACTIVE", "INACTIVE"):
            raise HTTPException(status_code=400, detail="User status must be ACTIVE or INACTIVE.")
        if user.status != status and status != "ACTIVE":
            user.token_version = (getattr(user, "token_version", 1) or 1) + 1
            revoke_subject_sessions(db, subject_type="user", subject_id=user.id)
        if user.status != status:
            revoked_or_perm_changed = True
        user.status = status
    if payload.client_role_id is not None and not target_is_super:
        role = db.query(ClientRole).filter(ClientRole.id == payload.client_role_id, ClientRole.organization_id == org_id).first()
        if not role:
            raise HTTPException(status_code=404, detail="The selected role was not found.")
        if role.is_system:
            raise HTTPException(status_code=400, detail="The Super Admin role cannot be assigned to sub-admins.")
        _assert_permissions_within_caller_scope(db, current_user, sanitize_permissions(role.permissions))
        if user.client_role_id != role.id:
            revoked_or_perm_changed = True
        user.client_role_id = role.id
    if payload.clear_permission_overrides:
        user.permission_overrides = None
        revoked_or_perm_changed = True
    elif payload.permissions is not None:
        if target_is_super:
            raise HTTPException(status_code=400, detail="Super Admin always has full access and permissions cannot be restricted.")
        user.permission_overrides = _permissions_for_write(db, org_id, payload.permissions, current_user=current_user)
        revoked_or_perm_changed = True
    log_audit_event(
        db,
        action="Sub-Admin Updated",
        module="Team",
        organization_id=org_id,
        user_id=current_user.id,
        user_name=current_user.name,
        resource_id=user.id,
        request=request,
        details={"target_user_id": user.id, "status": user.status, "role_id": user.client_role_id},
        auto_commit=False,
    )
    db.commit()
    db.refresh(user)
    if revoked_or_perm_changed:
        notify_ws_revocation(subject_id=user.id, reason="Account status or permissions updated")
    return {"success": True, "user": serialize_user(db, user)}


@router.delete("/users/{user_id}")
def deactivate_user(
    user_id: str,
    request: Request,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    _require_manager(db, current_user)
    _assert_org_active(db, org_id)
    user = db.query(User).filter(User.id == user_id, User.organization_id == org_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if is_super_admin(user):
        raise HTTPException(status_code=400, detail="The Super Admin account cannot be deactivated.")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account.")
    user.status = "INACTIVE"
    user.token_version = (getattr(user, "token_version", 1) or 1) + 1
    revoke_subject_sessions(db, subject_type="user", subject_id=user.id, reason="user_deactivated")
    log_audit_event(
        db,
        action="Sub-Admin Deactivated",
        module="Team",
        organization_id=org_id,
        user_id=current_user.id,
        user_name=current_user.name,
        resource_id=user.id,
        request=request,
        details={"target_user_id": user.id},
        auto_commit=False,
    )
    db.commit()
    notify_ws_revocation(subject_id=user.id, reason="User deactivated")
    return {"success": True, "message": "User deactivated"}
