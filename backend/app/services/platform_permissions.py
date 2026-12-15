"""Platform permissions stamped by Master Creations onto an organization."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.models import ClientRole, Organization, Project, User

DEFAULT_PLATFORM_PERMISSIONS: Dict[str, Any] = {
    "max_projects": 0,
    "project_creation_enabled": False,
    "unlimited_projects": False,
    "quick_calls_enabled": True,
    "enquiry_calls_enabled": True,
    "bulk_calling_enabled": True,
    "max_bulk_calling": 100,
    "website_integrations": True,
    "sub_users_enabled": False,
    "max_users": 0,
    "max_roles": 0,
    "whatsapp_integration": False,
    "auto_call_on": {
        "connection_failed": False,
        "busy": False,
        "not_answered": False,
    },
    # All clients always get full Training Room (not an admin toggle)
    "training_room_steps": {
        "step1": True,
        "step2": True,
        "step3": True,
    },
    "billing_type": "PAYG",  # PAYG | RESTRICTED
    "minutes_restriction_enabled": False,
    "calling_minutes_limit": 0,
}


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return max(0, int(value if value is not None else default))
    except (TypeError, ValueError):
        return default


def normalize_platform_permissions(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    base = {**DEFAULT_PLATFORM_PERMISSIONS}
    base["auto_call_on"] = {**DEFAULT_PLATFORM_PERMISSIONS["auto_call_on"]}
    base["training_room_steps"] = {**DEFAULT_PLATFORM_PERMISSIONS["training_room_steps"]}
    if not raw or not isinstance(raw, dict):
        return base

    # languages removed from platform permissions (not enforced / not editable)
    base.pop("languages", None)

    unlimited = bool(raw.get("unlimited_projects", False))
    base["unlimited_projects"] = unlimited
    base["max_projects"] = _as_int(raw.get("max_projects"), 0)
    base["project_creation_enabled"] = bool(
        raw.get(
            "project_creation_enabled",
            unlimited or base["max_projects"] > 0,
        )
    )
    if unlimited:
        base["project_creation_enabled"] = True
        if base["max_projects"] < 1:
            base["max_projects"] = 9999
    elif not base["project_creation_enabled"]:
        base["max_projects"] = 0

    base["bulk_calling_enabled"] = bool(raw.get("bulk_calling_enabled", True))
    base["max_bulk_calling"] = _as_int(raw.get("max_bulk_calling"), 100)
    if not base["bulk_calling_enabled"]:
        base["max_bulk_calling"] = 0
    elif base["max_bulk_calling"] < 1:
        base["max_bulk_calling"] = 100

    # Sub-users and roles stay equal (admin sets one cap for both)
    sub_on = bool(raw.get("sub_users_enabled", False))
    cap = _as_int(raw.get("max_users"), 0)
    if raw.get("max_roles") is not None:
        cap = max(cap, _as_int(raw.get("max_roles"), 0))
    base["sub_users_enabled"] = sub_on
    if not sub_on:
        base["max_users"] = 0
        base["max_roles"] = 0
    else:
        base["max_users"] = max(1, cap)
        base["max_roles"] = base["max_users"]

    base["quick_calls_enabled"] = bool(raw.get("quick_calls_enabled", True))
    if "enquiry_calls_enabled" in raw:
        enquiry_on = bool(raw.get("enquiry_calls_enabled"))
    elif "website_integrations" in raw:
        enquiry_on = bool(raw.get("website_integrations"))
    else:
        enquiry_on = True
    base["enquiry_calls_enabled"] = enquiry_on
    base["website_integrations"] = enquiry_on
    base["whatsapp_integration"] = False

    auto = raw.get("auto_call_on") if isinstance(raw.get("auto_call_on"), dict) else {}
    base["auto_call_on"] = {
        "connection_failed": bool(auto.get("connection_failed", False)),
        "busy": bool(auto.get("busy", False)),
        "not_answered": bool(auto.get("not_answered", False)),
    }

    # Training Room is always fully enabled for every client account
    base["training_room_steps"] = {
        "step1": True,
        "step2": True,
        "step3": True,
    }

    # Phase 1: Pay as you go only; force normalized PAYG billing metadata
    base["billing_type"] = "PAYG"
    base["minutes_restriction_enabled"] = False
    base["calling_minutes_limit"] = 0

    return base


def assert_phase1_raw_permissions(raw: Optional[Dict[str, Any]]) -> None:
    """Actively reject non-PAYG plans and WhatsApp activation payloads in Phase 1."""
    if not raw or not isinstance(raw, dict):
        return
    if raw.get("whatsapp_integration") is True:
        raise HTTPException(
            status_code=400,
            detail="WhatsApp integration is excluded in Phase 1.",
        )
    billing = str(raw.get("billing_type") or "PAYG").strip().upper()
    if billing and billing != "PAYG":
        raise HTTPException(
            status_code=400,
            detail="Only 'Pay as you go' (PAYG) billing is supported in Phase 1.",
        )
    plan_id = str(raw.get("subscription_plan_id") or "").strip().lower()
    if plan_id and plan_id not in ("pay_as_you_go", "payg", "pay-as-you-go"):
        raise HTTPException(
            status_code=400,
            detail="Subscription plans are disabled in Phase 1. Only Pay as you go is allowed.",
        )


def validate_platform_permissions(
    perms: Dict[str, Any],
    *,
    rate_per_minute: Optional[float],
) -> None:
    """Raise HTTP 400 when Master Creations / update payload is invalid."""
    if (
        perms.get("project_creation_enabled")
        and not perms.get("unlimited_projects")
        and int(perms.get("max_projects") or 0) < 1
    ):
        raise HTTPException(
            status_code=400,
            detail="Project access is on — enter projects count from 1 upward",
        )

    if perms.get("bulk_calling_enabled") and int(perms.get("max_bulk_calling") or 0) < 1:
        raise HTTPException(
            status_code=400,
            detail="Bulk calling is on — enter calls-at-a-time from 1 upward (cannot be empty)",
        )

    if perms.get("sub_users_enabled"):
        if int(perms.get("max_users") or 0) < 1:
            raise HTTPException(
                status_code=400,
                detail="Sub-users is on — enter sub-user count from 1 upward (cannot be empty)",
            )
        if int(perms.get("max_users") or 0) != int(perms.get("max_roles") or 0):
            raise HTTPException(
                status_code=400,
                detail="Sub-user account limit must equal role creation limit",
            )

    # training_room_steps is always full access — no admin selection required

    try:
        rate = float(rate_per_minute) if rate_per_minute is not None else 0.0
    except (TypeError, ValueError):
        rate = 0.0
    if rate <= 0:
        raise HTTPException(
            status_code=400,
            detail="Pay as you go requires a per-minute rate greater than 0",
        )


def get_org_permissions(org: Organization) -> Dict[str, Any]:
    return normalize_platform_permissions(getattr(org, "platform_permissions", None))


def apply_permissions_to_org(
    org: Organization,
    perms: Dict[str, Any],
    *,
    rate_per_minute: Optional[float] = None,
) -> None:
    org.platform_permissions = perms
    if rate_per_minute is not None and rate_per_minute > 0:
        org.rate_per_minute = float(rate_per_minute)
    org.billing_mode = "PAYG"
    org.plan_tier = "PAY_AS_YOU_GO"
    org.included_minutes = None
    if perms.get("bulk_calling_enabled"):
        org.concurrency_limit = int(perms.get("max_bulk_calling") or 0) or None
    else:
        org.concurrency_limit = None


def record_permission_history(
    db: Session,
    *,
    organization_id: str,
    previous: Optional[Dict[str, Any]],
    current: Dict[str, Any],
    previous_rate: Optional[float],
    current_rate: Optional[float],
    changed_by: str = "admin",
    notes: str = "",
) -> None:
    from app.models.models import PermissionHistory

    db.add(
        PermissionHistory(
            id=f"ph_{uuid.uuid4().hex[:16]}",
            organization_id=organization_id,
            previous_permissions=previous,
            current_permissions=current,
            previous_rate=previous_rate,
            current_rate=current_rate,
            effective_from=datetime.now(timezone.utc),
            changed_by=changed_by,
            notes=notes or "Platform permissions updated",
        )
    )


def record_rate_history(
    db: Session,
    *,
    organization_id: str,
    previous_rate: Optional[float],
    new_rate: float,
    changed_by: str = "admin",
    notes: str = "",
) -> None:
    from app.models.models import RateHistory

    db.add(
        RateHistory(
            id=f"rh_{uuid.uuid4().hex[:16]}",
            organization_id=organization_id,
            rate_per_minute=float(new_rate),
            previous_rate=float(previous_rate) if previous_rate is not None else None,
            effective_from=datetime.now(timezone.utc),
            changed_by=changed_by,
            notes=notes or "Billing rate updated",
        )
    )


def assert_can_create_project(db: Session, org: Organization) -> None:
    perms = get_org_permissions(org)
    unlimited = perms.get("unlimited_projects") is True
    enabled = perms.get("project_creation_enabled") is True
    max_projects = int(perms.get("max_projects") or 0)
    if not enabled or (not unlimited and max_projects < 1):
        raise HTTPException(
            status_code=403,
            detail="Project creation is not enabled for your account. Please contact your administrator.",
        )
    if unlimited:
        return
    current = (
        db.query(Project)
        .filter(Project.organization_id == org.id)
        .filter((Project.status.is_(None)) | (Project.status != "ARCHIVED"))
        .count()
    )
    # Default workspace counts toward the plan project allowance
    allowed_total = max_projects
    if current >= allowed_total:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Project limit reached ({current}/{allowed_total}). "
                "Ask your platform admin to increase project creation access."
            ),
        )


def website_integrations_enabled(org: Organization) -> bool:
    """Enquiry Calls and API & Forms (website_integrations) are strictly interlinked."""
    from app.services.plan_quota_service import is_subscription_org

    raw = getattr(org, "platform_permissions", None)
    if is_subscription_org(org):
        perms = normalize_platform_permissions(raw if isinstance(raw, dict) else None)
        return perms.get("enquiry_calls_enabled") is True and perms.get("website_integrations") is True
    if isinstance(raw, dict):
        if "enquiry_calls_enabled" in raw:
            return bool(raw.get("enquiry_calls_enabled"))
        if "website_integrations" in raw:
            return bool(raw.get("website_integrations"))
    return True


def assert_quick_calls_enabled(org: Organization) -> None:
    perms = get_org_permissions(org)
    if perms.get("quick_calls_enabled") is False:
        raise HTTPException(
            status_code=403,
            detail="Quick Calls is disabled for your account. Contact your administrator.",
        )


def assert_website_integrations_enabled(org: Organization) -> None:
    if not website_integrations_enabled(org):
        raise HTTPException(
            status_code=403,
            detail="Website form / API key integrations are not included in your subscription plan.",
        )


def whatsapp_assert_enabled(org: Organization) -> None:
    raise HTTPException(
        status_code=403,
        detail="WhatsApp integration is disabled in Phase 1.",
    )


def assert_sub_users_enabled(org: Organization) -> None:
    perms = get_org_permissions(org)
    if perms.get("sub_users_enabled") is not True:
        raise HTTPException(
            status_code=403,
            detail="Manage Users & Roles is not included in your subscription plan.",
        )


def assert_can_create_role(db: Session, org: Organization) -> None:
    perms = get_org_permissions(org)
    if not perms.get("sub_users_enabled"):
        raise HTTPException(
            status_code=403,
            detail="Sub-user / role creation is disabled for this account.",
        )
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
    perms = get_org_permissions(org)
    if not perms.get("sub_users_enabled"):
        raise HTTPException(
            status_code=403,
            detail="Sub-user creation is disabled for this account.",
        )
    max_users = int(perms.get("max_users") or 0)
    users: List[User] = (
        db.query(User).filter(User.organization_id == org.id).order_by(User.created_at.asc()).all()
    )
    extra = max(0, len(users) - 1)
    if extra >= max_users:
        raise HTTPException(
            status_code=403,
            detail=(
                f"User limit reached ({extra}/{max_users}). "
                "Ask your platform admin to increase Manage users & roles."
            ),
        )


def assert_bulk_calling_allowed(org: Organization, batch_size: int = 1) -> None:
    """Enforce Admin-configured bulk_calling_enabled and max_bulk_calling limits."""
    perms = get_org_permissions(org)
    if perms.get("bulk_calling_enabled") is not True:
        raise HTTPException(
            status_code=403,
            detail="Bulk Excel/CSV calling is disabled for your account. Contact your administrator.",
        )
    limit = int(perms.get("max_bulk_calling") or 0)
    if limit < 1:
        limit = 100
    if batch_size > limit:
        raise HTTPException(
            status_code=403,
            detail=f"Bulk calling allows at most {limit} calls at a time.",
        )


def training_steps_allowed(org: Organization) -> Tuple[bool, bool, bool]:
    # Always full Training Room for every client org
    return True, True, True


def assert_training_step(org: Organization, step: str) -> None:
    """step is step1 | step2 | step3 — always allowed for client accounts."""
    return


def whatsapp_enabled(org: Organization) -> bool:
    return False
