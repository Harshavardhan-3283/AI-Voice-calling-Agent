"""Multi-project workspace service.

Organization = client / billing tenant (auth scope).
Project      = workspace inside a client (leads, calls, appointments,
               applications, agent config, knowledge, call jobs).

Rules:
- Every org gets exactly one Default project (created lazily / on startup).
- Legacy rows with project_id NULL are backfilled to the Default project.
- project_id = None / "" / "ALL"  → org-wide (no filter) for reads,
  Default project for writes.
- A project_id from another org is never accepted.
"""
from __future__ import annotations

import re
import time
import uuid
from typing import Optional

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload

from app.models.models import (
    AgentConfig,
    Application,
    Appointment,
    CallJob,
    CallSession,
    KnowledgeDocument,
    Lead,
    Organization,
    Project,
)
from app.services.duration_utils import call_talk_seconds_from_values, format_duration_mmss

ALL_PROJECTS = "ALL"


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "project").lower()).strip("-")
    return slug or "project"


def next_project_code(db: Session, org_id: str) -> str:
    codes = db.query(Project.code).filter(Project.organization_id == org_id).all()
    max_num = 100
    for (code,) in codes:
        if code:
            m = re.search(r"(\d+)$", str(code).strip())
            if m:
                max_num = max(max_num, int(m.group(1)))
    return f"PRJ-{max_num + 1}"


def ensure_default_project(db: Session, org_id: str, *, commit: bool = True) -> Optional[Project]:
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        return None
    default = (
        db.query(Project)
        .filter(Project.organization_id == org_id, Project.is_default.is_(True))
        .first()
    )
    if default:
        return default
    # Reuse earliest non-archived project as default if one exists
    existing = (
        db.query(Project)
        .filter(Project.organization_id == org_id, Project.status != "ARCHIVED")
        .order_by(Project.created_at.asc())
        .first()
    )
    if existing:
        existing.is_default = True
        if commit:
            db.commit()
        return existing
    project = Project(
        id=f"proj_{org_id}_{uuid.uuid4().hex[:8]}"[:64],
        organization_id=org_id,
        name=f"{org.name} — Main Project" if org.name else "Main Project",
        code="PRJ-101",
        description=None,
        status="ACTIVE",
        is_default=True,
        receiving_phone_number=org.receiving_phone_number,
        website_url=org.website_url,
    )
    db.add(project)
    db.flush()
    _backfill_org_rows(db, org_id, project.id)
    if commit:
        db.commit()
        db.refresh(project)
    return project


def _backfill_org_rows(db: Session, org_id: str, project_id: str) -> None:
    for model in (Lead, CallSession, Appointment, Application, AgentConfig, KnowledgeDocument, CallJob):
        db.query(model).filter(
            model.organization_id == org_id,
            model.project_id.is_(None),
        ).update({model.project_id: project_id}, synchronize_session=False)


def backfill_all_orgs(db: Session) -> int:
    n = 0
    for org in db.query(Organization).all():
        before = db.query(Project).filter(Project.organization_id == org.id).count()
        ensure_default_project(db, org.id)
        if before == 0:
            n += 1
    return n


def get_project_or_none(db: Session, org_id: str, project_id: Optional[str]) -> Optional[Project]:
    if not project_id or str(project_id).strip().upper() == ALL_PROJECTS:
        return None
    return (
        db.query(Project)
        .filter(Project.id == project_id, Project.organization_id == org_id)
        .first()
    )


def validate_project_id(db: Session, org_id: str, project_id: Optional[str]) -> Optional[str]:
    """For reads: returns project_id to filter by, or None for org-wide. Raises ValueError if foreign/unknown."""
    if not project_id or str(project_id).strip().upper() == ALL_PROJECTS:
        return None
    proj = get_project_or_none(db, org_id, project_id)
    if not proj:
        raise ValueError("Project not found for this client")
    return proj.id


def resolve_write_project_id(db: Session, org_id: str, project_id: Optional[str]) -> str:
    """For writes: explicit project or the org's Default project."""
    if project_id and str(project_id).strip().upper() != ALL_PROJECTS:
        proj = get_project_or_none(db, org_id, project_id)
        if not proj:
            raise ValueError("Project not found for this client")
        return proj.id
    default = ensure_default_project(db, org_id)
    if not default:
        raise ValueError("Organization not found")
    return default.id


def assert_project_callable(db: Session, org_id: str, project_id: Optional[str]) -> Optional[Project]:
    """Raise HTTPException(409) if an explicit or resolved project is PAUSED or ARCHIVED."""
    from fastapi import HTTPException

    if not project_id:
        return None
    proj = get_project_or_none(db, org_id, project_id)
    if not proj:
        return None
    status = (proj.status or "ACTIVE").upper()
    if status == "PAUSED":
        raise HTTPException(
            status_code=409,
            detail=f"Project '{proj.name}' is paused. Resume the project before placing AI calls.",
        )
    if status == "ARCHIVED":
        raise HTTPException(
            status_code=409,
            detail=f"Project '{proj.name}' is archived and cannot place AI calls.",
        )
    return proj


def project_call_filter(project: Project):
    """Calls that belong to this project.

    A call with its own project_id stays there. A call with no project_id follows
    the lead's project. Calls with neither are counted on the default project,
    so each call is in exactly one project total.
    """
    own = CallSession.project_id == project.id
    via_lead = and_(
        CallSession.project_id.is_(None),
        CallSession.lead.has(Lead.project_id == project.id),
    )
    clauses = [own, via_lead]
    if project.is_default:
        clauses.append(
            and_(
                CallSession.project_id.is_(None),
                or_(
                    CallSession.lead_id.is_(None),
                    CallSession.lead.has(Lead.project_id.is_(None)),
                ),
            )
        )
    return or_(*clauses)


def scope_calls_to_projects(
    query,
    db: Session,
    org_id: str,
    project_id: Optional[str] = None,
    project_ids: Optional[list] = None,
):
    """Apply the same project membership used by the Projects page."""
    if project_id:
        proj = get_project_or_none(db, org_id, project_id)
        if not proj:
            return query.filter(CallSession.id == "__missing_project__")
        return query.filter(project_call_filter(proj))
    if project_ids is not None:
        projects = (
            db.query(Project)
            .filter(Project.organization_id == org_id, Project.id.in_(project_ids or ["__no_project_access__"]))
            .all()
        )
        if not projects:
            return query.filter(CallSession.id == "__missing_project__")
        return query.filter(or_(*[project_call_filter(p) for p in projects]))
    return query


def serialize_project(db: Session, p: Project) -> dict:
    from app.services.duration_utils import call_talk_seconds, format_duration_mmss
    from app.services.training_context import is_project_training_complete

    org = db.query(Organization).filter(Organization.id == p.organization_id).first()
    leads = db.query(Lead).filter(Lead.project_id == p.id).count()
    call_rows = (
        db.query(CallSession)
        .options(joinedload(CallSession.lead))
        .filter(CallSession.organization_id == p.organization_id)
        .filter(project_call_filter(p))
        .all()
    )
    calls = len(call_rows)
    secs = sum(call_talk_seconds(c) for c in call_rows)
    apts = db.query(Appointment).filter(Appointment.project_id == p.id).count()
    apps = db.query(Application).filter(Application.project_id == p.id).count()
    return {
        "id": p.id,
        "organization_id": p.organization_id,
        "name": p.name,
        "code": p.code or "",
        "description": p.description or "",
        "location": p.location or "",
        "status": p.status or "ACTIVE",
        "is_default": bool(p.is_default),
        "training_complete": is_project_training_complete(db, org, p.id, project=p),
        "receiving_phone_number": p.receiving_phone_number or "",
        "website_url": p.website_url or "",
        "color": p.color or "#059669",
        "avatar": p.avatar or "",
        "stats": {
            "leads": leads,
            "calls": calls,
            "appointments": apts,
            "applications": apps,
            "minutes": round(secs / 60.0, 1),
            "duration_seconds": secs,
            "duration_label": format_duration_mmss(secs),
        },
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


def create_project(db: Session, org_id: str, *, name: str, description=None, location=None,
                   receiving_phone_number=None, website_url=None, color=None, avatar=None) -> Project:
    ensure_default_project(db, org_id)
    project = Project(
        id=f"proj_{int(time.time())}_{uuid.uuid4().hex[:8]}",
        organization_id=org_id,
        name=name.strip(),
        code=next_project_code(db, org_id),
        description=(description or "").strip() or None,
        location=(location or "").strip() or None,
        status="ACTIVE",
        is_default=False,
        receiving_phone_number=(receiving_phone_number or "").strip() or None,
        website_url=(website_url or "").strip() or None,
        color=color or "#059669",
        avatar=(avatar or "").strip() or None,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project
