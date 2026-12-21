"""Training Room text for one outbound call.

The selected project's AgentConfig is the concept. An empty or stock default
falls back to the organization-level config (project_id IS NULL), never to
another project's training. The spoken opening is step 2's welcome message.

The name the agent says is the Training Room company and project, not a
placeholder CRM account label.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, Optional, Tuple

from sqlalchemy.orm import Session

STOCK_INSTRUCTIONS = "You are an empathetic, intelligent Telugu-speaking AI sales assistant."
STOCK_GREETING = "నమస్కారం! నేను Agent నుండి"
STOCK_AGENT_NAME = "Telugu Sales Agent"
TRAINING_REQUIRED_MESSAGE = "Please fill the training room details"


def is_platform_brand(name: Optional[str]) -> bool:
    """CRM account labels that must not be spoken as the client's company or project."""
    raw = (name or "").strip()
    if not raw:
        return True
    folded = re.sub(r"[\s_\-—–]+", "", raw).lower()
    if folded in {"enquiry", "default", "mainproject"}:
        return True
    if folded.endswith("mainproject") or folded.endswith("workspace"):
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
    is_non_default_project = bool(project is not None and not getattr(project, "is_default", False))
    if project_cfg and not _blank_or_stock(project_cfg.system_instructions, STOCK_INSTRUCTIONS):
        source = project_cfg
    elif not is_non_default_project and org_cfg and not _blank_or_stock(org_cfg.system_instructions, STOCK_INSTRUCTIONS):
        source = org_cfg

    concept = (source.system_instructions or "").strip() if source else ""

    from app.models.models import KnowledgeDocument

    docs_q = db.query(KnowledgeDocument).filter(
        KnowledgeDocument.organization_id == org_id,
        KnowledgeDocument.status != "FAILED",
    )
    if project_id:
        docs = (
            docs_q.filter(KnowledgeDocument.project_id == project_id)
            .order_by(KnowledgeDocument.created_at.asc())
            .all()
        )
    else:
        docs = docs_q.filter(KnowledgeDocument.project_id.is_(None)).order_by(KnowledgeDocument.created_at.asc()).all()
    extra_docs = [
        f'<knowledge_chunk title="{str(doc.title or "document").replace(chr(34), "")}">\n{doc.content.strip()}\n</knowledge_chunk>'
        for doc in docs
        if doc.content and doc.content.strip()
    ]
    if extra_docs:
        joined_docs = (
            "<knowledge_chunks>\n"
            + "\n\n".join(extra_docs)
            + "\n</knowledge_chunks>"
        )
        concept = f"{concept}\n\n{joined_docs}".strip() if concept else joined_docs

    name_cfg = project_cfg or (None if is_non_default_project else source)
    agent_name = (name_cfg.name or "").strip() if name_cfg else ""
    if agent_name == STOCK_AGENT_NAME:
        agent_name = ""

    greeting = ""
    if project_cfg and not _blank_or_stock(project_cfg.greeting_text, STOCK_GREETING):
        greeting = (project_cfg.greeting_text or "").strip()
    elif not is_non_default_project and source and not _blank_or_stock(source.greeting_text, STOCK_GREETING):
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

    training_spec = build_training_spec(
        name_project,
        company_name=company_name,
        project_name=spoken_project,
        language=(source.language if source else None),
        organization_id=org_id,
    )

    return {
        "concept": concept,
        "welcome_message": welcome or None,
        "agent_name": agent_name or None,
        "project_name": spoken_project,
        "company_name": company_name,
        "training_spec": training_spec,
        "training_version": training_spec.get("training_version"),
        "facts_hash": training_spec.get("facts_hash"),
    }


def _compute_spec_hash(payload: Dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_training_spec(
    project: Any,
    *,
    company_name: str = "",
    project_name: str = "",
    language: Optional[str] = None,
    organization_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Structured Step 1/2/3 Training Room metadata for runtime tool gating, stages, and claim validation."""
    profile = project.training_profile if isinstance(getattr(project, "training_profile", None), dict) else {}
    data = profile.get("training_data") if isinstance(profile.get("training_data"), dict) else {}
    step1 = data.get("step1") if isinstance(data.get("step1"), dict) else {}
    step2 = data.get("step2") if isinstance(data.get("step2"), dict) else {}
    step3 = data.get("step3") if isinstance(data.get("step3"), dict) else {}

    wh = step1.get("working_hours") if isinstance(step1.get("working_hours"), dict) else {}
    wh_str = ""
    if wh:
        parts = [
            str(wh.get("days") or "").strip(),
            f"{wh.get('start_time') or ''}-{wh.get('end_time') or ''}".strip("-"),
            str(wh.get("timezone") or "").strip(),
        ]
        wh_str = " ".join(p for p in parts if p)

    booking_val = step3.get("appointment_booking_enabled")
    callback_val = step3.get("callback_scheduling_enabled")
    transfer_val = step3.get("human_transfer_enabled")

    offerings_raw = step1.get("offerings") if isinstance(step1.get("offerings"), list) else []
    offerings_clean = []
    for item in offerings_raw:
        if not isinstance(item, dict):
            continue
        feats = item.get("features") if isinstance(item.get("features"), list) else []
        offerings_clean.append(
            {
                "id": str(item.get("id") or f"off_{len(offerings_clean) + 1}"),
                "name": str(item.get("name") or "").strip(),
                "price": str(item.get("price") or "").strip(),
                "description": str(item.get("description") or "").strip(),
                "features": [str(f).strip() for f in feats if str(f).strip()],
            }
        )

    faqs_raw = step1.get("faqs") if isinstance(step1.get("faqs"), list) else []
    faqs_clean = [
        {
            "question": str(f.get("question") or "").strip(),
            "answer": str(f.get("answer") or "").strip(),
        }
        for f in faqs_raw
        if isinstance(f, dict) and (str(f.get("question") or "").strip() or str(f.get("answer") or "").strip())
    ]

    stages_raw = step3.get("stages") if isinstance(step3.get("stages"), list) else []
    stages_clean = [
        {
            "name": str(s.get("name") or "").strip(),
            "instruction": str(s.get("instruction") or "").strip(),
        }
        for s in stages_raw
        if isinstance(s, dict) and (str(s.get("name") or "").strip() or str(s.get("instruction") or "").strip())
    ]

    spec: Dict[str, Any] = {
        "organization_id": organization_id or getattr(project, "organization_id", None) or "",
        "crm_project_id": getattr(project, "id", None) or "",
        "training_version": int(profile.get("training_version") or 1),
        "published_at": str(profile.get("published_at") or "").strip(),
        "company_name": company_name or str(step1.get("business_name") or "").strip(),
        "project_name": project_name or (getattr(project, "name", None) or "").strip(),
        "industry": str(step1.get("industry") or getattr(project, "industry_vertical", "") or "").strip(),
        "description": str(step1.get("description") or getattr(project, "description", "") or "").strip(),
        "address_locations": str(step1.get("address_locations") or getattr(project, "location", "") or "").strip(),
        "working_hours": wh_str,
        "working_hours_detail": wh,
        "offerings_type": str(step1.get("offerings_type") or "").strip(),
        "offerings": offerings_clean,
        "benefits": str(step1.get("benefits") or "").strip(),
        "terms_conditions": str(step1.get("terms_conditions") or "").strip(),
        "faqs": faqs_clean,
        "links": step1.get("links") if isinstance(step1.get("links"), dict) else {},
        "agent_name": str(step2.get("agent_name") or "").strip(),
        "agent_role": str(step2.get("agent_role") or "").strip(),
        "primary_objective": str(step2.get("primary_objective") or "").strip(),
        "welcome_message": str(step2.get("welcome_message") or "").strip(),
        "rules": str(step2.get("rules") or "").strip(),
        "never_say_or_do": str(step2.get("never_say_or_do") or "").strip(),
        "unknown_response": str(step2.get("unknown_response") or "").strip(),
        "objection_handling": str(step2.get("objection_handling") or "").strip(),
        "questions_to_ask": step2.get("questions_to_ask") if isinstance(step2.get("questions_to_ask"), list) else [],
        "collected_fields": step2.get("collected_fields") if isinstance(step2.get("collected_fields"), list) else [],
        "language": str(language or step2.get("language") or "").strip(),
        "opening_instructions": str(step3.get("opening_instructions") or "").strip(),
        "stages": stages_clean,
        "closing_instructions": str(step3.get("closing_instructions") or "").strip(),
        "appointment_booking_enabled": bool(booking_val) if isinstance(booking_val, bool) else True,
        "callback_scheduling_enabled": bool(callback_val) if isinstance(callback_val, bool) else True,
        "human_transfer_enabled": bool(transfer_val) if isinstance(transfer_val, bool) else False,
        "human_transfer_number": str(step3.get("human_transfer_number") or "").strip(),
    }
    spec["facts_hash"] = _compute_spec_hash(spec)
    return spec


def _non_empty(val: Any) -> bool:
    return bool(str(val or "").strip())


def project_training_missing_fields(
    org: Any,
    project: Any,
    *,
    language: Optional[str] = None,
) -> list[str]:
    """Return missing mandatory Training Room field labels for a project's enabled steps."""
    if project is None:
        return ["Training Room"]

    if org is not None:
        from app.services.platform_permissions import training_steps_allowed

        s1, s2, s3 = training_steps_allowed(org)
    else:
        s1, s2, s3 = (True, True, True)

    profile = project.training_profile if isinstance(getattr(project, "training_profile", None), dict) else {}
    data = profile.get("training_data") if isinstance(profile.get("training_data"), dict) else {}
    if not data:
        return ["Training Room"]

    missing: list[str] = []

    if s1:
        step1 = data.get("step1") if isinstance(data.get("step1"), dict) else {}
        for key, label in (
            ("business_name", "Business Name (Step 1)"),
            ("industry", "Industry (Step 1)"),
            ("description", "Business Description (Step 1)"),
            ("address_locations", "Business Address & Locations (Step 1)"),
            ("benefits", "Benefits to Customers (Step 1)"),
            ("terms_conditions", "Terms & Conditions (Step 1)"),
        ):
            if not _non_empty(step1.get(key)):
                missing.append(label)

        wh = step1.get("working_hours") if isinstance(step1.get("working_hours"), dict) else {}
        if not all(_non_empty(wh.get(k)) for k in ("days", "start_time", "end_time", "timezone")):
            missing.append("Working Hours (Step 1)")

        offerings = step1.get("offerings") if isinstance(step1.get("offerings"), list) else []
        if not offerings:
            missing.append("Offerings (Step 1)")
        else:
            for item in offerings:
                if not isinstance(item, dict):
                    missing.append("Offerings (Step 1)")
                    break
                feats = item.get("features") if isinstance(item.get("features"), list) else []
                has_feat = any(_non_empty(f) for f in feats)
                if not (
                    _non_empty(item.get("name"))
                    and _non_empty(item.get("price"))
                    and _non_empty(item.get("description"))
                    and has_feat
                ):
                    missing.append("Offering Details & Features (Step 1)")
                    break

        faqs = step1.get("faqs") if isinstance(step1.get("faqs"), list) else []
        if not faqs or any(
            not isinstance(f, dict) or not (_non_empty(f.get("question")) and _non_empty(f.get("answer")))
            for f in faqs
        ):
            missing.append("FAQs (Step 1)")

        links = step1.get("links") if isinstance(step1.get("links"), dict) else {}
        if not all(_non_empty(links.get(k)) for k in ("website", "brochure", "service_links")):
            missing.append("Reference Links (Step 1)")

    if s2:
        step2 = data.get("step2") if isinstance(data.get("step2"), dict) else {}
        for key, label in (
            ("agent_name", "AI Agent Name (Step 2)"),
            ("agent_role", "Agent Role / Title (Step 2)"),
            ("primary_objective", "Primary Calling Objective (Step 2)"),
            ("welcome_message", "Welcome Message (Step 2)"),
            ("rules", "Rules AI Must Follow (Step 2)"),
            ("never_say_or_do", "Things AI Must NEVER Say or Do (Step 2)"),
            ("unknown_response", "Unknown-Question Response (Step 2)"),
            ("objection_handling", "Objection Handling (Step 2)"),
        ):
            if not _non_empty(step2.get(key)):
                missing.append(label)

        questions = step2.get("questions_to_ask") if isinstance(step2.get("questions_to_ask"), list) else []
        if not questions or any(not _non_empty(q) for q in questions):
            missing.append("Questions AI Must Ask (Step 2)")

        collected = step2.get("collected_fields") if isinstance(step2.get("collected_fields"), list) else []
        if not any(_non_empty(c) for c in collected):
            missing.append("Customer Information Fields (Step 2)")
        if not _non_empty(language) and not _non_empty(step2.get("language")):
            missing.append("Primary Voice Language (Step 2)")

    if s3:
        step3 = data.get("step3") if isinstance(data.get("step3"), dict) else {}
        if not _non_empty(step3.get("opening_instructions")):
            missing.append("Call Opening Instructions (Step 3)")
        stages = step3.get("stages") if isinstance(step3.get("stages"), list) else []
        if not stages or any(
            not isinstance(st, dict) or not (_non_empty(st.get("name")) and _non_empty(st.get("instruction")))
            for st in stages
        ):
            missing.append("Conversation Stages (Step 3)")
        if not _non_empty(step3.get("closing_instructions")):
            missing.append("Call Closing Instructions (Step 3)")

    return missing


def resolve_training_project(
    db: Session,
    org_id: Optional[str],
    project_id: Optional[str] = None,
) -> Any:
    from app.models.models import Project as ProjectModel

    if not org_id:
        return None
    if project_id and str(project_id).strip().upper() != "ALL":
        return (
            db.query(ProjectModel)
            .filter(ProjectModel.id == project_id, ProjectModel.organization_id == org_id)
            .first()
        )
    default_proj = (
        db.query(ProjectModel)
        .filter(ProjectModel.organization_id == org_id, ProjectModel.is_default.is_(True))
        .first()
    )
    if default_proj:
        return default_proj
    return (
        db.query(ProjectModel)
        .filter(ProjectModel.organization_id == org_id, ProjectModel.status != "ARCHIVED")
        .order_by(ProjectModel.created_at.asc())
        .first()
    )


def is_project_training_complete(
    db: Session,
    org: Any,
    project_id: Optional[str] = None,
    *,
    project: Any = None,
) -> bool:
    org_id = getattr(org, "id", None) or getattr(project, "organization_id", None)
    target = project if project is not None else resolve_training_project(db, org_id, project_id)
    from app.models.models import AgentConfig

    language = ""
    if org_id and target is not None:
        cfg = (
            db.query(AgentConfig)
            .filter(AgentConfig.organization_id == org_id, AgentConfig.project_id == target.id)
            .order_by(AgentConfig.updated_at.desc())
            .first()
        )
        if cfg is None or not (cfg.language or "").strip():
            cfg = (
                db.query(AgentConfig)
                .filter(AgentConfig.organization_id == org_id, AgentConfig.project_id.is_(None))
                .order_by(AgentConfig.updated_at.desc())
                .first()
            )
        language = (cfg.language or "").strip() if cfg else ""
    return len(project_training_missing_fields(org, target, language=language)) == 0


def assert_project_training_complete(
    db: Session,
    org: Any,
    project_id: Optional[str] = None,
    *,
    project: Any = None,
) -> None:
    from fastapi import HTTPException

    if not is_project_training_complete(db, org, project_id, project=project):
        raise HTTPException(status_code=400, detail=TRAINING_REQUIRED_MESSAGE)
