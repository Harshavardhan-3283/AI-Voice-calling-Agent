"""Phase 1 plan catalog: Pay as you go ONLY (admin-provisioned PAYG organizations).

All subscription tiers (Starter / Growth / Business / Custom) and self-signup plans
are removed and actively rejected in Phase 1.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import HTTPException

from app.models.models import Organization
from app.services.plan_quota_service import apply_payg_plan, normalize_plan_tier

PAYG_PLAN_KEY = "PAY_AS_YOU_GO"

PLAN_CATALOG: Dict[str, Dict[str, Any]] = {
    PAYG_PLAN_KEY: {
        "id": "pay_as_you_go",
        "name": "Pay as you go",
        "price_label": "Pay as you go",
        "price_inr": 0,
        "included_minutes": None,
        "whatsapp_integration": False,
        "website_integrations": True,
        "training_room_steps": {"step1": True, "step2": True, "step3": True},
    }
}

PLAN_RANK: Dict[str, int] = {
    PAYG_PLAN_KEY: 1,
}


def is_payg_plan_value(raw: Optional[str]) -> bool:
    text = normalize_plan_tier(raw)
    return text in ("", "PAYG", "PAY_AS_YOU_GO", "PAY AS YOU GO", "PAY_AS_YOUGO")


def assert_payg_plan_only(raw: Optional[str]) -> str:
    """Reject any non-'Pay as you go' plan in Phase 1."""
    if not is_payg_plan_value(raw):
        raise HTTPException(
            status_code=400,
            detail="Only 'Pay as you go' plan is available in Phase 1. Other subscription plans are disabled.",
        )
    return PAYG_PLAN_KEY


def resolve_plan_key(raw: Optional[str]) -> str:
    return assert_payg_plan_only(raw)


def plan_rank(raw: Optional[str]) -> int:
    return PLAN_RANK.get(resolve_plan_key(raw), 1)


def is_plan_upgrade(from_plan: Optional[str], to_plan: Optional[str]) -> bool:
    return False


def get_plan(raw: Optional[str] = None) -> Dict[str, Any]:
    return dict(PLAN_CATALOG[resolve_plan_key(raw)])


def trusted_price_label(raw: Optional[str] = None) -> str:
    return str(get_plan(raw)["price_label"])


def plan_permissions_payload(raw: Optional[str] = None) -> Dict[str, Any]:
    assert_payg_plan_only(raw)
    return {
        "project_creation_enabled": True,
        "max_projects": 0,
        "unlimited_projects": False,
        "bulk_calling_enabled": False,
        "max_bulk_calling": 0,
        "sub_users_enabled": False,
        "max_users": 0,
        "max_roles": 0,
        "whatsapp_integration": False,
        "website_integrations": True,
        "training_room_steps": {"step1": True, "step2": True, "step3": True},
        "billing_type": "PAYG",
        "minutes_restriction_enabled": False,
        "calling_minutes_limit": 0,
        "auto_call_on": {
            "connection_failed": False,
            "busy": False,
            "not_answered": False,
        },
        "subscription_plan_id": "pay_as_you_go",
        "subscription_plan_name": "Pay as you go",
    }


def apply_plan_entitlements(org: Organization, plan_raw: Optional[str]) -> Dict[str, Any]:
    """Phase 1 only permits Pay as you go; rejects all other plans."""
    assert_payg_plan_only(plan_raw)
    apply_payg_plan(org, float(getattr(org, "rate_per_minute", 0) or 4.50))
    return dict(getattr(org, "platform_permissions", None) or {})
