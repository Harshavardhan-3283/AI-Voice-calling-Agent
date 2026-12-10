from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_client_org_id, get_current_user
from app.models.models import ApiKey, Lead, Organization, User
from app.services.platform_permissions import assert_website_integrations_enabled
from app.services.api_key_service import (
    create_api_key,
    revoke_api_key,
    rotate_api_key,
)

router = APIRouter(prefix="/api-keys", tags=["API Keys"])


def require_website_org_id(
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> str:
    """Client org whose plan includes website / API integrations + RBAC access to api-key."""
    from app.services.team_service import page_allowed_for_project

    org = db.query(Organization).filter(Organization.id == org_id).first()
    if org:
        assert_website_integrations_enabled(org)
    if not page_allowed_for_project(db, current_user, "api-key"):
        raise HTTPException(status_code=403, detail="You do not have permission to access API & Forms.")
    return org_id


class ApiKeyOut(BaseModel):
    id: str
    organization_id: str
    name: str
    key_type: str
    key_prefix: str
    scopes: List[str]
    allowed_origins: List[str]
    active: bool
    created_at: datetime
    last_used_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ApiKeyCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    key_type: str = Field("publishable", pattern="^(secret|publishable)$")
    allowed_origins: List[str] = Field(default_factory=list)
    scopes: List[str] = Field(default_factory=lambda: ["leads:write"])


class ApiKeyCreateOut(ApiKeyOut):
    raw_key: str


class ApiKeyUpdateIn(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=128)
    allowed_origins: Optional[List[str]] = None


class AutoCallSettings(BaseModel):
    auto_call_new_leads: bool = False
    auto_call_delay_seconds: int = Field(30, ge=0, le=300)
    auto_call_sources: List[str] = Field(default_factory=lambda: ["website"])


@router.get("/settings/auto-call", response_model=AutoCallSettings)
def get_auto_call_settings(
    db: Session = Depends(get_db),
    org_id: str = Depends(require_website_org_id),
):
    """Retrieve auto-call configuration for caller organization."""
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    delay_val = getattr(org, "auto_call_delay_seconds", None)
    return {
        "auto_call_new_leads": bool(getattr(org, "auto_call_new_leads", False)),
        "auto_call_delay_seconds": 30 if delay_val is None else int(delay_val),
        "auto_call_sources": getattr(org, "auto_call_sources", ["website"]) or ["website"],
    }


@router.put("/settings/auto-call", response_model=AutoCallSettings)
def update_auto_call_settings(
    payload: AutoCallSettings,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_website_org_id),
):
    """Update auto-call toggle and delay seconds."""
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    org.auto_call_new_leads = payload.auto_call_new_leads
    org.auto_call_delay_seconds = payload.auto_call_delay_seconds
    if payload.auto_call_sources is not None:
        org.auto_call_sources = payload.auto_call_sources
    db.commit()
    db.refresh(org)
    return {
        "auto_call_new_leads": bool(org.auto_call_new_leads),
        "auto_call_delay_seconds": 30 if org.auto_call_delay_seconds is None else int(org.auto_call_delay_seconds),
        "auto_call_sources": org.auto_call_sources or ["website"],
    }


@router.get("/recent-submissions")
def list_recent_api_submissions(
    limit: int = 20,
    project_id: Optional[str] = None,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_website_org_id),
    current_user: User = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Return recent leads submitted via public API keys / external website forms."""
    from app.services.project_service import validate_project_id
    from app.services.team_service import allowed_when_unscoped

    try:
        pid = validate_project_id(db, org_id, project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found for this client")
    allowed = allowed_when_unscoped(db, current_user, pid)

    safe_limit = max(1, min(int(limit or 20), 50))
    q = db.query(Lead).filter(
        Lead.organization_id == org_id,
        Lead.consent_hash.isnot(None),
    )
    if pid:
        q = q.filter(Lead.project_id == pid)
    elif allowed is not None:
        q = q.filter(Lead.project_id.in_(allowed or ["__no_project_access__"]))
    leads = q.order_by(Lead.created_at.desc()).limit(safe_limit).all()
    items: List[Dict[str, Any]] = []
    for lead in leads:
        custom = lead.custom_fields if isinstance(lead.custom_fields, dict) else {}
        items.append(
            {
                "id": lead.id,
                "project_id": lead.project_id,
                "name": lead.name,
                "phone": lead.phone,
                "email": lead.email,
                "requirement": lead.requirement,
                "source": lead.source or "Website Form",
                "preferred_language": lead.preferred_language,
                "call_status": lead.call_status or "IDLE",
                "call_skip_reason": lead.call_skip_reason,
                "consent_hash": lead.consent_hash,
                "api_key_name": custom.get("api_key_name"),
                "created_at": lead.created_at.isoformat() if lead.created_at else None,
            }
        )
    return items


@router.get("", response_model=List[ApiKeyOut])
def list_api_keys(
    db: Session = Depends(get_db),
    org_id: str = Depends(require_website_org_id),
):
    """List all API keys for caller organization. Never exposes key secrets or hashes."""
    keys = (
        db.query(ApiKey)
        .filter(ApiKey.organization_id == org_id)
        .order_by(ApiKey.created_at.desc())
        .all()
    )
    return keys


@router.post("", response_model=ApiKeyCreateOut, status_code=status.HTTP_201_CREATED)
def create_new_api_key(
    payload: ApiKeyCreateIn,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_website_org_id),
    current_user: User = Depends(get_current_user),
):
    """Create a new API key. Raw key is returned ONLY once in this response."""
    try:
        record, raw_key = create_api_key(
            db=db,
            org_id=org_id,
            name=payload.name,
            key_type=payload.key_type,
            allowed_origins=payload.allowed_origins,
            scopes=payload.scopes,
            created_by=current_user.id if current_user else None,
        )
    except ValueError as e:
        status_c = 404 if "not found" in str(e).lower() else 400
        raise HTTPException(status_code=status_c, detail=str(e))

    out_dict = ApiKeyOut.model_validate(record).model_dump()
    out_dict["raw_key"] = raw_key
    return out_dict


@router.patch("/{key_id}", response_model=ApiKeyOut)
def update_api_key(
    key_id: str,
    payload: ApiKeyUpdateIn,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_website_org_id),
):
    """Update API key name or allowed origins."""
    key = (
        db.query(ApiKey)
        .filter(ApiKey.id == key_id, ApiKey.organization_id == org_id)
        .first()
    )
    if not key:
        raise HTTPException(status_code=404, detail="API key not found")

    if payload.name is not None:
        key.name = payload.name.strip()
    if payload.allowed_origins is not None:
        key.allowed_origins = [o.strip() for o in payload.allowed_origins if o.strip()]

    db.commit()
    db.refresh(key)
    return key


@router.post("/{key_id}/revoke", response_model=ApiKeyOut)
def revoke_existing_key(
    key_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_website_org_id),
):
    """Revoke an API key immediately."""
    try:
        key = revoke_api_key(db=db, key_id=key_id, org_id=org_id)
        return key
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{key_id}/rotate", response_model=ApiKeyCreateOut)
def rotate_existing_key(
    key_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_website_org_id),
    current_user: User = Depends(get_current_user),
):
    """Rotate an API key. Old key enters a 24-hour grace period before expiry.
    Returns new API key with the replacement raw_key.
    """
    try:
        new_record, raw_key = rotate_api_key(
            db=db,
            key_id=key_id,
            org_id=org_id,
            created_by=current_user.id if current_user else None,
        )
    except ValueError as e:
        status_c = 404 if "not found" in str(e).lower() else 400
        raise HTTPException(status_code=status_c, detail=str(e))

    out_dict = ApiKeyOut.model_validate(new_record).model_dump()
    out_dict["raw_key"] = raw_key
    return out_dict
