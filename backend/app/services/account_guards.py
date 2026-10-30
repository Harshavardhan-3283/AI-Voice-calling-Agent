"""Cross-cutting account rules: one email → one client account; plan-switch data safety."""
from __future__ import annotations

from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.models import AdminUser, Organization, User

EMAIL_TAKEN_DETAIL = (
    "An account with this email already exists. "
    "Each email may only have one client account. Please sign in instead."
)

# Plan upgrade / renew / activate / reject must never delete these tenant datasets.
TENANT_DATA_PRESERVED_ON_PLAN_CHANGE = (
    "leads",
    "projects",
    "users",
    "client_roles",
    "call_sessions",
    "call_recordings",
    "appointments",
    "applications",
    "knowledge_documents",
    "agent_configs",
    "subscription_enquiries",
    "business_profile",
)


def assert_unique_client_email(
    db: Session,
    email: str,
    *,
    exclude_user_id: Optional[str] = None,
    exclude_org_id: Optional[str] = None,
) -> str:
    """Raise 400 if email is already used by a client user, admin, or org contact."""
    normalized = (email or "").strip().lower()
    if not normalized:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A valid email address is required.",
        )

    user_q = db.query(User).filter(User.email.ilike(normalized))
    if exclude_user_id:
        user_q = user_q.filter(User.id != exclude_user_id)
    if user_q.first():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=EMAIL_TAKEN_DETAIL)

    admin = (
        db.query(AdminUser).filter(AdminUser.email.ilike(normalized)).first()
    )
    if admin:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "This email belongs to a Company Admin account and cannot be used "
                "for a client portal account."
            ),
        )

    org_q = db.query(Organization).filter(Organization.contact_email.ilike(normalized))
    if exclude_org_id:
        org_q = org_q.filter(Organization.id != exclude_org_id)
    other_org = org_q.first()
    if other_org:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=EMAIL_TAKEN_DETAIL)

    return normalized


def enquiry_is_locked_pending(enquiry) -> bool:
    """True when a completed access/upgrade request is awaiting admin action."""
    if enquiry is None:
        return False
    st = (getattr(enquiry, "status", None) or "").strip().upper().replace("-", "_")
    if st not in ("PENDING", "UNDER_REVIEW"):
        return False
    return bool((getattr(enquiry, "mobile_number", None) or "").strip())
