from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_client_org_id, get_current_user
from app.models.models import ApiKey, Application, CallJob, CallSession, Lead, Organization, Project, User
from app.services.platform_permissions import assert_website_integrations_enabled
from app.services.api_key_service import (
    create_api_key,
    decrypt_publishable_key,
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
    project_id: Optional[str] = None
    project_name: Optional[str] = None
    project_code: Optional[str] = None
    name: str
    key_type: str
    key_prefix: str
    raw_key: Optional[str] = None
    scopes: List[str]
    allowed_origins: List[str]
    active: bool
    created_at: datetime
    last_used_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ApiKeyCreateIn(BaseModel):
    project_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field("", max_length=128)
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

    safe_limit = max(1, min(int(limit or 20), 200))
    q = db.query(Lead).filter(
        Lead.organization_id == org_id,
        Lead.consent_hash.isnot(None),
    )
    if pid:
        q = q.filter(Lead.project_id == pid)
    elif allowed is not None:
        q = q.filter(Lead.project_id.in_(allowed or ["__no_project_access__"]))
    submitted_count = q.count()
    apps_count_q = db.query(Application).filter(
        Application.organization_id == org_id,
        Application.event_id.isnot(None),
    )
    if pid:
        apps_count_q = apps_count_q.filter(Application.project_id == pid)
    elif allowed is not None:
        apps_count_q = apps_count_q.filter(Application.project_id.in_(allowed or ["__no_project_access__"]))
    submitted_count += apps_count_q.count()
    leads = q.order_by(Lead.created_at.desc()).limit(safe_limit).all()

    from app.api.v1.calls import _displayed_outcome, _placed_order

    def _chain_attempts(seed_ids: set[str]) -> List[CallSession]:
        if not seed_ids:
            return []
        seeds = (
            db.query(CallSession)
            .filter(CallSession.organization_id == org_id, CallSession.id.in_(seed_ids))
            .all()
        )
        roots = {call.original_call_id or call.id for call in seeds} | seed_ids
        chain = (
            db.query(CallSession)
            .filter(
                CallSession.organization_id == org_id,
                (CallSession.id.in_(roots)) | (CallSession.original_call_id.in_(roots)),
            )
            .all()
        )
        by_id = {call.id: call for call in seeds}
        for call in chain:
            by_id[call.id] = call
        return sorted(by_id.values(), key=_placed_order)

    def _attempts_for_lead(lead: Lead) -> List[Dict[str, Any]]:
        prefix = f"api_lead_{lead.id}"
        form_jobs = (
            db.query(CallJob)
            .filter(
                CallJob.organization_id == org_id,
                (CallJob.idempotency_key == prefix) | (CallJob.idempotency_key.like(f"{prefix}_%")),
            )
            .all()
        )
        seed_ids: set[str] = set()
        for form_job in form_jobs:
            if form_job.call_session_id:
                seed_ids.add(form_job.call_session_id)
        keyed = (
            db.query(CallSession)
            .filter(
                CallSession.organization_id == org_id,
                (CallSession.idempotency_key == prefix)
                | (CallSession.idempotency_key.like(f"{prefix}_%"))
                | (CallSession.idempotency_key.like(f"form_call_{lead.id}_%")),
            )
            .all()
        )
        for call in keyed:
            seed_ids.add(call.id)
        lead_calls = (
            db.query(CallSession)
            .filter(
                CallSession.organization_id == org_id,
                CallSession.lead_id == lead.id,
            )
            .all()
        )
        for call in lead_calls:
            key = call.idempotency_key or ""
            if (
                key == prefix
                or key.startswith(f"{prefix}_")
                or key.startswith(f"form_call_{lead.id}_")
                or (call.call_source or "").upper() == "INSTANT_AUTO"
            ):
                seed_ids.add(call.id)
        calls = _chain_attempts(seed_ids)
        return [
            {
                "id": call.id,
                "status": call.status,
                "outcome": _displayed_outcome(call) or call.outcome,
                "duration_seconds": call.duration_seconds or 0,
                "started_at": (call.started_at or call.created_at).isoformat()
                if (call.started_at or call.created_at)
                else None,
                "retry_attempt": call.retry_attempt or 0,
            }
            for call in calls
        ]

    items: List[Dict[str, Any]] = []
    seen_calls: set[str] = set()
    for lead in leads:
        custom = lead.custom_fields if isinstance(lead.custom_fields, dict) else {}
        attempts = _attempts_for_lead(lead)
        for attempt in attempts:
            seen_calls.add(attempt["id"])
        job = (
            db.query(CallJob)
            .filter(
                CallJob.organization_id == org_id,
                (CallJob.idempotency_key == f"api_lead_{lead.id}")
                | (CallJob.idempotency_key.like(f"api_lead_{lead.id}_%")),
            )
            .order_by(CallJob.created_at.desc())
            .first()
        )
        items.append(
            {
                "id": lead.id,
                "record_type": "lead",
                "lead_id": lead.id,
                "application_id": None,
                "project_id": lead.project_id,
                "name": lead.name,
                "phone": lead.phone,
                "email": lead.email,
                "requirement": lead.requirement,
                "source": lead.source or "Website Form",
                "preferred_language": lead.preferred_language,
                "call_status": (attempts[-1]["status"] if attempts else None) or lead.call_status or "IDLE",
                "call_skip_reason": lead.call_skip_reason,
                "consent_hash": lead.consent_hash,
                "api_key_name": custom.get("api_key_name"),
                "created_at": lead.created_at.isoformat() if lead.created_at else None,
                "attempts": attempts,
                "job_status": job.status if job else None,
                "call_session_id": (attempts[-1]["id"] if attempts else (job.call_session_id if job else None)),
                "submitted_count": submitted_count,
            }
        )

    apps_q = db.query(Application).filter(
        Application.organization_id == org_id,
        Application.event_id.isnot(None),
    )
    if pid:
        apps_q = apps_q.filter(Application.project_id == pid)
    elif allowed is not None:
        apps_q = apps_q.filter(Application.project_id.in_(allowed or ["__no_project_access__"]))
    for app in apps_q.order_by(Application.submitted_at.desc()).limit(safe_limit).all():
        if app.call_session_id and app.call_session_id in seen_calls:
            continue
        seed_ids: set[str] = set()
        if app.call_session_id:
            seed_ids.add(app.call_session_id)
        later = (
            db.query(CallSession)
            .filter(
                CallSession.organization_id == org_id,
                (CallSession.idempotency_key.like(f"form_call_{app.id}_%"))
                | (CallSession.form_submission_id == app.id),
            )
            .all()
        )
        for call in later:
            seed_ids.add(call.id)
        chain = _chain_attempts(seed_ids)
        attempts = [
            {
                "id": call.id,
                "status": call.status,
                "outcome": _displayed_outcome(call) or call.outcome,
                "duration_seconds": call.duration_seconds or 0,
                "started_at": (call.started_at or call.created_at).isoformat()
                if (call.started_at or call.created_at)
                else None,
                "retry_attempt": call.retry_attempt or 0,
            }
            for call in chain
        ]
        for attempt in attempts:
            seen_calls.add(attempt["id"])
        app_lead_id = next((call.lead_id for call in reversed(chain) if call.lead_id), None)
        items.append(
            {
                "id": app.id,
                "record_type": "application",
                "lead_id": app_lead_id,
                "application_id": app.id,
                "project_id": app.project_id,
                "name": app.customer_name,
                "phone": app.phone,
                "email": app.email,
                "requirement": (app.form_data or {}).get("requirement") or (app.form_data or {}).get("message"),
                "source": app.platform_source or app.form_name or "Website Form",
                "preferred_language": None,
                "call_status": (attempts[-1]["status"] if attempts else None) or app.ai_call_status or "IDLE",
                "call_skip_reason": None,
                "consent_hash": None,
                "api_key_name": None,
                "created_at": app.submitted_at.isoformat() if app.submitted_at else None,
                "attempts": attempts,
                "job_status": app.ai_call_status,
                "call_session_id": attempts[-1]["id"] if attempts else app.call_session_id,
                "submitted_count": submitted_count,
            }
        )
    items.sort(key=lambda row: row.get("created_at") or "", reverse=True)
    return items


def _serialize_api_keys(db: Session, org_id: str, records: List[ApiKey]) -> List[Dict[str, Any]]:
    project_ids = {r.project_id for r in records if r.project_id}
    proj_map: Dict[str, Project] = {}
    if project_ids:
        for p in db.query(Project).filter(Project.organization_id == org_id, Project.id.in_(project_ids)).all():
            proj_map[p.id] = p
    out: List[Dict[str, Any]] = []
    for rec in records:
        d = ApiKeyOut.model_validate(rec).model_dump()
        proj = proj_map.get(rec.project_id) if rec.project_id else None
        d["project_name"] = proj.name if proj else None
        d["project_code"] = proj.code if proj else None
        if rec.key_type == "publishable" and getattr(rec, "encrypted_raw_key", None):
            d["raw_key"] = decrypt_publishable_key(rec.encrypted_raw_key)
        out.append(d)
    return out


@router.get("", response_model=List[ApiKeyOut])
def list_api_keys(
    project_id: Optional[str] = None,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_website_org_id),
    current_user: User = Depends(get_current_user),
):
    """List API keys for caller organization (optionally filtered to one project). Never exposes hashes."""
    from app.services.team_service import allowed_when_unscoped

    allowed = allowed_when_unscoped(db, current_user, project_id)
    q = db.query(ApiKey).filter(ApiKey.organization_id == org_id)
    if project_id and project_id != "ALL":
        q = q.filter(ApiKey.project_id == project_id)
    elif allowed is not None:
        q = q.filter(ApiKey.project_id.in_(allowed or ["__no_project_access__"]))
    keys = q.order_by(ApiKey.created_at.desc()).all()
    return _serialize_api_keys(db, org_id, keys)


@router.post("", response_model=ApiKeyCreateOut, status_code=status.HTTP_201_CREATED)
def create_new_api_key(
    payload: ApiKeyCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_website_org_id),
    current_user: User = Depends(get_current_user),
):
    """Create a new project-scoped API key. Raw key is returned ONLY once in this response."""
    from app.services.audit_service import log_audit_event
    from app.services.team_service import allowed_project_ids
    from app.services.training_context import assert_project_training_complete

    allowed = allowed_project_ids(db, current_user)
    if allowed is not None and payload.project_id not in allowed:
        raise HTTPException(status_code=403, detail="You do not have permission to create an API key for this project.")

    org = db.query(Organization).filter(Organization.id == org_id).first()
    # The project's first live key cannot be created until Training Room is complete.
    # A later key for the same project does not ask again. Phone calls still do.
    already_has_key = (
        db.query(ApiKey.id)
        .filter(
            ApiKey.organization_id == org_id,
            ApiKey.project_id == payload.project_id,
            ApiKey.active.is_(True),
            ApiKey.revoked_at.is_(None),
        )
        .first()
    )
    if already_has_key is None:
        assert_project_training_complete(db, org, payload.project_id)

    try:
        record, raw_key = create_api_key(
            db=db,
            org_id=org_id,
            name=payload.name,
            key_type=payload.key_type,
            allowed_origins=payload.allowed_origins,
            scopes=payload.scopes,
            created_by=current_user.id if current_user else None,
            project_id=payload.project_id,
        )
    except ValueError as e:
        status_c = 404 if "not found" in str(e).lower() else 400
        raise HTTPException(status_code=status_c, detail=str(e))

    log_audit_event(
        db,
        action="API Key Created",
        module="API Keys",
        organization_id=org_id,
        user_id=current_user.id if current_user else None,
        user_name=current_user.name if current_user else None,
        resource_id=record.id,
        request=request,
        details={"key_prefix": record.key_prefix, "key_type": record.key_type, "project_id": record.project_id},
        auto_commit=True,
    )
    out_dict = _serialize_api_keys(db, org_id, [record])[0]
    out_dict["raw_key"] = raw_key
    return out_dict


@router.patch("/{key_id}", response_model=ApiKeyOut)
def update_api_key(
    key_id: str,
    payload: ApiKeyUpdateIn,
    request: Request,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_website_org_id),
    current_user: User = Depends(get_current_user),
):
    """Update API key name or allowed origins."""
    from app.services.audit_service import log_audit_event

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

    log_audit_event(
        db,
        action="API Key Updated",
        module="API Keys",
        organization_id=org_id,
        user_id=current_user.id if current_user else None,
        user_name=current_user.name if current_user else None,
        resource_id=key.id,
        request=request,
        details={"key_prefix": key.key_prefix},
        auto_commit=False,
    )
    db.commit()
    db.refresh(key)
    return _serialize_api_keys(db, org_id, [key])[0]


@router.post("/{key_id}/revoke", response_model=ApiKeyOut)
def revoke_existing_key(
    key_id: str,
    request: Request,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_website_org_id),
    current_user: User = Depends(get_current_user),
):
    """Revoke an API key immediately."""
    from app.services.audit_service import log_audit_event

    try:
        key = revoke_api_key(db=db, key_id=key_id, org_id=org_id)
        log_audit_event(
            db,
            action="API Key Revoked",
            module="API Keys",
            organization_id=org_id,
            user_id=current_user.id if current_user else None,
            user_name=current_user.name if current_user else None,
            resource_id=key.id,
            request=request,
            details={"key_prefix": key.key_prefix},
            auto_commit=True,
        )
        return _serialize_api_keys(db, org_id, [key])[0]
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{key_id}/rotate", response_model=ApiKeyCreateOut)
def rotate_existing_key(
    key_id: str,
    request: Request,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_website_org_id),
    current_user: User = Depends(get_current_user),
):
    """Rotate an API key. Old key enters a 24-hour grace period before expiry.
    Returns new API key with the replacement raw_key.
    """
    from app.services.audit_service import log_audit_event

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

    log_audit_event(
        db,
        action="API Key Rotated",
        module="API Keys",
        organization_id=org_id,
        user_id=current_user.id if current_user else None,
        user_name=current_user.name if current_user else None,
        resource_id=new_record.id,
        request=request,
        details={"old_key_id": key_id, "new_key_prefix": new_record.key_prefix},
        auto_commit=True,
    )
    out_dict = _serialize_api_keys(db, org_id, [new_record])[0]
    out_dict["raw_key"] = raw_key
    return out_dict
