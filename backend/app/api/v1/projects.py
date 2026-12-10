"""Client-portal Projects API — multi-project workspace inside one Organization."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_client_org_id
from app.models.models import Project, User
from app.schemas.schemas import ProjectCreate, ProjectUpdate
from app.services.project_service import (
    create_project,
    ensure_default_project,
    serialize_project,
)

router = APIRouter(tags=["Projects"])


@router.get("")
def list_projects(
    include_archived: bool = Query(False),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    """List all projects for the logged-in client, with per-project stats."""
    ensure_default_project(db, org_id)
    q = db.query(Project).filter(Project.organization_id == org_id)
    if not include_archived:
        q = q.filter(Project.status != "ARCHIVED")
    projects = q.order_by(Project.is_default.desc(), Project.created_at.asc()).all()
    # Project-wise permissions: restricted users only see their allowed projects
    from app.services.team_service import allowed_project_ids

    allowed = allowed_project_ids(db, current_user)
    if allowed is not None:
        projects = [p for p in projects if p.id in allowed]
    return [serialize_project(db, p) for p in projects]


@router.post("")
def create_new_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    from app.models.models import Organization
    from app.services.platform_permissions import assert_can_create_project
    from app.services.team_service import can_create_projects

    if not can_create_projects(db, current_user):
        raise HTTPException(
            status_code=403,
            detail="Only the Client Super Admin or users with full system permissions can create projects.",
        )

    org = db.query(Organization).filter(Organization.id == org_id).first()
    if org:
        assert_can_create_project(db, org)

    if not payload.name or not payload.name.strip():
        raise HTTPException(status_code=400, detail="Project name is required")
    dup = (
        db.query(Project)
        .filter(Project.organization_id == org_id, Project.name.ilike(payload.name.strip()))
        .first()
    )
    if dup and (dup.status or "").upper() != "ARCHIVED":
        raise HTTPException(status_code=409, detail="A project with this name already exists")
    project = create_project(
        db,
        org_id,
        name=payload.name,
        description=payload.description,
        location=payload.location,
        receiving_phone_number=payload.receiving_phone_number,
        website_url=payload.website_url,
        color=payload.color,
    )
    return serialize_project(db, project)


@router.get("/{project_id}")
def get_project(
    project_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    from app.services.team_service import allowed_project_ids

    project = db.query(Project).filter(
        Project.id == project_id, Project.organization_id == org_id
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    allowed = allowed_project_ids(db, current_user)
    if allowed is not None and project.id not in allowed:
        raise HTTPException(status_code=403, detail="You do not have access to this project.")
    return serialize_project(db, project)


@router.patch("/{project_id}")
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    from app.services.team_service import can_create_projects

    if not can_create_projects(db, current_user):
        raise HTTPException(
            status_code=403,
            detail="Only the Client Super Admin or users with full system permissions can manage projects.",
        )

    project = db.query(Project).filter(
        Project.id == project_id, Project.organization_id == org_id
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        cleaned_name = (data["name"] or "").strip()
        if not cleaned_name:
            raise HTTPException(status_code=400, detail="Project name cannot be empty")
        dup = (
            db.query(Project)
            .filter(
                Project.organization_id == org_id,
                Project.id != project.id,
                Project.name.ilike(cleaned_name),
            )
            .first()
        )
        if dup and (dup.status or "").upper() != "ARCHIVED":
            raise HTTPException(status_code=409, detail="A project with this name already exists")
        data["name"] = cleaned_name
    if "status" in data and data["status"]:
        data["status"] = str(data["status"]).upper()
        if data["status"] not in ("ACTIVE", "PAUSED", "ARCHIVED"):
            raise HTTPException(status_code=400, detail="status must be ACTIVE, PAUSED or ARCHIVED")
        if data["status"] == "ARCHIVED" and project.is_default:
            raise HTTPException(status_code=400, detail="Cannot archive the default project")
        if (project.status or "").upper() == "ARCHIVED" and data["status"] in ("ACTIVE", "PAUSED"):
            from app.models.models import Organization
            from app.services.platform_permissions import assert_can_create_project

            org = db.query(Organization).filter(Organization.id == org_id).first()
            if org:
                assert_can_create_project(db, org)
    if data.get("is_default") is True:
        db.query(Project).filter(
            Project.organization_id == org_id, Project.id != project.id
        ).update({Project.is_default: False}, synchronize_session=False)
    for field, val in data.items():
        setattr(project, field, val)
    db.commit()
    db.refresh(project)
    if project.receiving_phone_number and ("receiving_phone_number" in data or data.get("name")):
        from app.services import voice_service_client
        from app.services.training_context import resolve_call_training

        if voice_service_client.is_enabled():
            inbound = resolve_call_training(db, org_id, project.id)
            voice_service_client.sync_inbound_training(
                project.receiving_phone_number,
                concept=inbound.get("concept"),
                welcome_message=inbound.get("welcome_message"),
                agent_name=inbound.get("agent_name"),
                org_id=org_id,
            )
    return serialize_project(db, project)


def _strip_deleted_project(perms, project_id: str):
    if not isinstance(perms, dict):
        return perms
    updated = dict(perms)
    projects = updated.get("projects")
    if isinstance(projects, list):
        updated["projects"] = [item for item in projects if item != project_id]
    nested = updated.get("project_permissions")
    if isinstance(nested, dict) and project_id in nested:
        nested = dict(nested)
        nested.pop(project_id, None)
        updated["project_permissions"] = nested
    return updated


def _ids_or_none(ids: list) -> list:
    return ids or ["__none__"]


@router.delete("/{project_id}")
def delete_project(
    project_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    """Permanently delete a project and the calls, appointments, uploads, and training that belong to it."""
    from app.models.models import (
        AgentConfig, Application, Appointment, AuditLog, CallJob, CallOutcomeIntelligence,
        CallRecording, CallSession, ClientRole, ConversationMessage, DeletedCallUsage,
        FollowUpMessage, KnowledgeDocument, Lead,
    )
    from app.services import voice_service_client as voice_service
    from app.services.team_service import can_create_projects

    if not can_create_projects(db, current_user):
        raise HTTPException(
            status_code=403,
            detail="Only the Client Super Admin or users with full system permissions can delete projects.",
        )

    project = db.query(Project).filter(
        Project.id == project_id, Project.organization_id == org_id
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    other_default = (
        db.query(Project)
        .filter(
            Project.organization_id == org_id,
            Project.id != project.id,
            Project.is_default.is_(True),
        )
        .count()
    )
    if project.is_default or other_default == 0:
        raise HTTPException(
            status_code=400,
            detail="Set another project as the default before deleting this one.",
        )

    lead_ids = [
        row[0]
        for row in db.query(Lead.id).filter(
            Lead.organization_id == org_id, Lead.project_id == project.id
        ).all()
    ]
    call_ids = [
        row[0]
        for row in db.query(CallSession.id).filter(
            CallSession.organization_id == org_id,
            (CallSession.project_id == project.id) | (CallSession.lead_id.in_(_ids_or_none(lead_ids))),
        ).all()
    ]

    if call_ids:
        purged = voice_service.purge_calls(call_ids, org_id=org_id)
        if not purged.ok:
            raise HTTPException(
                status_code=503,
                detail="Could not remove this project's calls from the voice platform. Nothing was deleted.",
            )
    if project.receiving_phone_number:
        cleared = voice_service.clear_inbound_training(project.receiving_phone_number, org_id=org_id)
        if not cleared.ok:
            raise HTTPException(
                status_code=503,
                detail="Could not remove this project's inbound training. Nothing was deleted.",
            )

    if call_ids:
        db.query(ConversationMessage).filter(
            ConversationMessage.call_session_id.in_(call_ids)
        ).delete(synchronize_session=False)
        db.query(CallRecording).filter(
            CallRecording.call_session_id.in_(call_ids)
        ).delete(synchronize_session=False)
        db.query(CallOutcomeIntelligence).filter(
            CallOutcomeIntelligence.call_session_id.in_(call_ids)
        ).delete(synchronize_session=False)
    db.query(FollowUpMessage).filter(
        FollowUpMessage.organization_id == org_id,
        (FollowUpMessage.call_session_id.in_(_ids_or_none(call_ids)))
        | (FollowUpMessage.lead_id.in_(_ids_or_none(lead_ids))),
    ).delete(synchronize_session=False)
    db.query(Appointment).filter(
        Appointment.organization_id == org_id,
        (Appointment.project_id == project.id)
        | (Appointment.lead_id.in_(_ids_or_none(lead_ids)))
        | (Appointment.call_session_id.in_(_ids_or_none(call_ids))),
    ).delete(synchronize_session=False)
    db.query(Application).filter(
        Application.organization_id == org_id,
        (Application.project_id == project.id)
        | (Application.call_session_id.in_(_ids_or_none(call_ids))),
    ).delete(synchronize_session=False)
    db.query(CallJob).filter(
        CallJob.organization_id == org_id,
        (CallJob.project_id == project.id) | (CallJob.lead_id.in_(_ids_or_none(lead_ids))),
    ).delete(synchronize_session=False)
    if call_ids:
        # Preserve call duration seconds for quota and billing before deleting CallSession rows.
        usage_rows = (
            db.query(
                CallSession.id,
                CallSession.project_id,
                CallSession.duration_seconds,
                CallSession.started_at,
                CallSession.created_at,
            )
            .filter(CallSession.id.in_(call_ids))
            .all()
        )
        for cid, c_pid, dur, started_at, created_at in usage_rows:
            if int(dur or 0) > 0:
                db.add(
                    DeletedCallUsage(
                        organization_id=org_id,
                        project_id=c_pid or project.id,
                        call_session_id=cid,
                        duration_seconds=int(dur or 0),
                        started_at=started_at or created_at,
                    )
                )
        db.query(CallSession).filter(CallSession.id.in_(call_ids)).delete(synchronize_session=False)
    if lead_ids:
        db.query(Lead).filter(Lead.id.in_(lead_ids)).delete(synchronize_session=False)
    db.query(AgentConfig).filter(
        AgentConfig.organization_id == org_id, AgentConfig.project_id == project.id
    ).delete(synchronize_session=False)
    db.query(KnowledgeDocument).filter(
        KnowledgeDocument.organization_id == org_id, KnowledgeDocument.project_id == project.id
    ).delete(synchronize_session=False)

    for role in db.query(ClientRole).filter(ClientRole.organization_id == org_id).all():
        role.permissions = _strip_deleted_project(role.permissions, project.id)
    for person in db.query(User).filter(
        User.organization_id == org_id, User.permission_overrides.isnot(None)
    ).all():
        person.permission_overrides = _strip_deleted_project(person.permission_overrides, project.id)

    deleted_id = project.id
    db.add(AuditLog(
        organization_id=org_id,
        user_id=getattr(current_user, "id", None),
        user_name=getattr(current_user, "name", None) or getattr(current_user, "email", None) or "user",
        action="project_deleted",
        module="Projects",
        previous_value=project.name,
        details={"project_id": project.id, "calls": len(call_ids), "leads": len(lead_ids)},
    ))
    db.delete(project)
    db.commit()
    return {"success": True, "project_id": deleted_id, "status": "DELETED"}
