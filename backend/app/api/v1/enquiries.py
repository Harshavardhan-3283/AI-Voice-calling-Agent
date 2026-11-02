"""Client and public subscription enquiry endpoints."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.models import BusinessEnquiry, Organization, SubscriptionEnquiry, User
from app.services.account_guards import assert_unique_client_email, enquiry_is_locked_pending
from app.services.auth_service import decode_access_token
from app.services.subscription_plans import (
    apply_plan_entitlements,
    get_plan,
    resolve_plan_key,
    trusted_price_label,
)

_PENDING_LOCKED_DETAIL = (
    "Your access request is already pending administrator review. "
    "You cannot change the plan or submit another request until it is reviewed."
)

router = APIRouter(tags=["Enquiries"])


class EnquirySubmitRequest(BaseModel):
    account_type: Optional[str] = "COMPANY"  # COMPANY | INDIVIDUAL
    entity_type: Optional[str] = None  # alias for backwards compatibility
    company_name: Optional[str] = None
    contact_name: Optional[str] = None
    mobile_number: Optional[str] = None
    mobile: Optional[str] = None
    email_address: Optional[str] = None
    email: Optional[str] = None
    company_address: Optional[str] = None
    address: Optional[str] = None
    selected_plan: Optional[str] = "Growth"
    plan_name: Optional[str] = None
    plan_tier: Optional[str] = None
    subscription_amount: Optional[str] = None  # ignored — server stamps trusted price
    plan_amount: Optional[str] = None
    billing_period: Optional[str] = "Monthly"


def _clean_phone(p: Optional[str]) -> str:
    if not p:
        return ""
    return re.sub(r"[^\d+]", "", p.strip())


def _is_valid_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()))


def _display_plan_name(plan_key: str) -> str:
    return str(get_plan(plan_key)["name"])


def _append_plan_history(
    enq: SubscriptionEnquiry,
    *,
    plan: str,
    amount: str,
    event: str,
    by: Optional[str] = None,
) -> None:
    """Only activated / expired milestones are stored for admin history UI."""
    ev = (event or "").strip().lower()
    if ev not in ("activated", "expired"):
        return
    hist = list(getattr(enq, "plan_history", None) or [])
    if hist:
        last = hist[-1] if isinstance(hist[-1], dict) else {}
        if (
            str(last.get("plan") or "").strip().lower() == str(plan or "").strip().lower()
            and str(last.get("event") or "").strip().lower() == ev
        ):
            return
    hist.append(
        {
            "plan": plan,
            "amount": amount,
            "event": ev,
            "at": datetime.now(timezone.utc).isoformat(),
            **({"by": by} if by else {}),
        }
    )
    enq.plan_history = hist[-40:]


def sync_custom_subscription_to_business_enquiry(
    db: Session,
    enquiry: SubscriptionEnquiry,
    org: Optional[Organization] = None,
    current_user: Optional[User] = None,
    is_new_submission: bool = False,
) -> BusinessEnquiry:
    """Whenever a client requests Custom, move/sync that record to Business Enquiries
    carrying all of their subscription plan history.
    """
    # 1. Ensure previous active subscription plan is recorded in plan_history
    prev_tier = getattr(org, "plan_tier", None) if org else None
    if prev_tier and resolve_plan_key(prev_tier) != "CUSTOM":
        p_name = _display_plan_name(resolve_plan_key(prev_tier))
        p_amt = trusted_price_label(resolve_plan_key(prev_tier))
        hist = getattr(enquiry, "plan_history", None) or []
        already_in_hist = any(
            isinstance(h, dict) and h.get("plan") == p_name for h in hist
        )
        if not already_in_hist:
            _append_plan_history(
                enquiry,
                plan=p_name,
                amount=p_amt,
                event="activated",
                by=getattr(current_user, "email", None) if current_user else None,
            )

    # 2. Find or create matching BusinessEnquiry
    org_id = org.id if org else enquiry.organization_id
    biz_enq = None
    if org_id:
        biz_enq = (
            db.query(BusinessEnquiry)
            .filter(BusinessEnquiry.converted_organization_id == org_id)
            .order_by(BusinessEnquiry.created_at.desc())
            .first()
        )
    if not biz_enq and enquiry.email_address:
        biz_enq = (
            db.query(BusinessEnquiry)
            .filter(
                (BusinessEnquiry.email_address == enquiry.email_address)
                | (BusinessEnquiry.mobile_number == enquiry.mobile_number)
            )
            .order_by(BusinessEnquiry.created_at.desc())
            .first()
        )

    company = enquiry.company_name or (org.name if org else None) or "Company"
    address = enquiry.company_address or (getattr(org, "address", "") or "")
    contact = enquiry.contact_name or (current_user.name if current_user else "Client")
    email = enquiry.email_address or (current_user.email if current_user else "")
    phone = enquiry.mobile_number or (getattr(org, "contact_phone", "") or "")

    note = f"Switched to Custom (Pay as you go) from {prev_tier or 'Subscription'}"
    is_rejected = (enquiry.status or "").upper() == "REJECTED" and not is_new_submission

    if not biz_enq:
        biz_enq = BusinessEnquiry(
            account_type=enquiry.account_type or "COMPANY",
            company_name=company,
            contact_name=contact,
            mobile_number=phone,
            email_address=email,
            company_address=address,
            use_case="Custom Plan Switch",
            expected_minutes="Pay as you go",
            preferred_languages="Telugu, English",
            source_page="Subscription Custom Plan Request",
            status="REJECTED" if is_rejected else "PENDING",
            admin_notes=note,
            converted_organization_id=org_id,
        )
        db.add(biz_enq)
    else:
        biz_enq.account_type = enquiry.account_type or biz_enq.account_type or "COMPANY"
        if company:
            biz_enq.company_name = company
        if contact:
            biz_enq.contact_name = contact
        if email:
            biz_enq.email_address = email
        if phone:
            biz_enq.mobile_number = phone
        if address:
            biz_enq.company_address = address
        if is_rejected:
            biz_enq.status = "REJECTED"
            if enquiry and (enquiry.status or "").upper() != "REJECTED":
                enquiry.status = "REJECTED"
                enquiry.admin_notes = biz_enq.admin_notes or "Custom request rejected by administrator."
                if org and bool(getattr(org, "is_access_approved", False)):
                    restore_plan = None
                    for entry in reversed(list(getattr(enquiry, "plan_history", None) or [])):
                        if not isinstance(entry, dict):
                            continue
                        if str(entry.get("event") or "").lower() == "activated":
                            restore_plan = entry.get("plan")
                            break
                    if restore_plan:
                        apply_plan_entitlements(org, resolve_plan_key(restore_plan))
                        enquiry.selected_plan = str(restore_plan)
                    if (getattr(org, "subscription_status", None) or "").upper() not in ("EXPIRED", "PLAN_EXPIRED"):
                        org.subscription_status = "ACTIVE"
        else:
            biz_enq.status = "PENDING"
            biz_enq.admin_notes = note
            biz_enq.reviewed_by = None
            biz_enq.reviewed_at = None
            biz_enq.updated_at = datetime.now(timezone.utc)
        biz_enq.converted_organization_id = org_id
        biz_enq.source_page = "Subscription Custom Plan Request"

    return biz_enq


def sync_subscription_request_from_custom(
    db: Session,
    enquiry: SubscriptionEnquiry,
    org: Optional[Organization] = None,
    current_user: Optional[User] = None,
    target_plan_key: str = "GROWTH",
) -> None:
    """When a client currently on Custom requests a subscription plan (Starter/Growth/Business),
    ensure that request moves to Subscription access.
    """
    p_name = _display_plan_name(target_plan_key)
    p_amt = trusted_price_label(target_plan_key)
    enquiry.selected_plan = p_name
    enquiry.subscription_amount = p_amt
    enquiry.status = "PENDING"
    enquiry.admin_notes = f"Requested switch from Custom (Pay as you go) to {p_name}"

    org_id = org.id if org else enquiry.organization_id
    if org_id:
        biz_enq = (
            db.query(BusinessEnquiry)
            .filter(BusinessEnquiry.converted_organization_id == org_id)
            .order_by(BusinessEnquiry.created_at.desc())
            .first()
        )
        if biz_enq and (biz_enq.status or "").upper() == "PENDING":
            biz_enq.status = "CONVERTED"
            biz_enq.admin_notes = (
                f"{biz_enq.admin_notes or ''}\nClient requested switch to subscription plan {p_name}"
            ).strip()


@router.post("")
def submit_subscription_enquiry(
    payload: EnquirySubmitRequest,
    db: Session = Depends(get_db),
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    """Submit or update a subscription access request enquiry."""
    acc_type = (payload.account_type or payload.entity_type or "COMPANY").upper()
    if acc_type not in ("COMPANY", "INDIVIDUAL"):
        acc_type = "COMPANY"

    email = (payload.email_address or payload.email or "").strip().lower()
    if not email or not _is_valid_email(email):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A valid email address is required.",
        )

    phone = _clean_phone(payload.mobile_number or payload.mobile)
    if not phone or len(re.sub(r"\D", "", phone)) < 7:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A valid mobile number is required (min 7 digits).",
        )

    company_name = (payload.company_name or "").strip()
    company_address = (payload.company_address or payload.address or "").strip()
    contact_name = (payload.contact_name or "").strip()

    if acc_type == "COMPANY":
        if not company_name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Company name is required for company accounts.",
            )
        if not company_address:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Business address is required for company accounts.",
            )
        if not contact_name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Authorized signatory name is required for company accounts.",
            )
    else:  # INDIVIDUAL
        if not contact_name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Full name is required for individual accounts.",
            )
        if not company_address:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Address is required for individual accounts.",
            )

    # Resolve linked user and org from bearer token if logged in
    org_id: Optional[str] = None
    user_id: Optional[str] = None
    org_plan_hint: Optional[str] = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ", 1)[1].strip()
        decoded = decode_access_token(token)
        if decoded:
            user_id = decoded.get("sub")
            # JWT claim is organization_id (create_access_token); keep org_id as alias
            org_id = decoded.get("organization_id") or decoded.get("org_id")

    # Always resolve org from the user row when possible (token claim may be missing)
    linked_user: Optional[User] = None
    if user_id:
        linked_user = db.query(User).filter(User.id == user_id).first()
        if linked_user and not org_id:
            org_id = linked_user.organization_id
    if not user_id:
        linked_user = db.query(User).filter(User.email == email).first()
        if linked_user:
            user_id = linked_user.id
            org_id = linked_user.organization_id

    org = None
    if org_id:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if org:
            org_plan_hint = org.plan_tier
    if org is None and linked_user and linked_user.organization_id:
        org = db.query(Organization).filter(Organization.id == linked_user.organization_id).first()
        if org:
            org_id = org.id
            org_plan_hint = org.plan_tier

    from app.services.plan_quota_service import is_payg_org, is_subscription_org

    # Strict: one email → one client account (allow the logged-in user's own email)
    assert_unique_client_email(
        db,
        email,
        exclude_user_id=linked_user.id if linked_user else None,
        exclude_org_id=org.id if org else None,
    )

    # Prefer open/pending enquiry; otherwise reuse latest row for this org/user
    # (activated / expired clients re-subscribe via the same enquiry).
    existing_enq = None
    open_statuses = ("PENDING", "UNDER_REVIEW", "PLAN_EXPIRED", "EXPIRED")
    if org_id:
        existing_enq = (
            db.query(SubscriptionEnquiry)
            .filter(
                SubscriptionEnquiry.organization_id == org_id,
                SubscriptionEnquiry.status.in_(list(open_statuses)),
            )
            .order_by(SubscriptionEnquiry.created_at.desc())
            .first()
        )
        if existing_enq is None:
            existing_enq = (
                db.query(SubscriptionEnquiry)
                .filter(SubscriptionEnquiry.organization_id == org_id)
                .order_by(SubscriptionEnquiry.created_at.desc())
                .first()
            )
    elif user_id:
        existing_enq = (
            db.query(SubscriptionEnquiry)
            .filter(
                SubscriptionEnquiry.user_id == user_id,
                SubscriptionEnquiry.status.in_(list(open_statuses)),
            )
            .order_by(SubscriptionEnquiry.created_at.desc())
            .first()
        )
        if existing_enq is None:
            existing_enq = (
                db.query(SubscriptionEnquiry)
                .filter(SubscriptionEnquiry.user_id == user_id)
                .order_by(SubscriptionEnquiry.created_at.desc())
                .first()
            )

    already_approved = bool(org and getattr(org, "is_access_approved", False))

    # Completed PENDING request is locked — no plan change / second submit
    if enquiry_is_locked_pending(existing_enq):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_PENDING_LOCKED_DETAIL,
        )

    # Authoritative plan + price (ignore client amount).
    plan_key = resolve_plan_key(
        payload.plan_tier
        or payload.selected_plan
        or payload.plan_name
        or org_plan_hint
        or "GROWTH"
    )
    plan_name = _display_plan_name(plan_key)
    amount = trusted_price_label(plan_key)

    # Active (non-expired): upgrades only — no same plan, no downgrade
    if already_approved and org:
        from app.services.plan_quota_service import is_subscription_calling_expired
        from app.services.subscription_plans import is_plan_upgrade, plan_rank

        current_key = resolve_plan_key(org.plan_tier or org_plan_hint)
        if not is_subscription_calling_expired(org):
            if current_key != "CUSTOM" and plan_key != "CUSTOM":
                if plan_key == current_key:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Your {_display_plan_name(current_key)} plan is already active. "
                            "Choose a higher plan to upgrade, or renew after it expires."
                        ),
                    )
                if not is_plan_upgrade(current_key, plan_key):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"While {_display_plan_name(current_key)} is active you can only upgrade "
                            f"to a higher plan"
                            + (
                                " (Business)."
                                if plan_rank(current_key) == 2
                                else " (Growth or Business)."
                                if plan_rank(current_key) == 1
                                else ". Wait until it expires to change plans."
                            )
                        ),
                    )

    address_value = company_address  # used for both company business address and individual address

    if existing_enq:
        prev_status = (existing_enq.status or "").upper()
        existing_enq.account_type = acc_type
        existing_enq.company_name = company_name if acc_type == "COMPANY" else None
        existing_enq.contact_name = contact_name
        existing_enq.mobile_number = phone
        existing_enq.email_address = email
        existing_enq.company_address = address_value
        existing_enq.selected_plan = plan_name
        existing_enq.subscription_amount = amount
        existing_enq.billing_period = payload.billing_period or "Monthly"
        if org_id and not existing_enq.organization_id:
            existing_enq.organization_id = org_id
        if user_id and not existing_enq.user_id:
            existing_enq.user_id = user_id
        # Re-subscription / plan change: queue for admin again, but never lock CRM
        # for tenants that were already activated.
        # History keeps only activated / expired (written on admin activate + auto-expire).
        if already_approved or prev_status in (
            "ACTIVATE",
            "APPROVED",
            "ACTIVE",
            "ACTIVATED",
            "PLAN_EXPIRED",
            "EXPIRED",
            "REJECTED",
        ):
            existing_enq.status = "PENDING"
            existing_enq.admin_notes = None
        enquiry = existing_enq
    else:
        enquiry = SubscriptionEnquiry(
            organization_id=org_id,
            user_id=user_id,
            account_type=acc_type,
            company_name=company_name if acc_type == "COMPANY" else None,
            contact_name=contact_name,
            mobile_number=phone,
            email_address=email,
            company_address=address_value,
            selected_plan=plan_name,
            subscription_amount=amount,
            billing_period=payload.billing_period or "Monthly",
            status="PENDING",
            plan_history=[],  # filled with activated / expired only
        )
        db.add(enquiry)

    # If linked to an organization, update organization contact information
    if org:
        if acc_type == "COMPANY" and company_name:
            org.name = company_name
        if address_value:
            org.address = address_value
        org.contact_name = contact_name
        org.contact_phone = phone
        org.contact_email = email
        # Prefer plan on the enquiry for admin review. Already-live tenants keep their
        # current entitlements until Activate — never wipe CRM data on submit.
        from app.services.plan_quota_service import apply_subscription_plan, is_subscription_org

        if not already_approved:
            if not is_subscription_org(org):
                apply_subscription_plan(org, plan_key)
            else:
                org.plan_tier = plan_key
            org.subscription_status = "PENDING_APPROVAL"
            org.is_access_approved = False
        # already_approved: leave plan_tier / permissions / CRM rows untouched until Activate

    if plan_key == "CUSTOM":
        sync_custom_subscription_to_business_enquiry(
            db, enquiry, org=org, current_user=linked_user, is_new_submission=True
        )
    elif org and resolve_plan_key(getattr(org, "plan_tier", None)) == "CUSTOM":
        sync_subscription_request_from_custom(
            db, enquiry, org=org, current_user=linked_user, target_plan_key=plan_key
        )

    db.commit()
    db.refresh(enquiry)

    msg = (
        "Plan change submitted. Your CRM stays available; admin will apply the new subscription."
        if already_approved
        else "Subscription access request submitted successfully. Our team will verify and activate your workspace."
    )
    return {
        "success": True,
        "message": msg,
        "enquiry_id": enquiry.id,
        "status": enquiry.status,
        "selected_plan": plan_name,
        "subscription_amount": amount,
    }


class PlanChangeRequest(BaseModel):
    plan_tier: Optional[str] = None
    selected_plan: Optional[str] = None
    plan_name: Optional[str] = None


@router.patch("/my-plan")
def change_my_subscription_plan(
    payload: PlanChangeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Queue / update preferred Starter / Growth / Business plan.

    First-time shells: updates org.plan_tier for the access form.
    Already-active tenants: only updates the enquiry preference — entitlements and
    all CRM data stay on the current plan until admin Activate. Never deletes data.
    """
    from app.services.plan_quota_service import apply_subscription_plan, is_payg_org, is_subscription_org

    org = current_user.organization
    if org is None and current_user.organization_id:
        org = db.query(Organization).filter(Organization.id == current_user.organization_id).first()
    if org is None:
        raise HTTPException(status_code=404, detail="Organization not found")

    plan_key = resolve_plan_key(
        payload.plan_tier or payload.selected_plan or payload.plan_name or org.plan_tier
    )
    plan_name = _display_plan_name(plan_key)
    amount = trusted_price_label(plan_key)

    enquiry = (
        db.query(SubscriptionEnquiry)
        .filter(SubscriptionEnquiry.organization_id == org.id)
        .order_by(SubscriptionEnquiry.created_at.desc())
        .first()
    )
    if enquiry is None:
        enquiry = (
            db.query(SubscriptionEnquiry)
            .filter(SubscriptionEnquiry.user_id == current_user.id)
            .order_by(SubscriptionEnquiry.created_at.desc())
            .first()
        )

    approved = bool(getattr(org, "is_access_approved", False))
    sub_status = (getattr(org, "subscription_status", None) or "").upper()

    # Locked while a completed request is awaiting admin (first-time or upgrade)
    if enquiry_is_locked_pending(enquiry):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_PENDING_LOCKED_DETAIL,
        )

    # Active window: upgrades only (Starter→Growth/Business, Growth→Business, Business→Custom)
    if approved:
        from app.services.plan_quota_service import is_subscription_calling_expired
        from app.services.subscription_plans import is_plan_upgrade, plan_rank

        current_key = resolve_plan_key(org.plan_tier)
        if not is_subscription_calling_expired(org):
            if current_key != "CUSTOM" and plan_key != "CUSTOM":
                if plan_key == current_key:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Your {_display_plan_name(current_key)} plan is already active. "
                            "Choose a higher plan to upgrade, or renew after it expires."
                        ),
                    )
                if not is_plan_upgrade(current_key, plan_key):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"While {_display_plan_name(current_key)} is active you can only upgrade "
                            f"to a higher plan"
                            + (
                                " (Business or Custom)."
                                if plan_rank(current_key) == 2
                                else " (Growth, Business, or Custom)."
                                if plan_rank(current_key) == 1
                                else " (Custom). Wait until it expires to change plans."
                            )
                        ),
                    )

    # Heal mis-stamped signup shells so they stay on the subscription path
    if not is_subscription_org(org):
        apply_subscription_plan(org, plan_key)

    if enquiry:
        enquiry.selected_plan = plan_name
        enquiry.subscription_amount = amount
        if not enquiry.organization_id:
            enquiry.organization_id = org.id
        if not enquiry.user_id:
            enquiry.user_id = current_user.id

    if approved:
        # Queue preferred plan on the enquiry only. Do NOT rewrite entitlements yet —
        # admin Activate applies the new plan. Existing CRM data always stays intact.
        from app.services.plan_quota_service import is_subscription_calling_expired

        if enquiry:
            enquiry.selected_plan = plan_name
            enquiry.subscription_amount = amount
            if (enquiry.status or "").upper() in (
                "ACTIVATE",
                "APPROVED",
                "ACTIVE",
                "ACTIVATED",
                "PLAN_EXPIRED",
                "EXPIRED",
                "REJECTED",
            ):
                enquiry.status = "PENDING"
                enquiry.admin_notes = None
        if is_subscription_calling_expired(org):
            org.subscription_status = "EXPIRED"
            message = (
                f"Re-subscription request for {plan_name} submitted. "
                "CRM stays open; all existing data is preserved. Admin will renew calling."
            )
        else:
            message = (
                f"Upgrade request for {plan_name} submitted. "
                "Your current plan and all CRM data stay active until admin Activate."
            )
    else:
        org.plan_tier = plan_key
        message = f"Selected plan updated to {plan_name}. Admin will activate on this plan."

    if plan_key == "CUSTOM":
        sync_custom_subscription_to_business_enquiry(
            db, enquiry, org=org, current_user=current_user, is_new_submission=True
        )
    elif org and resolve_plan_key(getattr(org, "plan_tier", None)) == "CUSTOM":
        sync_subscription_request_from_custom(
            db, enquiry, org=org, current_user=current_user, target_plan_key=plan_key
        )

    db.commit()
    if enquiry:
        db.refresh(enquiry)
    db.refresh(org)

    return {
        "success": True,
        "message": message,
        "plan_tier": plan_key,
        "selected_plan": plan_name,
        "subscription_amount": amount,
        "is_access_approved": approved,
        "enquiry_id": enquiry.id if enquiry else None,
        "enquiry_status": enquiry.status if enquiry else None,
    }


@router.get("/my-status")
def get_my_enquiry_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Retrieve the current user's organization approval and enquiry status."""
    org = current_user.organization
    enquiry = None
    if current_user.organization_id:
        enquiry = (
            db.query(SubscriptionEnquiry)
            .filter(SubscriptionEnquiry.organization_id == current_user.organization_id)
            .order_by(SubscriptionEnquiry.created_at.desc())
            .first()
        )
    if enquiry is None:
        enquiry = (
            db.query(SubscriptionEnquiry)
            .filter(SubscriptionEnquiry.user_id == current_user.id)
            .order_by(SubscriptionEnquiry.created_at.desc())
            .first()
        )
    # Heal orphan enquiries created before organization_id was stamped from JWT
    if enquiry and current_user.organization_id and not enquiry.organization_id:
        enquiry.organization_id = current_user.organization_id
        db.commit()
        db.refresh(enquiry)

    # Live plan on the org wins when approved (upgrade drafts stay on enquiry.selected_plan)
    org_plan = getattr(org, "plan_tier", None) if org else None
    plan_key = resolve_plan_key(
        org_plan
        or (enquiry.selected_plan if enquiry else None)
        or "GROWTH"
    )
    plan_name = _display_plan_name(plan_key)
    amount = trusted_price_label(plan_key)
    status_raw = (getattr(org, "subscription_status", None) or "").upper() if org else ""
    if status_raw in ("PENDING_APPROVAL", "REJECTED", "PENDING"):
        approved = False
    elif org is None:
        approved = True
    else:
        raw_approved = getattr(org, "is_access_approved", None)
        approved = True if raw_approved is None else bool(raw_approved)

    # Canonical enquiry status: PENDING | ACTIVATE | REJECTED | PLAN_EXPIRED
    enquiry_status = "ACTIVATE" if approved else "PENDING"
    calling_expired = False
    if org:
        from app.services.plan_quota_service import is_subscription_calling_expired

        calling_expired = bool(is_subscription_calling_expired(org))
    if enquiry:
        st = (enquiry.status or "PENDING").strip().upper().replace("-", "_")
        if st in ("APPROVED", "ACTIVE", "ACTIVATED"):
            enquiry_status = "ACTIVATE"
        elif st in ("UNDER_REVIEW",):
            enquiry_status = "PENDING"
        elif st in ("EXPIRED", "PLAN_EXPIRED"):
            enquiry_status = "PLAN_EXPIRED"
        elif st in ("REJECTED",):
            enquiry_status = "REJECTED"
        elif st in ("PENDING", "ACTIVATE", "PLAN_EXPIRED"):
            enquiry_status = st
        # Live 30-day window → Plan Expired (CRM stays open; calling blocked elsewhere)
        if enquiry_status == "ACTIVATE" and calling_expired:
            enquiry_status = "PLAN_EXPIRED"
            if (enquiry.status or "").upper() != "PLAN_EXPIRED":
                enquiry.status = "PLAN_EXPIRED"
                _append_plan_history(
                    enquiry,
                    plan=plan_name,
                    amount=amount,
                    event="expired",
                )
                db.commit()
    elif approved and calling_expired:
        enquiry_status = "PLAN_EXPIRED"

    # Check if there is a linked custom business enquiry
    biz_custom = None
    if current_user.organization_id:
        biz_custom = (
            db.query(BusinessEnquiry)
            .filter(BusinessEnquiry.converted_organization_id == current_user.organization_id)
            .order_by(BusinessEnquiry.created_at.desc())
            .first()
        )
    if not biz_custom and current_user.email:
        biz_custom = (
            db.query(BusinessEnquiry)
            .filter(BusinessEnquiry.email_address == current_user.email)
            .order_by(BusinessEnquiry.created_at.desc())
            .first()
        )

    if biz_custom:
        biz_st = (biz_custom.status or "").upper()
        if (enquiry and (enquiry.status or "").upper() in ("PENDING", "UNDER_REVIEW")) or biz_st == "PENDING":
            enquiry_status = "PENDING"
            if enquiry:
                enquiry.status = "PENDING"
                if "custom" not in (enquiry.selected_plan or "").lower():
                    enquiry.selected_plan = "Custom (Pay as you go)"
        elif biz_st == "REJECTED":
            enquiry_status = "REJECTED"
            if enquiry and (enquiry.status or "").upper() != "REJECTED":
                enquiry.status = "REJECTED"
                if biz_custom.admin_notes and not enquiry.admin_notes:
                    enquiry.admin_notes = biz_custom.admin_notes
                db.commit()

    return {
        "is_access_approved": approved,
        "subscription_status": (
            "EXPIRED"
            if calling_expired
            else getattr(org, "subscription_status", "ACTIVE")
        ),
        "subscription_expired": calling_expired,
        "plan_tier": plan_key,
        "enquiry": {
            "id": enquiry.id if enquiry else None,
            "account_type": enquiry.account_type if enquiry else "COMPANY",
            "company_name": enquiry.company_name if enquiry else (org.name if org else None),
            "contact_name": enquiry.contact_name if enquiry else current_user.name,
            "mobile_number": enquiry.mobile_number if enquiry else "",
            "email_address": enquiry.email_address if enquiry else current_user.email,
            "company_address": enquiry.company_address if enquiry else (getattr(org, "address", "") or ""),
            "selected_plan": (enquiry.selected_plan if enquiry and enquiry.selected_plan else plan_name),
            "subscription_amount": (
                enquiry.subscription_amount
                if enquiry and enquiry.subscription_amount
                else amount
            ),
            "billing_period": enquiry.billing_period if enquiry else "Monthly",
            "status": enquiry_status,
            "admin_notes": enquiry.admin_notes if enquiry else None,
            "created_at": enquiry.created_at.isoformat() if enquiry and enquiry.created_at else None,
            "reviewed_at": enquiry.reviewed_at.isoformat() if enquiry and enquiry.reviewed_at else None,
            "reviewed_by": enquiry.reviewed_by if enquiry else None,
        },
    }
