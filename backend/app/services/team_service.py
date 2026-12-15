"""Client-portal multi-user: roles & permissions for one Organization.

The client's first (issued) account is the Super Admin. That account creates
ClientRoles (sidebar-page permissions + project-wise access) and sub-admin
Users who pick a role. A user may additionally carry per-user permission
overrides ("Edit Permissions" for that user only).
"""
from __future__ import annotations

import time
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.models.models import ClientRole, Project, User

# Sidebar pages of the client portal (ids match frontend Sidebar/App routes)
PAGE_CATALOG: List[Dict[str, str]] = [
    {"id": "overall-dashboard", "label": "Overall Dashboard", "group": "Workspace"},
    {"id": "buy-number", "label": "Buy Numbers", "group": "Workspace"},
    {"id": "manage-users", "label": "Manage Users & Roles", "group": "Administration"},
    {"id": "dashboard", "label": "Dashboard", "group": "AI Operations"},
    {"id": "projects", "label": "Projects", "group": "AI Operations"},
    {"id": "training-room", "label": "Training Room", "group": "AI Operations"},
    {"id": "number-calls", "label": "Number Calls", "group": "AI Operations"},
    {"id": "instant-call", "label": "Instant Call", "group": "AI Operations"},
    {"id": "instant-call-auto", "label": "Instant Call — Quick Calls", "group": "AI Operations"},
    {"id": "instant-call-form", "label": "Instant Call — Enquiry Calls", "group": "AI Operations"},
    {"id": "instant-call-manual", "label": "Instant Call — Bulk Calls", "group": "AI Operations"},
    {"id": "appointments", "label": "Appointments", "group": "AI Operations"},
    {"id": "appointments-number", "label": "Appointments — Number Calls", "group": "AI Operations"},
    {"id": "appointments-instant", "label": "Appointments — Instant Call", "group": "AI Operations"},
    {"id": "api-key", "label": "API & Forms", "group": "AI Operations"},
    {"id": "analytics", "label": "AI Analytics", "group": "AI Operations"},
]
PAGE_IDS = [p["id"] for p in PAGE_CATALOG]
GLOBAL_ONLY_PAGES = {"overall-dashboard", "buy-number", "manage-users"}


def all_pages_true() -> Dict[str, bool]:
    return {pid: True for pid in PAGE_IDS}


def has_all_permissions(db: Session, user: User) -> bool:
    """Check if a user has all permissions across the entire system."""
    if is_super_admin(user):
        return True
    perms = resolve_permissions(db, user)
    if perms.get("projects") != "ALL":
        return False
    pages = perms.get("pages") or {}
    core_modules = [
        "projects",
        "manage-users",
        "dashboard",
        "training-room",
        "instant-call",
        "api-key",
        "analytics",
    ]
    return all(bool(pages.get(m)) for m in core_modules)


def can_create_projects(db: Session, user: User) -> bool:
    """A project is created ONLY by the Super Admin, OR if a user has all permissions across the system."""
    return is_super_admin(user) or has_all_permissions(db, user)


def can_manage_project_numbers(db: Session, user: User, project_id: Optional[str] = None) -> bool:
    """Super Admins, full-system admins, or users with the 'buy-number' permission may manage numbers."""
    if can_create_projects(db, user):
        return True
    perms = resolve_permissions(db, user)
    if not bool((perms.get("pages") or {}).get("buy-number")):
        return False
    if project_id:
        allowed = allowed_project_ids(db, user)
        if allowed is not None and project_id not in allowed:
            return False
    return True


def _normalize_page_flags(raw_pages: Dict[str, Any], clean_pages: Dict[str, bool]) -> Dict[str, bool]:
    # Enquiry Calls and API & Forms are strictly interlinked.
    if "instant-call-form" in raw_pages:
        clean_pages["api-key"] = bool(clean_pages.get("instant-call-form"))
    elif "api-key" in raw_pages:
        clean_pages["instant-call-form"] = bool(clean_pages.get("api-key"))

    if (
        clean_pages.get("instant-call-auto")
        or clean_pages.get("instant-call-form")
        or clean_pages.get("instant-call-manual")
    ):
        clean_pages["instant-call"] = True
    if clean_pages.get("appointments-number") or clean_pages.get("appointments-instant"):
        clean_pages["appointments"] = True
    return clean_pages


def sanitize_permissions(raw: Any, valid_project_ids: Optional[set] = None) -> Dict[str, Any]:
    raw = raw or {}
    pages_in = raw.get("pages") or {}
    pages = _normalize_page_flags(
        pages_in,
        {pid: bool(pages_in.get(pid, False)) for pid in PAGE_IDS},
    )

    projects = raw.get("projects", "ALL")
    if projects != "ALL":
        if not isinstance(projects, list):
            projects = []
        projects = [str(p) for p in projects]
        if valid_project_ids is not None:
            projects = [p for p in projects if p in valid_project_ids]

    raw_proj_perms = raw.get("project_permissions") or {}
    clean_proj_perms: Dict[str, Dict[str, bool]] = {}
    if isinstance(raw_proj_perms, dict):
        for pid, p_pages in raw_proj_perms.items():
            if valid_project_ids is not None and pid not in valid_project_ids:
                continue
            if isinstance(p_pages, dict):
                clean_p_pages = _normalize_page_flags(
                    p_pages,
                    {k: bool(v) for k, v in p_pages.items() if k in PAGE_IDS},
                )
                clean_proj_perms[pid] = clean_p_pages

    return {"pages": pages, "projects": projects, "project_permissions": clean_proj_perms}


def is_super_admin(user: User) -> bool:
    """Client Super Admin = issued account (no client role assigned)."""
    return user.client_role_id is None


def ensure_system_role(db: Session, org_id: str) -> ClientRole:
    role = (
        db.query(ClientRole)
        .filter(ClientRole.organization_id == org_id, ClientRole.is_system.is_(True))
        .first()
    )
    if role:
        return role
    role = ClientRole(
        id=f"crole_{int(time.time())}_{uuid.uuid4().hex[:6]}",
        organization_id=org_id,
        name="Super Admin",
        description="Full access to every page and project in this client portal.",
        permissions={"pages": all_pages_true(), "projects": "ALL", "project_permissions": {}},
        is_system=True,
    )
    db.add(role)
    db.commit()
    db.refresh(role)
    return role


def resolve_permissions(db: Session, user: User) -> Dict[str, Any]:
    """Effective permissions: role permissions with per-user overrides on top."""
    if is_super_admin(user):
        return {"pages": all_pages_true(), "projects": "ALL", "project_permissions": {}}
    role = user.client_role
    base = sanitize_permissions(role.permissions if role else None)
    overrides = user.permission_overrides or {}
    if overrides:
        pages = dict(base["pages"])
        for key, val in (overrides.get("pages") or {}).items():
            if key in pages:
                pages[key] = bool(val)
        projects = overrides.get("projects", base["projects"])
        if projects != "ALL" and not isinstance(projects, list):
            projects = base["projects"]
        proj_perms = dict(base.get("project_permissions") or {})
        for k, v in (overrides.get("project_permissions") or {}).items():
            if isinstance(v, dict):
                merged = dict(proj_perms.get(k) or {})
                merged.update({pk: bool(pv) for pk, pv in v.items() if pk in PAGE_IDS})
                proj_perms[k] = merged
        base = {"pages": pages, "projects": projects, "project_permissions": proj_perms}
    return base


def can_manage_team(db: Session, user: User) -> bool:
    if is_super_admin(user):
        return True
    return bool(resolve_permissions(db, user)["pages"].get("manage-users"))


def allowed_project_ids(db: Session, user: User) -> Optional[List[str]]:
    """None = all projects allowed."""
    perms = resolve_permissions(db, user)
    projects = perms.get("projects", "ALL")
    return None if projects == "ALL" else list(projects)


def page_allowed_for_project(db: Session, user: User, page_id: str, project_id: Optional[str] = None) -> bool:
    """Sidebar flags are also the API rule, including a per-project override."""
    if is_super_admin(user):
        return True
    if page_id == "recordings":
        return any(
            page_allowed_for_project(db, user, p, project_id)
            for p in ("instant-call", "instant-call-auto", "instant-call-form", "instant-call-manual", "number-calls")
        )
    perms = resolve_permissions(db, user)
    if page_id in GLOBAL_ONLY_PAGES:
        return bool((perms.get("pages") or {}).get(page_id))
    override = (perms.get("project_permissions") or {}).get(project_id or "") or {}
    if project_id and page_id in override:
        return bool(override[page_id])
    return bool((perms.get("pages") or {}).get(page_id))


def allowed_when_unscoped(db: Session, user: User, project_id: Optional[str]) -> Optional[List[str]]:
    """None when the caller may see every project.

    A list when an all-projects query must stay inside the caller's assignments.
    A requested project outside that list is rejected.
    """
    from fastapi import HTTPException

    allowed = allowed_project_ids(db, user)
    if project_id:
        if allowed is not None and project_id not in allowed:
            raise HTTPException(status_code=403, detail="You do not have access to this project.")
        return None
    return allowed


def serialize_role(db: Session, role: ClientRole) -> Dict[str, Any]:
    user_count = (
        db.query(User)
        .filter(User.organization_id == role.organization_id, User.client_role_id == role.id)
        .count()
    )
    perms = sanitize_permissions(role.permissions)
    enabled = sum(1 for v in perms["pages"].values() if v)
    return {
        "id": role.id,
        "name": role.name,
        "description": role.description or "",
        "permissions": perms,
        "permission_count": enabled,
        "is_system": bool(role.is_system),
        "user_count": user_count,
        "created_at": role.created_at.isoformat() if role.created_at else None,
        "updated_at": role.updated_at.isoformat() if role.updated_at else None,
    }


def serialize_user(db: Session, user: User) -> Dict[str, Any]:
    role = user.client_role
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "phone": user.phone or "",
        "role": user.role or "ADMIN",
        "status": (user.status or "ACTIVE").upper(),
        "is_super_admin": is_super_admin(user),
        "client_role_id": user.client_role_id,
        "client_role_name": role.name if role else ("Super Admin" if is_super_admin(user) else None),
        "permission_overrides": user.permission_overrides,
        "effective_permissions": resolve_permissions(db, user),
        "must_change_password": bool(user.must_change_password),
        "last_login": user.last_login.isoformat() if user.last_login else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def serialize_project_option(project: Project) -> Dict[str, Any]:
    return {
        "id": project.id,
        "name": project.name,
        "code": project.code or "",
        "status": project.status or "ACTIVE",
        "color": project.color or "#059669",
        "avatar": project.avatar or "",
    }
