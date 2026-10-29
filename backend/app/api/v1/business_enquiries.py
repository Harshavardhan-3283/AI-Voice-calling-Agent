"""Public landing-page business enquiry endpoints (no auth)."""
from __future__ import annotations

import logging
import re
import time
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db, sanitized_database_identity
from app.models.models import BusinessEnquiry

router = APIRouter(tags=["Business Enquiries"])
logger = logging.getLogger(__name__)


class BusinessEnquirySubmitRequest(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    company_name: Optional[str] = None
    business_name: Optional[str] = None
    business_address: Optional[str] = None
    address: Optional[str] = None
    contact_name: Optional[str] = None
    full_name: Optional[str] = None
    fullName: Optional[str] = None
    mobile_number: Optional[str] = None
    mobileNumber: Optional[str] = None
    email_address: Optional[str] = None
    business_email: Optional[str] = None
    businessEmail: Optional[str] = None
    workEmail: Optional[str] = None
    monthly_lead_volume: Optional[Any] = None
    monthlyLeadVolume: Optional[Any] = None
    source_page: Optional[str] = None
    sourcePage: Optional[str] = None
    # Honeypot — bots fill this; humans leave empty
    hp_company: Optional[str] = Field(default=None, alias="_hp_company")


def _clean_phone(raw: Optional[str]) -> str:
    if not raw:
        return ""
    return re.sub(r"[^\d+]", "", str(raw).strip())


def _valid_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$", email.strip()))


def _parse_lead_volume(raw: Any) -> int:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        raise ValueError("Monthly calling minutes is required")
    if isinstance(raw, bool):
        raise ValueError("Monthly calling minutes must be a positive whole number")
    if isinstance(raw, float):
        if not raw.is_integer() or raw <= 0:
            raise ValueError("Monthly calling minutes must be a positive whole number")
        return int(raw)
    if isinstance(raw, int):
        if raw <= 0:
            raise ValueError("Monthly calling minutes must be a positive whole number")
        return raw
    text = str(raw).strip().replace(",", "")
    if not re.fullmatch(r"[1-9]\d*", text):
        raise ValueError("Enter a valid positive whole number for monthly calling minutes")
    value = int(text)
    if value > 10_000_000:
        raise ValueError("Monthly calling minutes value is too large")
    return value


def _request_id() -> str:
    return f"benqreq_{uuid.uuid4().hex[:12]}"


@router.post("")
def submit_business_enquiry(
    payload: BusinessEnquirySubmitRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Public endpoint — Book Free Setup Demo form. No authentication."""
    req_id = _request_id()
    db_id = sanitized_database_identity()

    # Honeypot: pretend success without storing
    if (payload.hp_company or "").strip():
        logger.info(
            "business_enquiry honeypot ignored request_id=%s db=%s",
            req_id,
            db_id,
        )
        return {
            "success": True,
            "message": "Your business enquiry has been submitted successfully. Our team will review your requirements and contact you soon.",
            "enquiry_id": f"enq_hp_{uuid.uuid4().hex[:8]}",
            "status": "PENDING",
            "request_id": req_id,
        }

    company = (payload.company_name or payload.business_name or "").strip()
    address = (payload.business_address or payload.address or "").strip()
    contact = (
        payload.contact_name or payload.full_name or payload.fullName or ""
    ).strip()
    phone = _clean_phone(payload.mobile_number or payload.mobileNumber)
    email = (
        payload.email_address
        or payload.business_email
        or payload.businessEmail
        or payload.workEmail
        or ""
    ).strip().lower()
    source = (payload.source_page or payload.sourcePage or "").strip() or None

    details: Dict[str, str] = {}
    if len(company) < 2:
        details["company_name"] = "Business / Company Name is required."
    if len(address) < 5:
        details["business_address"] = "Business Address is required."
    if len(contact) < 2:
        details["contact_name"] = "Contact Person Name is required."
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 7 or len(digits) > 15:
        details["mobile_number"] = "Please enter a valid mobile number (7–15 digits)."
    if not email or not _valid_email(email):
        details["email_address"] = "Please provide a valid business email address."
    lead_volume = 0
    try:
        lead_volume = _parse_lead_volume(
            payload.monthly_lead_volume
            if payload.monthly_lead_volume is not None
            else payload.monthlyLeadVolume
        )
    except ValueError as exc:
        details["monthly_lead_volume"] = str(exc)

    if details:
        first = next(iter(details.values()))
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=first,
        )

    # Soft duplicate guard: same email+phone within 10 minutes
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=10)
    recent = (
        db.query(BusinessEnquiry)
        .filter(
            BusinessEnquiry.email_address == email,
            BusinessEnquiry.mobile_number == phone,
            BusinessEnquiry.created_at >= cutoff,
        )
        .order_by(BusinessEnquiry.created_at.desc())
        .first()
    )
    if recent:
        logger.info(
            "business_enquiry duplicate_short_circuit request_id=%s enquiry_id=%s "
            "transaction=reuse_existing db=%s",
            req_id,
            recent.id,
            db_id,
        )
        return {
            "success": True,
            "message": "Your business enquiry has been submitted successfully. Our team will review your requirements and contact you soon.",
            "enquiry_id": recent.id,
            "status": recent.status,
            "duplicate": True,
            "request_id": req_id,
        }

    enquiry_id = f"BENQ-{int(time.time())}-{uuid.uuid4().hex[:4].upper()}"
    enquiry = BusinessEnquiry(
        id=enquiry_id,
        company_name=company,
        business_address=address,
        contact_name=contact,
        mobile_number=phone,
        email_address=email,
        monthly_lead_volume=lead_volume,
        status="PENDING",
        source_page=source[:512] if source else None,
    )
    db.add(enquiry)
    try:
        db.commit()
        db.refresh(enquiry)
        # Durable check: expire session cache and re-read from the same engine/DB
        db.expire_all()
        persisted = (
            db.query(BusinessEnquiry)
            .filter(BusinessEnquiry.id == enquiry_id)
            .one_or_none()
        )
        if persisted is None or (persisted.status or "").upper() != "PENDING":
            logger.error(
                "business_enquiry commit_missing_row request_id=%s enquiry_id=%s db=%s",
                req_id,
                enquiry_id,
                db_id,
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Could not save enquiry. Please try again.",
            )
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        logger.exception(
            "business_enquiry commit_failed request_id=%s enquiry_id=%s db=%s",
            req_id,
            enquiry_id,
            db_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not save enquiry. Please try again.",
        )

    logger.info(
        "business_enquiry committed request_id=%s enquiry_id=%s status=%s "
        "transaction=committed db=%s",
        req_id,
        persisted.id,
        persisted.status,
        db_id,
    )

    return {
        "success": True,
        "message": "Your business enquiry has been submitted successfully. Our team will review your requirements and contact you soon.",
        "enquiry_id": persisted.id,
        "enquiryId": persisted.id,
        "status": persisted.status,
        "request_id": req_id,
    }
