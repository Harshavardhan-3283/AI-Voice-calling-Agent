"""Authoritative Starter / Growth / Business plan catalog for landing-page signups.

Admin Master Creations clients use PAYG + Platform Permissions Setup instead —
do not apply these entitlements to billing_mode=PAYG orgs.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from app.models.models import Organization
from app.services.plan_quota_service import apply_subscription_plan, normalize_plan_tier

# Fixed prices — never trust client-submitted amounts for entitlement or display truth
PLAN_CATALOG: Dict[str, Dict[str, Any]] = {
    "STARTER": {
        "id": "starter",
        "name": "Starter",
        "price_label": "₹1,999 / month",
        "price_inr": 1999,
        "included_minutes": 250,
        "max_projects": 2,
        "unlimited_projects": False,
        # Single owner account only — no Manage Users & Roles
        "sub_users_enabled": False,
        "max_users": 0,
        "max_roles": 0,
        "whatsapp_integration": False,
        "website_integrations": False,
        "training_room_steps": {"step1": True, "step2": True, "step3": True},
        "bulk_calling_enabled": False,
        "max_bulk_calling": 0,
    },
    "GROWTH": {
        "id": "growth",
        "name": "Growth",
        "price_label": "₹7,999 / month",
        "price_inr": 7999,
        "included_minutes": 1000,
        "max_projects": 10,
        "unlimited_projects": False,
        "sub_users_enabled": True,
        "max_users": 10,
        "max_roles": 10,
        "whatsapp_integration": True,
        "website_integrations": False,
        "training_room_steps": {"step1": True, "step2": True, "step3": True},
        "bulk_calling_enabled": False,
        "max_bulk_calling": 0,
    },
    "BUSINESS": {
        "id": "business",
        "name": "Business",
        "price_label": "₹19,999 / month",
        "price_inr": 19999,
        "included_minutes": 2500,
        "max_projects": 9999,
        "unlimited_projects": True,
        "sub_users_enabled": True,
        "max_users": 20,
        "max_roles": 20,
        "whatsapp_integration": True,
        "website_integrations": True,
        "training_room_steps": {"step1": True, "step2": True, "step3": True},
        "bulk_calling_enabled": True,
        "max_bulk_calling": 20,
    },
    "CUSTOM": {
        "id": "custom",
        "name": "Custom",
        "price_label": "Pay as you go",
        "price_inr": 0,
        "included_minutes": 0,
        "max_projects": 9999,
        "unlimited_projects": True,
        "sub_users_enabled": True,
        "max_users": 50,
        "max_roles": 50,
        "whatsapp_integration": True,
        "website_integrations": True,
        "training_room_steps": {"step1": True, "step2": True, "step3": True},
        "bulk_calling_enabled": True,
        "max_bulk_calling": 50,
    },
}


def resolve_plan_key(raw: Optional[str]) -> str:
    text = normalize_plan_tier(raw)
    if not text:
        return "GROWTH"
    if "CUSTOM" in text or "PAYG" in text or "PAY_AS_YOU_GO" in text or "PAY AS YOU" in text:
        return "CUSTOM"
    if "STARTER" in text or "BASIC" in text or "1999" in text:
        return "STARTER"
    if "BUSINESS" in text or "ENTERPRISE" in text or "19999" in text:
        return "BUSINESS"
    if "GROWTH" in text or "PRO" in text or "7999" in text:
        return "GROWTH"
    if text in PLAN_CATALOG:
        return text
    return "GROWTH"


# Starter < Growth < Business < Custom — active tenants may only move up until expiry
PLAN_RANK: Dict[str, int] = {
    "STARTER": 1,
    "GROWTH": 2,
    "BUSINESS": 3,
    "CUSTOM": 4,
}


def plan_rank(raw: Optional[str]) -> int:
    return PLAN_RANK.get(resolve_plan_key(raw), 0)


def is_plan_upgrade(from_plan: Optional[str], to_plan: Optional[str]) -> bool:
    """True when to_plan is strictly higher than from_plan."""
    return plan_rank(to_plan) > plan_rank(from_plan)


def get_plan(raw: Optional[str]) -> Dict[str, Any]:
    return dict(PLAN_CATALOG[resolve_plan_key(raw)])


def trusted_price_label(raw: Optional[str]) -> str:
    return str(get_plan(raw)["price_label"])


def plan_permissions_payload(raw: Optional[str]) -> Dict[str, Any]:
    plan = get_plan(raw)
    sub_on = bool(plan.get("sub_users_enabled"))
    max_users = int(plan.get("max_users") or 0) if sub_on else 0
    max_roles = int(plan.get("max_roles") or 0) if sub_on else 0
    return {
        "project_creation_enabled": True,
        "max_projects": 0 if plan["unlimited_projects"] else int(plan["max_projects"]),
        "unlimited_projects": bool(plan["unlimited_projects"]),
        "bulk_calling_enabled": bool(plan["bulk_calling_enabled"]),
        "max_bulk_calling": int(plan["max_bulk_calling"]),
        "sub_users_enabled": sub_on,
        "max_users": max_users,
        "max_roles": max_roles,
        "whatsapp_integration": bool(plan["whatsapp_integration"]),
        "website_integrations": bool(plan["website_integrations"]),
        "training_room_steps": dict(plan["training_room_steps"]),
        "billing_type": "RESTRICTED",
        "minutes_restriction_enabled": True,
        "calling_minutes_limit": int(plan["included_minutes"]),
        "auto_call_on": {
            "connection_failed": False,
            "busy": False,
            "not_answered": False,
        },
        "subscription_plan_id": plan["id"],
        "subscription_plan_name": plan["name"],
    }


# Plan switches only update these org columns — never delete CRM rows.
_PLAN_SWITCH_ORG_FIELDS = frozenset(
    {
        "plan_tier",
        "billing_mode",
        "included_minutes",
        "rate_per_minute",
        "platform_permissions",
        "subscription_status",
        "subscription_activated_at",
        "is_access_approved",
        "billing_status",
    }
)


def apply_plan_entitlements(org: Organization, plan_raw: Optional[str]) -> Dict[str, Any]:
    """Apply subscription quota + platform_permissions for a landing-page plan.

    Only for subscription (self-signup) orgs — never rewrite admin PAYG clients.

    STRICT: switching Starter ↔ Growth ↔ Business (or renewing) must NEVER erase
    tenant CRM data. Leads, projects, users, roles, calls, recordings, appointments,
    applications, knowledge docs, and enquiry history stay intact for the same
    organization_id. This function only updates plan/quota/permission metadata.
    Existing projects/users beyond a lower plan's max remain; limits only block
    creating *new* ones.
    """
    from app.services.platform_permissions import normalize_platform_permissions

    plan_key = resolve_plan_key(plan_raw or org.plan_tier)
    previous_raw = getattr(org, "platform_permissions", None)
    previous = previous_raw if isinstance(previous_raw, dict) else {}

    apply_subscription_plan(org, plan_key)
    perms = normalize_platform_permissions(plan_permissions_payload(plan_key))
    plan = get_plan(plan_key)
    # normalize may clear unlimited via max_projects=0 — restore Business unlimited
    if plan["unlimited_projects"]:
        perms["unlimited_projects"] = True
        perms["project_creation_enabled"] = True
        perms["max_projects"] = int(plan["max_projects"])
    # Enforce catalog flags after normalize (deny-by-default must stick for Starter)
    perms["sub_users_enabled"] = bool(plan.get("sub_users_enabled"))
    if not perms["sub_users_enabled"]:
        perms["max_users"] = 0
        perms["max_roles"] = 0
    perms["whatsapp_integration"] = bool(plan["whatsapp_integration"])
    perms["website_integrations"] = bool(plan["website_integrations"])
    perms["training_room_steps"] = dict(plan["training_room_steps"])
    perms["bulk_calling_enabled"] = bool(plan["bulk_calling_enabled"])
    perms["max_bulk_calling"] = int(plan["max_bulk_calling"] or 0)
    perms["subscription_plan_id"] = plan["id"]
    perms["subscription_plan_name"] = plan["name"]
    # Preserve operational dialer settings configured on this account
    prev_auto = previous.get("auto_call_on")
    if isinstance(prev_auto, dict) and prev_auto:
        perms["auto_call_on"] = {
            "connection_failed": bool(prev_auto.get("connection_failed", False)),
            "busy": bool(prev_auto.get("busy", False)),
            "not_answered": bool(prev_auto.get("not_answered", False)),
        }
    org.platform_permissions = perms
    org.plan_tier = plan_key
    org.billing_mode = "SUBSCRIPTION"
    org.included_minutes = int(plan["included_minutes"])
    return perms
