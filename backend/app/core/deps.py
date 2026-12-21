"""FastAPI dependencies for authenticated client and admin portal requests."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db, set_rls_tenant_context
from app.models.models import AdminUser, Organization, User, UserSession
from app.services.auth_service import decode_access_token

_bearer = HTTPBearer(auto_error=False)


def _assert_session_active(db: Session, payload: dict) -> None:
    sid = payload.get("sid")
    if not sid:
        return
    sess = db.query(UserSession).filter(UserSession.id == sid).first()
    if not sess or sess.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    exp = sess.expires_at
    if exp is not None:
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= datetime.now(timezone.utc):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session expired. Please sign in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )


def get_current_user(
    request: Request = None,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated. Please sign in to continue.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(credentials.credentials)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_type = payload.get("type")
    if token_type == "mfa_challenge" or token_type not in ("access", "admin_access", None):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    _assert_session_active(db, payload)

    if token_type == "admin_access":
        admin_id = payload.get("sub")
        if not admin_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid administrator token.")
        admin = db.query(AdminUser).filter(AdminUser.id == admin_id).first()
        if not admin:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Administrator account not found.")
        if (admin.status or "").upper() != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This administrator account is deactivated. Please contact platform support.",
            )
        token_tv = payload.get("tv")
        if token_tv is not None and int(token_tv) != int(getattr(admin, "token_version", 1) or 1):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session invalidated. Please sign in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        # Admin acting on behalf of a client organization
        req_org_id = None
        if request is not None:
            req_org_id = (
                request.query_params.get("organization_id")
                or request.headers.get("x-organization-id")
                or request.headers.get("x-client-org-id")
            )

        target_org = None
        if req_org_id and req_org_id not in ("ALL", ""):
            target_org = db.query(Organization).filter(Organization.id == req_org_id).first()

        if not target_org:
            target_org = db.query(Organization).order_by(Organization.created_at.asc()).first()

        target_org_id = target_org.id if target_org else "default"

        # Check if an actual client user exists in this organization
        client_user = db.query(User).filter(User.organization_id == target_org_id).first()
        if client_user:
            set_rls_tenant_context(db, organization_id=target_org_id, bypass=True)
            return client_user

        set_rls_tenant_context(db, organization_id=target_org_id, bypass=True)
        return User(
            id=f"admin_{admin.id}",
            organization_id=target_org_id,
            name=admin.name,
            email=admin.email,
            role="SUPER_ADMIN",
        )

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session token. Please sign in again.")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account not found.")

    if (user.status or "ACTIVE").upper() != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is deactivated. Please contact your client Super Admin.",
        )

    token_tv = payload.get("tv")
    if token_tv is not None and int(token_tv) != int(getattr(user, "token_version", 1) or 1):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session invalidated. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    org = _resolve_user_org(user)
    if org is not None and (org.status or "ACTIVE").upper() != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User organization is deactivated. Please contact your platform administrator.",
        )

    set_rls_tenant_context(db, organization_id=user.organization_id, bypass=False)
    return user


def get_current_user_optional(
    request: Request = None,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Optional[User]:
    if not credentials or not credentials.credentials:
        return None
    try:
        return get_current_user(request=request, credentials=credentials, db=db)
    except HTTPException:
        return None


def get_current_admin(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: Session = Depends(get_db),
) -> AdminUser:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated as a platform administrator.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(credentials.credentials)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired administrator token. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if payload.get("type") != "admin_access":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges are required.",
        )
    _assert_session_active(db, payload)

    admin_id = payload.get("sub")
    if not admin_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid administrator token.")

    admin = db.query(AdminUser).filter(AdminUser.id == admin_id).first()
    if not admin:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Administrator account not found.")
    if (admin.status or "").upper() != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This administrator account is deactivated. Please contact platform support.",
        )
    token_tv = payload.get("tv")
    if token_tv is not None and int(token_tv) != int(getattr(admin, "token_version", 1) or 1):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Administrator session invalidated. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    set_rls_tenant_context(db, bypass=True)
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
    request: Request = None,
    current_user: User = Depends(get_current_user),
    organization_id: Optional[str] = Query(
        None,
        description="Ignored for clients — always scoped to the authenticated organization",
    ),
) -> str:
    """
    Force tenant isolation: organization comes from the JWT, never from the client.
    Spoofed organization_id values for another tenant are rejected.
    Platform admins with admin access tokens can access any specified organization.
    Also blocks operational CRM APIs until subscription access is approved.
    """
    token_header = request.headers.get("authorization", "") if request else ""
    if "Bearer " in token_header:
        try:
            raw_token = token_header.split("Bearer ", 1)[1].strip()
            payload = decode_access_token(raw_token)
            if payload.get("type") == "admin_access":
                if organization_id and organization_id not in ("ALL", ""):
                    return organization_id
                return current_user.organization_id
        except Exception:
            pass

    token_org = current_user.organization_id
    if (current_user.role or "").upper() in ("SUPER_ADMIN", "ADMIN") and str(current_user.id).startswith("admin_"):
        if organization_id and organization_id not in ("ALL", ""):
            return organization_id
        return token_org

    if organization_id and organization_id not in ("ALL", "", token_org):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access another client's organization data.",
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

