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
):
    project = db.query(Project).filter(
        Project.id == project_id, Project.organization_id == org_id
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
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
    if "status" in data and data["status"]:
        data["status"] = str(data["status"]).upper()
        if data["status"] not in ("ACTIVE", "PAUSED", "ARCHIVED"):
            raise HTTPException(status_code=400, detail="status must be ACTIVE, PAUSED or ARCHIVED")
    if data.get("is_default") is True:
        db.query(Project).filter(
            Project.organization_id == org_id, Project.id != project.id
        ).update({Project.is_default: False}, synchronize_session=False)
    for field, val in data.items():
        setattr(project, field, val)
    db.commit()
    db.refresh(project)
    return serialize_project(db, project)


@router.delete("/{project_id}")
def archive_project(
    project_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    """Archive (soft-delete) a project. Its leads/calls stay readable under All Projects."""
    from app.services.team_service import can_create_projects

    if not can_create_projects(db, current_user):
        raise HTTPException(
            status_code=403,
            detail="Only the Client Super Admin or users with full system permissions can archive projects.",
        )

    project = db.query(Project).filter(
        Project.id == project_id, Project.organization_id == org_id
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.is_default:
        raise HTTPException(
            status_code=400,
            detail="Cannot archive the Default project. Set another project as default first.",
        )
    project.status = "ARCHIVED"
    db.commit()
    return {"success": True, "project_id": project.id, "status": "ARCHIVED"}
