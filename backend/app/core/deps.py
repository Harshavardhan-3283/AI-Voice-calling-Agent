"""FastAPI dependencies for authenticated client and admin portal requests."""
from __future__ import annotations

from typing import Optional

from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.models import AdminUser, Organization, User
from app.services.auth_service import decode_access_token

_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(credentials.credentials)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if payload.get("type") == "admin_access":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin token cannot access client portal APIs",
        )

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    # Deactivated clients retain read access to historical records; outbound calling
    # is blocked in lead_orchestrator / form submit — do not hard-block auth here.
    return user


def get_current_user_optional(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Optional[User]:
    if not credentials or not credentials.credentials:
        return None
    try:
        return get_current_user(credentials=credentials, db=db)
    except HTTPException:
        return None


def get_current_admin(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: Session = Depends(get_db),
) -> AdminUser:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(credentials.credentials)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired admin token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if payload.get("type") != "admin_access":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )

    admin_id = payload.get("sub")
    if not admin_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    admin = db.query(AdminUser).filter(AdminUser.id == admin_id).first()
    if not admin:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Admin not found")
    if (admin.status or "").upper() != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin account deactivated")

    return admin


def _resolve_user_org(current_user: User) -> Optional[Organization]:
    org = current_user.organization
    if org is not None:
        return org
    if not current_user.organization_id:
        return None
    try:
        from sqlalchemy.orm import object_session

        sess = object_session(current_user)
        if sess is not None:
            return sess.query(Organization).filter(
                Organization.id == current_user.organization_id
            ).first()
    except Exception:
        return None
    return None


def require_client_org_id(
    current_user: User = Depends(get_current_user),
    organization_id: Optional[str] = Query(
        None,
        description="Ignored for clients — always scoped to the authenticated organization",
    ),
) -> str:
    """
    Force tenant isolation: organization comes from the JWT, never from the client.
    Spoofed organization_id values for another tenant are rejected.
    Also blocks operational CRM APIs until subscription access is approved.
    """
    token_org = current_user.organization_id
    if organization_id and organization_id not in ("ALL", "", token_org):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot access another client's organization data",
        )
    org = _resolve_user_org(current_user)
    if org and not getattr(org, "is_access_approved", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Subscription access pending administrator approval. Operational actions are locked until your access request is approved.",
        )
    return token_org


def require_approved_access(
    current_user: User = Depends(get_current_user),
) -> User:
    """Enforces that the user's organization has been approved by an administrator for operational actions."""
    org = _resolve_user_org(current_user)
    if org and not getattr(org, "is_access_approved", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Subscription access pending administrator approval. Operational actions are locked until your access request is approved.",
        )
    return current_user

