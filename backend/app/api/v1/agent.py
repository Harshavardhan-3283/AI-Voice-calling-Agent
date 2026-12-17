import logging
import re
import time
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import require_client_org_id, get_current_user
from app.models.models import AgentConfig, KnowledgeDocument, AuditLog, Organization, Project, User
from app.services import voice_platform_service as voice_platform
from app.services import voice_service_client
from app.schemas.schemas import (
    AgentConfigOut, AgentConfigUpdate, KnowledgeDocumentOut, KnowledgeDocumentCreate
)
from app.services.project_service import resolve_write_project_id, validate_project_id

logger = logging.getLogger(__name__)

router = APIRouter()


def _filter_pid(db, org_id, project_id):
    try:
        return validate_project_id(db, org_id, project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found for this client")


def _org_config(db, org_id):
    return (
        db.query(AgentConfig)
        .filter(AgentConfig.organization_id == org_id, AgentConfig.project_id.is_(None))
        .order_by(AgentConfig.updated_at.desc())
        .first()
    )


@router.get("/config", response_model=AgentConfigOut)
def get_agent_config(
    project_id: Optional[str] = Query(None, description="Project workspace; ALL/empty = org default"),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    from app.services.team_service import allowed_when_unscoped

    pid = _filter_pid(db, org_id, project_id)
    allowed_when_unscoped(db, current_user, pid)
    if pid:
        config = (
            db.query(AgentConfig)
            .filter(AgentConfig.organization_id == org_id, AgentConfig.project_id == pid)
            .order_by(AgentConfig.updated_at.desc())
            .first()
        )
        if config:
            return config
        # Fall back to org-level config until this project gets its own
        fallback = _org_config(db, org_id)
        if fallback:
            return fallback
        raise HTTPException(status_code=404, detail="Agent configuration not found")
    config = _org_config(db, org_id)
    if not config:
        raise HTTPException(status_code=404, detail="Agent configuration not found")
    return config


@router.put("/config", response_model=AgentConfigOut)
def update_agent_config(
    payload: AgentConfigUpdate,
    project_id: Optional[str] = Query(None, description="Save as this project's own agent config"),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    from app.services.team_service import allowed_when_unscoped, page_allowed_for_project

    pid = _filter_pid(db, org_id, project_id)
    allowed_when_unscoped(db, current_user, pid)
    if not (
        page_allowed_for_project(db, current_user, "training-room", pid)
        or page_allowed_for_project(db, current_user, "settings", pid)
    ):
        raise HTTPException(status_code=403, detail="You do not have permission to update agent configuration.")
    config = None
    if pid:
        config = (
            db.query(AgentConfig)
            .filter(AgentConfig.organization_id == org_id, AgentConfig.project_id == pid)
            .order_by(AgentConfig.updated_at.desc())
            .first()
        )
        if not config:
            # Clone org config (or defaults) into a project-owned config
            base = _org_config(db, org_id)
            config = AgentConfig(
                organization_id=org_id,
                project_id=pid,
                name=base.name if base else "Telugu Sales Agent",
                language=base.language if base else "Telugu",
                voice_id=base.voice_id if base else "te-IN-Standard-A (Female)",
                greeting_text=base.greeting_text if base else "",
                greeting_text_en=base.greeting_text_en if base else "",
                system_instructions=base.system_instructions if base else "",
                max_call_duration_seconds=base.max_call_duration_seconds if base else 600,
                max_retries=base.max_retries if base else 3,
                retry_interval_minutes=base.retry_interval_minutes if base else 30,
                business_hours_only=base.business_hours_only if base else True,
                allowed_start_time=base.allowed_start_time if base else "09:30",
                allowed_end_time=base.allowed_end_time if base else "19:00",
                recording_enabled=base.recording_enabled if base else True,
                retention_days=base.retention_days if base else 90,
                consent_announcement_enabled=base.consent_announcement_enabled if base else True,
            )
            db.add(config)
            db.flush()
    else:
        config = _org_config(db, org_id)
        if not config:
            raise HTTPException(status_code=404, detail="Agent configuration not found")

    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(config, field, val)

    db.commit()
    db.refresh(config)

    audit = AuditLog(
        organization_id=org_id,
        user_name=current_user.name or current_user.email,
        action="UPDATE_AGENT_CONFIG",
        module="Agent",
        client_name=None,
        details={"agent_id": config.id, "project_id": config.project_id, "updated_fields": list(payload.model_dump(exclude_unset=True).keys())},
    )
    db.add(audit)
    db.commit()

    # Keep the voice agent in step with the Agent page (best effort; failures are logged).
    if voice_platform.is_configured():
        _sync_voice_org(db, org_id, config.project_id)
    return config


def _sync_voice_org(db: Session, org_id: str, project_id: Optional[str]) -> None:
    if project_id:
        voice_platform.sync_organization(db, org_id, project_id=project_id)
    else:
        voice_platform.sync_organization(db, org_id)


# ── Training Room (client-owned) ─────────────────────────────────────────
# Shifted from Company Admin: the client trains its own AI speaking concept.
# Concept lives in AgentConfig.system_instructions — the exact text the voice
# engine loads on calls (per-project config wins, org-level is the fallback).

class TrainingConceptPayload(BaseModel):
    concept: str = ""
    agent_name: Optional[str] = None  # display name for this project's AI, e.g. "Priya"
    language: Optional[str] = None
    voice_id: Optional[str] = None
    # Structured per-project Training Room profile (all optional for back-compat)
    project_name: Optional[str] = None
    project_description: Optional[str] = None
    project_location: Optional[str] = None
    project_website_url: Optional[str] = None
    project_receiving_phone_number: Optional[str] = None
    details: Optional[dict] = None  # category, price_range, highlights, site_address, brochure_url
    collect_fields: Optional[List[dict]] = None  # [{key,label,enabled,required,hint}]
    training_data: Optional[dict] = None  # Full structured Training Room state (Steps 1, 2, 3)


DEFAULT_COLLECT_FIELDS: List[dict] = []


def _sanitize_collect_fields(raw) -> List[dict]:
    out: List[dict] = []
    seen = set()
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()[:80]
        if not label:
            continue
        key = "".join(ch if ch.isalnum() else "_" for ch in str(item.get("key") or label).lower()).strip("_")[:40] or "field"
        base, n = key, 2
        while key in seen:
            key = f"{base}_{n}"
            n += 1
        seen.add(key)
        enabled = bool(item.get("enabled", True))
        req_val = item.get("required")
        required = (bool(req_val) if req_val is not None else enabled) and enabled
        out.append({
            "key": key,
            "label": label,
            "enabled": enabled,
            "required": required,
            "hint": str(item.get("hint") or "").strip()[:240],
        })
        if len(out) >= 40:
            break
    return out


def _profile_project(db: Session, org_id: str, pid: Optional[str]) -> Optional[Project]:
    """Concrete project a Training profile belongs to (Default when All Projects)."""
    if pid:
        return db.query(Project).filter(Project.id == pid, Project.organization_id == org_id).first()
    from app.services.project_service import ensure_default_project

    return ensure_default_project(db, org_id)


def _project_profile_view(project: Optional[Project]) -> dict:
    if not project:
        return {}
    profile = project.training_profile or {}
    details = profile.get("details") or {}
    collect = profile.get("collect_fields")
    return {
        "id": project.id,
        "name": project.name,
        "code": project.code or "",
        "location": project.location or "",
        "description": project.description or "",
        "website_url": project.website_url or "",
        "receiving_phone_number": project.receiving_phone_number or "",
        "status": project.status or "ACTIVE",
        "color": project.color or "#059669",
        "avatar": project.avatar or "",
        "is_default": bool(project.is_default),
        "details": {
            "category": details.get("category") or "",
            "price_range": details.get("price_range") or "",
            "highlights": details.get("highlights") or "",
            "site_address": details.get("site_address") or "",
            "brochure_url": details.get("brochure_url") or "",
        },
        "collect_fields": _sanitize_collect_fields(collect) if collect is not None else list(DEFAULT_COLLECT_FIELDS),
        "training_data": profile.get("training_data") or {},
    }


def _training_view(db: Session, org_id: str, pid: Optional[str], config: Optional[AgentConfig]) -> dict:
    from app.services.training_context import project_training_missing_fields

    org = db.query(Organization).filter(Organization.id == org_id).first()
    project = _profile_project(db, org_id, pid)
    concept = (config.system_instructions if config else "") or ""
    missing_fields = project_training_missing_fields(
        org, project, language=(config.language if config else "") or ""
    )
    return {
        "id": org_id,
        "organization_id": org_id,
        "project_id": pid,
        "project_name": project.name if project else None,
        "business_name": org.name if org else "",
        "client_name": (org.contact_name or org.name) if org else "",
        "business_type": (org.industry if org else ""),
        "status": org.status if org else "ACTIVE",
        "language": config.language if config else None,
        "voice_id": config.voice_id if config else None,
        "agent_name": config.name if config else None,
        "concept": concept,
        "has_concept": bool(concept.strip()),
        "project_configured": config is not None,
        "missing_project_configuration": config is None,
        "missing_configuration_message": (
            "Project Training Room configuration is missing. Please configure and publish this project."
            if config is None
            else None
        ),
        "training_complete": len(missing_fields) == 0,
        "missing_fields": missing_fields,
        "updated_at": config.updated_at.isoformat() if config and config.updated_at else None,
        "project": _project_profile_view(project),
    }


def _resolve_training_config(db: Session, org_id: str, pid: Optional[str]) -> Optional[AgentConfig]:
    if pid:
        cfg = (
            db.query(AgentConfig)
            .filter(AgentConfig.organization_id == org_id, AgentConfig.project_id == pid)
            .order_by(AgentConfig.updated_at.desc())
            .first()
        )
        if cfg is not None:
            return cfg
        project = db.query(Project).filter(Project.id == pid, Project.organization_id == org_id).first()
        # Never leak org-level config into an unconfigured non-default or foreign project
        if project is None or not getattr(project, "is_default", False):
            return None
        return _org_config(db, org_id)
    return _org_config(db, org_id)


@router.get("/training")
def get_my_training_concept(
    project_id: Optional[str] = Query(None, description="Project workspace; ALL/empty = client-wide concept"),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    """Training Room for the logged-in client only — never another client's concept."""
    from app.services.platform_permissions import training_steps_allowed
    from app.services.team_service import allowed_when_unscoped, page_allowed_for_project

    pid = _filter_pid(db, org_id, project_id)
    allowed_when_unscoped(db, current_user, pid)
    if not page_allowed_for_project(db, current_user, "training-room", pid):
        raise HTTPException(status_code=403, detail="You do not have access to Training Room.")
    config = _resolve_training_config(db, org_id, pid)
    view = _training_view(db, org_id, pid, config)
    org = db.query(Organization).filter(Organization.id == org_id).first()
    s1, s2, s3 = training_steps_allowed(org) if org else (False, False, False)
    view["allowed_steps"] = {"step1": s1, "step2": s2, "step3": s3}
    return view


@router.put("/training")
async def save_my_training_concept(
    payload: TrainingConceptPayload,
    project_id: Optional[str] = Query(None, description="Save as this project's own concept"),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    from app.services.platform_permissions import assert_training_step, training_steps_allowed

    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    s1, s2, s3 = training_steps_allowed(org)
    if not (s1 or s2 or s3):
        raise HTTPException(
            status_code=403,
            detail="Training Room is not enabled for your account. Please contact your administrator.",
        )

    # Enforce which sections may be written
    writing_profile = any(
        [
            payload.project_name,
            payload.project_description is not None,
            payload.project_location is not None,
            payload.project_website_url is not None,
            payload.project_receiving_phone_number is not None,
            payload.details is not None,
        ]
    )
    writing_leads = payload.collect_fields is not None
    writing_concept = bool((payload.concept or "").strip() or (payload.agent_name or "").strip())
    if writing_profile:
        assert_training_step(org, "step1")
    if writing_leads:
        assert_training_step(org, "step2")
    if writing_concept:
        assert_training_step(org, "step3")

    from app.services.team_service import allowed_when_unscoped, page_allowed_for_project

    pid = _filter_pid(db, org_id, project_id)
    allowed_when_unscoped(db, current_user, pid)
    if not page_allowed_for_project(db, current_user, "training-room", pid):
        raise HTTPException(status_code=403, detail="You do not have permission to edit Training Room.")
    concept = (payload.concept or "").strip() if s3 else ""

    # Structured profile → concrete Project row (Default project when All Projects)
    profile_project = _profile_project(db, org_id, pid)
    if profile_project is not None and s1:
        if payload.project_name and payload.project_name.strip():
            profile_project.name = payload.project_name.strip()[:255]
        if payload.project_description is not None:
            profile_project.description = payload.project_description.strip() or None
        if payload.project_location is not None:
            profile_project.location = payload.project_location.strip() or None
        if payload.project_website_url is not None:
            profile_project.website_url = payload.project_website_url.strip() or None
        if payload.project_receiving_phone_number is not None:
            profile_project.receiving_phone_number = payload.project_receiving_phone_number.strip() or None
        if payload.details is not None:
            profile = dict(profile_project.training_profile or {})
            d = payload.details or {}
            profile["details"] = {
                "category": str(d.get("category") or "").strip()[:120],
                "price_range": str(d.get("price_range") or "").strip()[:120],
                "highlights": str(d.get("highlights") or "").strip()[:4000],
                "site_address": str(d.get("site_address") or "").strip()[:500],
                "brochure_url": str(d.get("brochure_url") or "").strip()[:512],
            }
            profile_project.training_profile = profile
        if s2 and payload.collect_fields is not None:
            profile = dict(profile_project.training_profile or {})
            profile["collect_fields"] = _sanitize_collect_fields(payload.collect_fields)
            profile_project.training_profile = profile
        profile_project.updated_at = datetime.now(timezone.utc)
    elif profile_project is not None and s2 and payload.collect_fields is not None:
        profile = dict(profile_project.training_profile or {})
        profile["collect_fields"] = _sanitize_collect_fields(payload.collect_fields)
        profile_project.training_profile = profile
        profile_project.updated_at = datetime.now(timezone.utc)

    if profile_project is not None and payload.training_data is not None:
        step3_in = (payload.training_data or {}).get("step3") if isinstance(payload.training_data, dict) else None
        if isinstance(step3_in, dict) and bool(step3_in.get("human_transfer_enabled", False)):
            tx_num = str(step3_in.get("human_transfer_number") or "").strip()
            if not re.match(r"^\+[1-9]\d{6,14}$", tx_num):
                raise HTTPException(
                    status_code=422,
                    detail="human_transfer_number must be a valid E.164 phone number when human_transfer_enabled is true.",
                )
        profile = dict(profile_project.training_profile or {})
        profile["training_data"] = payload.training_data
        profile["training_version"] = int(profile.get("training_version") or 0) + 1
        profile["published_at"] = datetime.now(timezone.utc).isoformat()
        profile_project.training_profile = profile
        profile_project.updated_at = datetime.now(timezone.utc)
    elif profile_project is not None and (s1 or s2 or s3):
        profile = dict(profile_project.training_profile or {})
        profile["training_version"] = int(profile.get("training_version") or 0) + 1
        profile["published_at"] = datetime.now(timezone.utc).isoformat()
        profile_project.training_profile = profile

    config = None
    previous = ""
    if s3:
        if pid:
            config = (
                db.query(AgentConfig)
                .filter(AgentConfig.organization_id == org_id, AgentConfig.project_id == pid)
                .order_by(AgentConfig.updated_at.desc())
                .first()
            )
            if config:
                previous = config.system_instructions or ""
            if not config:
                base = _org_config(db, org_id)
                config = AgentConfig(
                    id=f"agt_{int(time.time())}_{uuid.uuid4().hex[:4]}",
                    organization_id=org_id,
                    project_id=pid,
                    name=base.name if base else "Telugu Sales Agent",
                    language=base.language if base else "Telugu",
                    voice_id=base.voice_id if base else "te-IN-Standard-A (Female)",
                    greeting_text=base.greeting_text if base else "",
                    greeting_text_en=base.greeting_text_en if base else "",
                    system_instructions=concept,
                )
                db.add(config)
        else:
            config = _org_config(db, org_id)
            if config:
                previous = config.system_instructions or ""
            if not config:
                config = AgentConfig(
                    id=f"agt_{int(time.time())}_{uuid.uuid4().hex[:4]}",
                    organization_id=org_id,
                    name="Telugu Sales Agent",
                    language="Telugu",
                    system_instructions=concept,
                )
                db.add(config)

        if config:
            config.system_instructions = concept
            if payload.agent_name is not None and payload.agent_name.strip():
                config.name = payload.agent_name.strip()[:120]
            if payload.language is not None and payload.language.strip():
                config.language = payload.language.strip()[:64]
            if payload.voice_id is not None and payload.voice_id.strip():
                config.voice_id = payload.voice_id.strip()[:120]
            config.updated_at = datetime.now(timezone.utc)
            db.flush()
            db.add(AuditLog(
                organization_id=org_id,
                user_name=current_user.name or current_user.email,
                action="Training Concept Updated",
                module="Training Room",
                client_name=org.name if org else None,
                previous_value=(previous[:500] + "…") if len(previous) > 500 else previous or None,
                new_value=(concept[:500] + "…") if len(concept) > 500 else concept or None,
                details={"project_id": pid, "concept_length": len(concept)},
            ))
    else:
        config = _resolve_training_config(db, org_id, pid)
        if config and s2:
            if payload.agent_name is not None and payload.agent_name.strip():
                config.name = payload.agent_name.strip()[:120]
            if payload.language is not None and payload.language.strip():
                config.language = payload.language.strip()[:64]
            if payload.voice_id is not None and payload.voice_id.strip():
                config.voice_id = payload.voice_id.strip()[:120]
            config.updated_at = datetime.now(timezone.utc)

    db.commit()
    if config:
        db.refresh(config)

    # Sync training concept to the voice platform for every project (default updates shared row; non-default stores isolated project_training_profiles).
    synced_to_voice = False
    voice_sync_error: Optional[str] = None
    if (s1 or s2 or s3) and config and voice_service_client.is_enabled():
        from app.services.training_context import resolve_call_training

        target_pid = profile_project.id if profile_project else pid
        spoken = resolve_call_training(db, org_id, target_pid)
        sync_payload = {
            "org_id": org_id,
            "crm_project_id": target_pid,
            "is_default": bool(profile_project.is_default) if profile_project else True,
            "company_name": spoken.get("company_name") or (org.name if org else ""),
            "project_name": spoken.get("project_name") or "",
            "business_type": (org.industry if org else None) or "General Business",
            "agent_name": config.name or "మాయ",
            "welcome_message": spoken.get("welcome_message"),
            "concept": spoken.get("concept") or concept,
            "training_spec": spoken.get("training_spec"),
        }
        if config.language:
            sync_payload["language_mode"] = config.language
        if config.voice_id:
            sync_payload["voice"] = config.voice_id
        sync_res = await voice_service_client.sync_training_concept(sync_payload, org_id=org_id)
        synced_to_voice = sync_res.ok
        if not sync_res.ok:
            voice_sync_error = sync_res.error
            logger.warning("[training] Voice platform sync failed: %s", sync_res.error)

    if profile_project is not None and profile_project.receiving_phone_number and voice_service_client.is_enabled():
        from app.services.training_context import resolve_call_training

        voice_service_client.upsert_phone_number(
            profile_project.receiving_phone_number,
            label=profile_project.name,
            org_id=org_id,
        )
        inbound = resolve_call_training(db, org_id, profile_project.id)
        number_sync = voice_service_client.sync_inbound_training(
            profile_project.receiving_phone_number,
            concept=inbound.get("concept"),
            welcome_message=inbound.get("welcome_message"),
            agent_name=inbound.get("agent_name"),
            crm_project_id=profile_project.id,
            training_spec=inbound.get("training_spec"),
            org_id=org_id,
        )
        if not number_sync.ok:
            voice_sync_error = voice_sync_error or number_sync.error
            logger.warning("[training] Inbound number training sync failed: %s", number_sync.error)

    if voice_platform.is_configured():
        _sync_voice_org(db, org_id, pid)

    view = _training_view(db, org_id, pid, config)
    view.update({
        "success": True,
        "message": "Training profile saved.",
        "allowed_steps": {
            "step1": s1,
            "step2": s2,
            "step3": s3,
        },
        "synced_with_voice_platform": synced_to_voice,
        "voice_sync_error": voice_sync_error,
    })
    return view


@router.get("/knowledge", response_model=List[KnowledgeDocumentOut])
def list_knowledge_documents(
    project_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    from app.services.team_service import allowed_when_unscoped

    pid = _filter_pid(db, org_id, project_id)
    allowed = allowed_when_unscoped(db, current_user, pid)
    q = db.query(KnowledgeDocument).filter(KnowledgeDocument.organization_id == org_id)
    if pid:
        q = q.filter(KnowledgeDocument.project_id == pid)
    elif allowed is not None:
        q = q.filter(KnowledgeDocument.project_id.in_(allowed or ["__no_project_access__"]))
    return q.order_by(KnowledgeDocument.created_at.desc()).all()


@router.post("/knowledge", response_model=KnowledgeDocumentOut)
def add_knowledge_document(
    payload: KnowledgeDocumentCreate,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    from app.services.team_service import allowed_when_unscoped, page_allowed_for_project

    try:
        pid = resolve_write_project_id(db, org_id, payload.project_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    allowed_when_unscoped(db, current_user, pid)
    if not page_allowed_for_project(db, current_user, "training-room", pid):
        raise HTTPException(status_code=403, detail="You do not have permission to add knowledge documents.")
    doc = KnowledgeDocument(
        organization_id=org_id,
        project_id=pid,
        title=payload.title,
        doc_type=payload.doc_type,
        content=payload.content,
        source_url=payload.source_url,
        status="INDEXED"
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    if voice_platform.is_configured():
        _sync_voice_org(db, org_id, pid)
    return doc


@router.delete("/knowledge/{doc_id}")
def delete_knowledge_document(
    doc_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    from app.services.team_service import allowed_when_unscoped, page_allowed_for_project

    doc = db.query(KnowledgeDocument).filter(
        KnowledgeDocument.id == doc_id, KnowledgeDocument.organization_id == org_id
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Knowledge document not found")
    allowed_when_unscoped(db, current_user, doc.project_id)
    if not page_allowed_for_project(db, current_user, "training-room", doc.project_id):
        raise HTTPException(status_code=403, detail="You do not have permission to delete knowledge documents.")
    doc_pid = doc.project_id
    db.delete(doc)
    db.commit()
    if voice_platform.is_configured():
        _sync_voice_org(db, org_id, doc_pid)
    return {"success": True, "deleted_id": doc_id}
