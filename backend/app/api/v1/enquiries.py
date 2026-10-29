"""Client and public subscription enquiry endpoints."""
from __future__ import annotations

import re
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.models import Organization, SubscriptionEnquiry, User
from app.services.auth_service import decode_access_token
from app.services.subscription_plans import (
    get_plan,
    resolve_plan_key,
    trusted_price_label,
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

    # Authoritative plan + price (ignore client amount)
    plan_key = resolve_plan_key(
        org_plan_hint
        or payload.plan_tier
        or payload.selected_plan
        or payload.plan_name
        or "GROWTH"
    )
    plan_name = _display_plan_name(plan_key)
    amount = trusted_price_label(plan_key)

    # Check for existing pending enquiry to prevent duplicates
    existing_enq = None
    if org_id:
        existing_enq = (
            db.query(SubscriptionEnquiry)
            .filter(
                SubscriptionEnquiry.organization_id == org_id,
                SubscriptionEnquiry.status.in_(["PENDING", "UNDER_REVIEW", "PLAN_EXPIRED"]),
            )
            .order_by(SubscriptionEnquiry.created_at.desc())
            .first()
        )
    elif user_id:
        existing_enq = (
            db.query(SubscriptionEnquiry)
            .filter(
                SubscriptionEnquiry.user_id == user_id,
                SubscriptionEnquiry.status.in_(["PENDING", "UNDER_REVIEW", "PLAN_EXPIRED"]),
            )
            .order_by(SubscriptionEnquiry.created_at.desc())
            .first()
        )

    address_value = company_address  # used for both company business address and individual address

    if existing_enq:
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
        # Keep plan association; do NOT activate or grant entitlements on submit
        org.plan_tier = plan_key
        org.subscription_status = "PENDING_APPROVAL"
        org.is_access_approved = False

    db.commit()
    db.refresh(enquiry)

    return {
        "success": True,
        "message": "Subscription access request submitted successfully. Our team will verify and activate your workspace.",
        "enquiry_id": enquiry.id,
        "status": enquiry.status,
        "selected_plan": plan_name,
        "subscription_amount": amount,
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

    plan_key = resolve_plan_key(
        (enquiry.selected_plan if enquiry else None)
        or (getattr(org, "plan_tier", None) if org else None)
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
        if enquiry_status == "ACTIVATE" and org:
            from app.services.plan_quota_service import is_subscription_calling_expired

            if is_subscription_calling_expired(org):
                enquiry_status = "PLAN_EXPIRED"
                if (enquiry.status or "").upper() != "PLAN_EXPIRED":
                    enquiry.status = "PLAN_EXPIRED"
                    db.commit()

    return {
        "is_access_approved": approved,
        "subscription_status": getattr(org, "subscription_status", "ACTIVE"),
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
