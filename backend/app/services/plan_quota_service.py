"""Subscription minute quotas vs Pay-as-you-go billing.

Subscription plans (Starter / Growth / Business — self-signup + admin-approved):
  - No ₹ billing, no Paid / Pending / Overdue payment status
  - Fixed monthly calling minutes; calling stops when quota is exhausted

Pay-as-you-go (admin Master Creations):
  - Billed per minute with payment status (Paid / Pending / Overdue)
  - No included-minute hard cap (rate-based billing only)
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.models import CallSession, Organization

# Monthly included minutes for subscription tiers (hard stop when used up)
PLAN_INCLUDED_MINUTES: Dict[str, int] = {
    "STARTER": 250,   # ₹1,999 plan
    "BASIC": 250,
    "GROWTH": 1000,   # ₹7,999 plan
    "PRO": 1000,
    "BUSINESS": 2500,  # ₹19,999 plan
    "ENTERPRISE": 2500,
}


def normalize_plan_tier(tier: Optional[str]) -> str:
    return (tier or "").strip().upper().replace("-", "_")


def is_payg_org(org: Optional[Organization]) -> bool:
    """PAYG = admin Master Creations accounts (₹ billing + payment status).

    Source of truth is billing_mode (set by apply_payg_plan / apply_subscription_plan).
    Do NOT infer subscription from plan_tier alone — admin clients may historically
    carry GROWTH/BUSINESS labels while still being billed per minute.
    """
    if not org:
        return True
    tier = normalize_plan_tier(getattr(org, "plan_tier", None))
    if tier in ("PAY_AS_YOU_GO", "PAYG", "PAY_AS_YOUGO"):
        return True
    mode = (getattr(org, "billing_mode", None) or "").strip().upper()
    if mode == "SUBSCRIPTION":
        return False
    if mode == "PAYG":
        return True
    # Default open: show billing unless explicitly stamped SUBSCRIPTION
    return True


def is_subscription_org(org: Optional[Organization]) -> bool:
    return not is_payg_org(org)


def included_minutes_for_plan(plan_tier: Optional[str], override: Optional[int] = None) -> int:
    if override is not None and override > 0:
        return int(override)
    tier = normalize_plan_tier(plan_tier)
    return int(PLAN_INCLUDED_MINUTES.get(tier, PLAN_INCLUDED_MINUTES["GROWTH"]))


def apply_subscription_plan(org: Organization, plan_tier: str) -> None:
    """Stamp org as subscription (quota minutes, no per-minute billing)."""
    tier = normalize_plan_tier(plan_tier) or "GROWTH"
    if tier not in PLAN_INCLUDED_MINUTES:
        # Map loose names
        if "STARTER" in tier or "BASIC" in tier or "1999" in tier:
            tier = "STARTER"
        elif "BUSINESS" in tier or "ENTERPRISE" in tier or "19999" in tier:
            tier = "BUSINESS"
        else:
            tier = "GROWTH"
    org.plan_tier = tier
    org.billing_mode = "SUBSCRIPTION"
    org.included_minutes = included_minutes_for_plan(tier)
    # Subscription accounts are not billed per minute — keep rate 0 for clarity
    org.rate_per_minute = 0.0


def apply_payg_plan(org: Organization, rate_per_minute: float = 4.50) -> None:
    """Stamp org as admin-created Pay-as-you-go (billing enabled)."""
    org.plan_tier = "PAY_AS_YOU_GO"
    org.billing_mode = "PAYG"
    org.included_minutes = None
    org.rate_per_minute = float(rate_per_minute or 0.0)


def month_bounds_utc(now: Optional[datetime] = None) -> Tuple[datetime, datetime]:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    start = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    if now.month == 12:
        end = datetime(now.year + 1, 1, 1, tzinfo=timezone.utc)
    else:
        end = datetime(now.year, now.month + 1, 1, tzinfo=timezone.utc)
    return start, end


def minutes_used_this_month(db: Session, org_id: str) -> float:
    start, end = month_bounds_utc()
    total_sec = (
        db.query(func.coalesce(func.sum(CallSession.duration_seconds), 0))
        .filter(
            CallSession.organization_id == org_id,
            CallSession.started_at >= start,
            CallSession.started_at < end,
        )
        .scalar()
    )
    try:
        return round(float(total_sec or 0) / 60.0, 2)
    except (TypeError, ValueError):
        return 0.0


def _platform_minutes_cap(org: Organization) -> Optional[int]:
    """Optional Master Creations minutes restriction (applies even to PAYG)."""
    perms = getattr(org, "platform_permissions", None) or {}
    if not isinstance(perms, dict):
        return None
    if not perms.get("minutes_restriction_enabled"):
        return None
    try:
        limit = int(perms.get("calling_minutes_limit") or 0)
    except (TypeError, ValueError):
        return None
    return limit if limit > 0 else None


def quota_snapshot(db: Session, org: Organization) -> Dict[str, Any]:
    payg = is_payg_org(org)
    used = minutes_used_this_month(db, org.id)
    platform_cap = _platform_minutes_cap(org)

    if payg:
        if platform_cap is not None:
            remaining = max(0.0, round(platform_cap - used, 2))
            return {
                "billing_mode": "PAYG",
                "is_payg": True,
                "is_subscription": False,
                "plan_tier": org.plan_tier,
                "included_minutes": platform_cap,
                "minutes_used": used,
                "minutes_remaining": remaining,
                "quota_exhausted": remaining <= 0,
                "rate_per_minute": float(org.rate_per_minute or 0),
                "has_billing": True,
                "minutes_restriction": True,
            }
        return {
            "billing_mode": "PAYG",
            "is_payg": True,
            "is_subscription": False,
            "plan_tier": org.plan_tier,
            "included_minutes": None,
            "minutes_used": used,
            "minutes_remaining": None,
            "quota_exhausted": False,
            "rate_per_minute": float(org.rate_per_minute or 0),
            "has_billing": True,
            "minutes_restriction": False,
        }
    included = included_minutes_for_plan(org.plan_tier, getattr(org, "included_minutes", None))
    if platform_cap is not None:
        included = min(included, platform_cap) if included else platform_cap
    remaining = max(0.0, round(included - used, 2))
    return {
        "billing_mode": "SUBSCRIPTION",
        "is_payg": False,
        "is_subscription": True,
        "plan_tier": org.plan_tier,
        "included_minutes": included,
        "minutes_used": used,
        "minutes_remaining": remaining,
        "quota_exhausted": remaining <= 0,
        "rate_per_minute": 0.0,
        "has_billing": False,
        "minutes_restriction": platform_cap is not None,
    }


def assert_org_can_place_calls(db: Session, org: Organization) -> Dict[str, Any]:
    """Raise 403 when monthly minutes (subscription or platform cap) are exhausted."""
    snap = quota_snapshot(db, org)
    if snap.get("quota_exhausted"):
        raise HTTPException(
            status_code=403,
            detail=(
                f"Calling minutes exhausted "
                f"({snap['minutes_used']} / {snap['included_minutes']} min used). "
                f"New calls are paused until your plan renews or an administrator increases your quota."
            ),
        )
    if (org.status or "").upper() == "DEACTIVATED":
        raise HTTPException(status_code=403, detail="This client account is deactivated.")
    return snap
