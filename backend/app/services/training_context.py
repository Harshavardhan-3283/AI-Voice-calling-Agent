"""Training Room text for one outbound call.

The selected project's AgentConfig is the concept. An empty or stock default
falls back to the organization-level config (project_id IS NULL), never to
another project's training. The spoken opening is step 2's welcome message.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

STOCK_INSTRUCTIONS = "You are an empathetic, intelligent Telugu-speaking AI sales assistant."
STOCK_GREETING = "నమస్కారం! నేను Agent నుండి"
STOCK_AGENT_NAME = "Telugu Sales Agent"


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

    return {
        "concept": concept,
        "welcome_message": welcome or None,
        "agent_name": agent_name or None,
        "project_name": ((project.name if project else "") or "").strip(),
    }
