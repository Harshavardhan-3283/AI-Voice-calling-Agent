"""Training Room text for one outbound call.

The selected project's AgentConfig is the concept. An empty or stock default
falls back to the organization-level config (project_id IS NULL), never to
another project's training. The spoken opening is step 2's welcome message.

The name the agent says is the Training Room company and project, not the
CRM account name (often the product name DevDoes).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple

from sqlalchemy.orm import Session

STOCK_INSTRUCTIONS = "You are an empathetic, intelligent Telugu-speaking AI sales assistant."
STOCK_GREETING = "నమస్కారం! నేను Agent నుండి"
STOCK_AGENT_NAME = "Telugu Sales Agent"


def is_platform_brand(name: Optional[str]) -> bool:
    """CRM account labels that must not be spoken as the client's company or project."""
    raw = (name or "").strip()
    if not raw:
        return True
    folded = re.sub(r"[\s_\-—–]+", "", raw).lower()
    if folded in {"devdoes", "enquiry", "default", "mainproject"}:
        return True
    if "devdoes" in folded or folded.endswith("mainproject") or folded.endswith("workspace"):
        return True
    return folded in {
        "healthcare",
        "healthcareclinics",
        "healthcareandclinics",
        "realestate",
        "realestatebuilders",
    }


def _step1(project: Any) -> Dict[str, Any]:
    if project is None:
        return {}
    profile = project.training_profile or {}
    data = profile.get("training_data") if isinstance(profile, dict) else None
    step1 = data.get("step1") if isinstance(data, dict) else None
    return step1 if isinstance(step1, dict) else {}


def _fact_line(concept: str, *labels: str) -> str:
    for label in labels:
        match = re.search(rf"^{re.escape(label)}:\s*(.+)$", concept or "", re.MULTILINE | re.IGNORECASE)
        if match:
            value = match.group(1).strip()
            if value and not is_platform_brand(value):
                return value
    return ""


def spoken_identity(project: Any, concept: str = "", org_name: Optional[str] = None) -> Tuple[str, str]:
    """Company and project the agent should say, taken from the Training Room."""
    step1 = _step1(project)
    business = str(step1.get("business_name") or "").strip()
    offerings = step1.get("offerings") if isinstance(step1.get("offerings"), list) else []
    offering = ""
    for item in offerings:
        if isinstance(item, dict):
            offering = str(item.get("name") or "").strip()
            if offering and not is_platform_brand(offering):
                break
            offering = ""
    project_label = ((project.name if project else "") or "").strip()

    company = business if not is_platform_brand(business) else ""
    if not company:
        company = _fact_line(concept, "Company Name", "Business Name")
    if not company and org_name and not is_platform_brand(org_name):
        company = org_name.strip()

    if project_label and not is_platform_brand(project_label) and project_label.lower() != company.lower():
        spoken_project = project_label
    elif offering and offering.lower() != company.lower():
        spoken_project = offering
    else:
        spoken_project = _fact_line(concept, "Project Name") or offering
    if is_platform_brand(spoken_project):
        spoken_project = company
    return company, spoken_project or company


def _blank_or_stock(text: Optional[str], stock_prefix: str) -> bool:
    value = (text or "").strip()
    return not value or value.startswith(stock_prefix)


def _welcome_from_profile(project: Any) -> str:
    if project is None:
        return ""
    profile = project.training_profile or {}
    data = profile.get("training_data") if isinstance(profile, dict) else None
    step2 = data.get("step2") if isinstance(data, dict) else None
    if isinstance(step2, dict):
        return str(step2.get("welcome_message") or "").strip()
    return ""


def resolve_call_training(db: Session, org_id: str, project_id: Optional[str]) -> Dict[str, Optional[str]]:
    from app.models.models import AgentConfig, Project

    project = None
    if project_id:
        project = (
            db.query(Project)
            .filter(Project.id == project_id, Project.organization_id == org_id)
            .first()
        )

    project_cfg = None
    if project_id:
        project_cfg = (
            db.query(AgentConfig)
            .filter(AgentConfig.organization_id == org_id, AgentConfig.project_id == project_id)
            .order_by(AgentConfig.updated_at.desc())
            .first()
        )
    org_cfg = (
        db.query(AgentConfig)
        .filter(AgentConfig.organization_id == org_id, AgentConfig.project_id.is_(None))
        .order_by(AgentConfig.updated_at.desc())
        .first()
    )

    source = None
    if project_cfg and not _blank_or_stock(project_cfg.system_instructions, STOCK_INSTRUCTIONS):
        source = project_cfg
    elif org_cfg and not _blank_or_stock(org_cfg.system_instructions, STOCK_INSTRUCTIONS):
        source = org_cfg

    concept = (source.system_instructions or "").strip() if source else ""

    from app.models.models import KnowledgeDocument

    docs_q = db.query(KnowledgeDocument).filter(
        KnowledgeDocument.organization_id == org_id,
        KnowledgeDocument.status != "FAILED",
    )
    if project_id:
        docs = (
            docs_q.filter(
                (KnowledgeDocument.project_id == project_id) | (KnowledgeDocument.project_id.is_(None))
            )
            .order_by(KnowledgeDocument.created_at.asc())
            .all()
        )
    else:
        docs = docs_q.filter(KnowledgeDocument.project_id.is_(None)).order_by(KnowledgeDocument.created_at.asc()).all()
    extra_docs = [f"{doc.title}:\n{doc.content.strip()}" for doc in docs if doc.content and doc.content.strip()]
    if extra_docs:
        joined_docs = "\n\n".join(extra_docs)
        concept = f"{concept}\n\n{joined_docs}".strip() if concept else joined_docs

    name_cfg = project_cfg or source
    agent_name = (name_cfg.name or "").strip() if name_cfg else ""
    if agent_name == STOCK_AGENT_NAME:
        agent_name = ""

    greeting = ""
    if project_cfg and not _blank_or_stock(project_cfg.greeting_text, STOCK_GREETING):
        greeting = (project_cfg.greeting_text or "").strip()
    elif source and not _blank_or_stock(source.greeting_text, STOCK_GREETING):
        greeting = (source.greeting_text or "").strip()

    welcome = _welcome_from_profile(project) or greeting

    from app.models.models import Organization, Project as ProjectModel

    org = db.query(Organization).filter(Organization.id == org_id).first()
    name_project = project
    if name_project is None:
        name_project = (
            db.query(ProjectModel)
            .filter(ProjectModel.organization_id == org_id, ProjectModel.is_default.is_(True))
            .first()
        )
    company_name, spoken_project = spoken_identity(
        name_project,
        concept,
        org.name if org else None,
    )

    return {
        "concept": concept,
        "welcome_message": welcome or None,
        "agent_name": agent_name or None,
        "project_name": spoken_project,
        "company_name": company_name,
    }
