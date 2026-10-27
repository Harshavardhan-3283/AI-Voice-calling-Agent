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
from app.services.firestore_service import firestore_service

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
    subscription_amount: Optional[str] = "₹7,999"
    plan_amount: Optional[str] = None
    billing_period: Optional[str] = "Monthly"


def _clean_phone(p: Optional[str]) -> str:
    if not p:
        return ""
    return re.sub(r"[^\d+]", "", p.strip())


def _is_valid_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()))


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
                detail="Company address is required for company accounts.",
            )
        if not contact_name:
            contact_name = company_name
    else:  # INDIVIDUAL
        if not contact_name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Full name is required for individual accounts.",
            )

    # Resolve linked user and org from bearer token if logged in
    org_id: Optional[str] = None
    user_id: Optional[str] = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ", 1)[1].strip()
        decoded = decode_access_token(token)
        if decoded:
            user_id = decoded.get("sub")
            org_id = decoded.get("org_id")

    # If no token, check if user exists by email
    if not user_id:
        existing_user = db.query(User).filter(User.email == email).first()
        if existing_user:
            user_id = existing_user.id
            org_id = existing_user.organization_id

    # Check for existing pending enquiry to prevent duplicates
    existing_enq = None
    if org_id:
        existing_enq = (
            db.query(SubscriptionEnquiry)
            .filter(
                SubscriptionEnquiry.organization_id == org_id,
                SubscriptionEnquiry.status.in_(["PENDING", "UNDER_REVIEW"]),
            )
            .order_by(SubscriptionEnquiry.created_at.desc())
            .first()
        )
    elif user_id:
        existing_enq = (
            db.query(SubscriptionEnquiry)
            .filter(
                SubscriptionEnquiry.user_id == user_id,
                SubscriptionEnquiry.status.in_(["PENDING", "UNDER_REVIEW"]),
            )
            .order_by(SubscriptionEnquiry.created_at.desc())
            .first()
        )

    plan_name = (payload.selected_plan or payload.plan_name or payload.plan_tier or "Growth").capitalize()
    amount = payload.subscription_amount or payload.plan_amount or "₹7,999"

    if existing_enq:
        existing_enq.account_type = acc_type
        existing_enq.company_name = company_name if acc_type == "COMPANY" else None
        existing_enq.contact_name = contact_name
        existing_enq.mobile_number = phone
        existing_enq.email_address = email
        existing_enq.company_address = company_address if acc_type == "COMPANY" else None
        existing_enq.selected_plan = plan_name
        existing_enq.subscription_amount = amount
        existing_enq.billing_period = payload.billing_period or "Monthly"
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
            company_address=company_address if acc_type == "COMPANY" else None,
            selected_plan=plan_name,
            subscription_amount=amount,
            billing_period=payload.billing_period or "Monthly",
            status="PENDING",
        )
        db.add(enquiry)

    # If linked to an organization, update organization contact information
    if org_id:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if org:
            if acc_type == "COMPANY" and company_name:
                org.name = company_name
            if company_address:
                org.address = company_address
            org.contact_name = contact_name
            org.contact_phone = phone
            org.contact_email = email

    db.commit()
    db.refresh(enquiry)

    # Sync to Cloud Firestore
    try:
        firestore_service.sync_enquiry_to_firestore(enquiry)
    except Exception:
        pass

    return {
        "success": True,
        "message": "Subscription access request submitted successfully. Our team will verify and activate your workspace.",
        "enquiry_id": enquiry.id,
        "status": enquiry.status,
    }


@router.get("/my-status")
def get_my_enquiry_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Retrieve the current user's organization approval and enquiry status."""
    org = current_user.organization
    enquiry = (
        db.query(SubscriptionEnquiry)
        .filter(SubscriptionEnquiry.organization_id == current_user.organization_id)
        .order_by(SubscriptionEnquiry.created_at.desc())
        .first()
    )

    return {
        "is_access_approved": getattr(org, "is_access_approved", True),
        "subscription_status": getattr(org, "subscription_status", "ACTIVE"),
        "plan_tier": getattr(org, "plan_tier", "GROWTH"),
        "enquiry": {
            "id": enquiry.id if enquiry else None,
            "account_type": enquiry.account_type if enquiry else "COMPANY",
            "company_name": enquiry.company_name if enquiry else (org.name if org else None),
            "contact_name": enquiry.contact_name if enquiry else current_user.name,
            "mobile_number": enquiry.mobile_number if enquiry else "",
            "email_address": enquiry.email_address if enquiry else current_user.email,
            "company_address": enquiry.company_address if enquiry else (getattr(org, "address", "") or ""),
            "selected_plan": enquiry.selected_plan if enquiry else "Growth",
            "subscription_amount": enquiry.subscription_amount if enquiry else "₹7,999",
            "billing_period": enquiry.billing_period if enquiry else "Monthly",
            "status": enquiry.status if enquiry else (
                "APPROVED" if getattr(org, "is_access_approved", True) else "PENDING"
            ),
            "admin_notes": enquiry.admin_notes if enquiry else None,
            "created_at": enquiry.created_at.isoformat() if (enquiry and enquiry.created_at) else None,
        } if enquiry else None,
    }
