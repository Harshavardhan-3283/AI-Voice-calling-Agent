from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_client_org_id, get_current_user
from app.models.models import Organization, User, AuditLog, ClientPaymentPeriod
from app.schemas.schemas import OrganizationOut, UserOut

router = APIRouter()


@router.get("/organization", response_model=OrganizationOut)
def get_organization(
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    return org


@router.get("/users", response_model=List[UserOut])
def get_users(
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    users = db.query(User).filter(User.organization_id == org_id).all()
    return users


@router.get("/audit-logs")
def get_audit_logs(
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.organization_id == org_id)
        .order_by(AuditLog.created_at.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": l.id,
            "user_name": l.user_name,
            "action": l.action,
            "module": l.module,
            "details": l.details,
            "created_at": l.created_at,
        }
        for l in logs
    ]


@router.get("/payment-periods")
def list_my_payment_periods(
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
) -> List[Dict[str, Any]]:
    """Client-scoped read of billing period payment status (admin writes via /company)."""
    rows = (
        db.query(ClientPaymentPeriod)
        .filter(ClientPaymentPeriod.organization_id == org_id)
        .order_by(ClientPaymentPeriod.updated_at.desc())
        .limit(200)
        .all()
    )
    return [
        {
            "id": r.id,
            "organization_id": r.organization_id,
            "period_mode": r.period_mode,
            "period_key": r.period_key,
            "status": r.status,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        }
        for r in rows
    ]
