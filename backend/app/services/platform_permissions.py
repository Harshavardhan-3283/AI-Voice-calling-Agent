"""Platform permissions stamped by Master Creations onto an organization."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.models import ClientRole, Organization, Project, User

DEFAULT_PLATFORM_PERMISSIONS: Dict[str, Any] = {
    "languages": ["English"],
    "max_projects": 0,
    "whatsapp_integration": False,
    "auto_call_on": {
        "connection_failed": False,
        "busy": False,
        "not_answered": False,
    },
    "max_bulk_calling": 0,
    "max_users": 1,
    "max_roles": 1,
    "training_room_steps": {
        "step1": False,
        "step2": False,
        "step3": False,
    },
    "minutes_restriction_enabled": False,
    "calling_minutes_limit": 0,
}


def normalize_platform_permissions(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    base = {**DEFAULT_PLATFORM_PERMISSIONS}
    if not raw or not isinstance(raw, dict):
        return base

    langs = raw.get("languages")
    if isinstance(langs, list):
        cleaned = [str(x).strip() for x in langs if str(x).strip()]
        base["languages"] = cleaned or ["English"]

    for key in ("max_projects", "max_bulk_calling", "max_users", "max_roles", "calling_minutes_limit"):
        try:
            base[key] = max(0, int(raw.get(key, base[key]) or 0))
        except (TypeError, ValueError):
            pass

    base["whatsapp_integration"] = bool(raw.get("whatsapp_integration", False))
    base["minutes_restriction_enabled"] = bool(raw.get("minutes_restriction_enabled", False))

    auto = raw.get("auto_call_on") if isinstance(raw.get("auto_call_on"), dict) else {}
    base["auto_call_on"] = {
        "connection_failed": bool(auto.get("connection_failed", False)),
        "busy": bool(auto.get("busy", False)),
        "not_answered": bool(auto.get("not_answered", False)),
    }

    train = raw.get("training_room_steps") if isinstance(raw.get("training_room_steps"), dict) else {}
    base["training_room_steps"] = {
        "step1": bool(train.get("step1", False)),
        "step2": bool(train.get("step2", False)),
        "step3": bool(train.get("step3", False)),
    }
    return base


def get_org_permissions(org: Organization) -> Dict[str, Any]:
    return normalize_platform_permissions(getattr(org, "platform_permissions", None))


def assert_can_create_project(db: Session, org: Organization) -> None:
    perms = get_org_permissions(org)
    max_projects = int(perms.get("max_projects") or 0)
    # max_projects = total additional projects beyond the default one.
    # 0 => client cannot create any project (default only).
    current = (
        db.query(Project)
        .filter(Project.organization_id == org.id)
        .filter((Project.status.is_(None)) | (Project.status != "ARCHIVED"))
        .count()
    )
    # One default is always allowed; additional creates need headroom under max_projects+1
    allowed_total = 1 + max_projects
    if current >= allowed_total:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Project limit reached ({current}/{allowed_total}). "
                "Ask your platform admin to increase Multi-project access."
            ),
        )


def assert_can_create_role(db: Session, org: Organization) -> None:
    perms = get_org_permissions(org)
    max_roles = int(perms.get("max_roles") or 0)
    current = (
        db.query(ClientRole)
        .filter(ClientRole.organization_id == org.id, ClientRole.is_system.is_(False))
        .count()
    )
    if current >= max_roles:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Role limit reached ({current}/{max_roles}). "
                "Ask your platform admin to increase Manage users & roles."
            ),
        )


def assert_can_create_user(db: Session, org: Organization) -> None:
    """Count non-primary portal users (sub-admins) against max_users."""
    perms = get_org_permissions(org)
    max_users = int(perms.get("max_users") or 0)
    users: List[User] = (
        db.query(User).filter(User.organization_id == org.id).order_by(User.created_at.asc()).all()
    )
    # First user is the primary Super Admin created at onboard — not counted against max_users
    extra = max(0, len(users) - 1)
    if extra >= max_users:
        raise HTTPException(
            status_code=403,
            detail=(
                f"User limit reached ({extra}/{max_users}). "
                "Ask your platform admin to increase Manage users & roles."
            ),
        )


def allowed_languages(org: Organization) -> List[str]:
    return list(get_org_permissions(org).get("languages") or ["English"])
