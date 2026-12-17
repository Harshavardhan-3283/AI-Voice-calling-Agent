"""Client for the Telugu voice platform's CRM integration API (/crm/v1).

- sync_organization(): pushes a client's agent settings (Agent page + knowledge base) so the voice
  agent speaks about that client's business (PUT /crm/v1/tenants/{organization_id}).
- dial_lead(): queues a real call for a CRM lead (POST /crm/v1/dial). The voice platform applies the
  calling rules (allowlist outside production, DNC, 09:00-21:00 IST, attempts, concurrency).

Configured with VOICE_PLATFORM_URL and VOICE_PLATFORM_TOKEN. Never logs tokens or full phone numbers.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, Optional

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import AgentConfig, KnowledgeDocument, Organization

logger = logging.getLogger(__name__)

ALLOWED_VOICES = ("roopa", "kavitha", "priya", "shreya", "rahul", "aditya")
MAX_FACTS_CHARS = 8000
_TELUGU = re.compile(r"[ఀ-౿]")
_DEFAULT_INSTRUCTIONS = (AgentConfig.__table__.c.system_instructions.default.arg or "").strip()

LANGUAGE_CODE_MAP = {
    "telugu": "te-IN",
    "hindi": "hi-IN",
    "kannada": "kn-IN",
    "tamil": "ta-IN",
    "malayalam": "ml-IN",
    "marathi": "mr-IN",
    "bengali": "bn-IN",
    "gujarati": "gu-IN",
    "punjabi": "pa-IN",
    "odia": "od-IN",
    "english": "en-IN",
}


@dataclass
class VoiceResult:
    ok: bool
    status_code: int
    data: Dict[str, Any]
    error: Optional[str] = None


def is_configured() -> bool:
    return bool(settings.VOICE_PLATFORM_URL and settings.VOICE_PLATFORM_TOKEN)


def _headers() -> Dict[str, str]:
    return {"Authorization": f"Bearer {settings.VOICE_PLATFORM_TOKEN}", "Content-Type": "application/json"}


def _result(resp: httpx.Response) -> VoiceResult:
    try:
        data = resp.json()
    except ValueError:
        data = {}
    ok = 200 <= resp.status_code < 300
    error = None if ok else str(data.get("error") or data.get("message") or f"HTTP {resp.status_code}")
    return VoiceResult(ok=ok, status_code=resp.status_code, data=data if isinstance(data, dict) else {}, error=error)


def build_agent_payload(db: Session, org_id: str, project_id: Optional[str] = None) -> Dict[str, Any]:
    """Maps the CRM's Agent page and knowledge base to the voice platform's client settings (scoped per project)."""
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise ValueError("organization not found")
    if project_id:
        cfg = (
            db.query(AgentConfig)
            .filter(AgentConfig.organization_id == org_id, AgentConfig.project_id == project_id)
            .order_by(AgentConfig.updated_at.desc())
            .first()
        )
        docs = (
            db.query(KnowledgeDocument)
            .filter(
                KnowledgeDocument.organization_id == org_id,
                KnowledgeDocument.project_id == project_id,
                KnowledgeDocument.status != "FAILED",
            )
            .order_by(KnowledgeDocument.created_at.desc())
            .all()
        )
    else:
        cfg = (
            db.query(AgentConfig)
            .filter(AgentConfig.organization_id == org_id, AgentConfig.project_id.is_(None))
            .order_by(AgentConfig.updated_at.desc())
            .first()
        ) or (
            db.query(AgentConfig)
            .filter(AgentConfig.organization_id == org_id)
            .order_by(AgentConfig.updated_at.desc())
            .first()
        )
        docs = (
            db.query(KnowledgeDocument)
            .filter(
                KnowledgeDocument.organization_id == org_id,
                KnowledgeDocument.project_id.is_(None),
                KnowledgeDocument.status != "FAILED",
            )
            .order_by(KnowledgeDocument.created_at.desc())
            .all()
        )

    parts = []
    instructions = (cfg.system_instructions or "").strip() if cfg else ""
    if instructions and instructions != _DEFAULT_INSTRUCTIONS:
        parts.append(f"Business details:\n{instructions}")
    for doc in docs:
        if doc.content and doc.content.strip():
            parts.append(f"{doc.title}:\n{doc.content.strip()}")
    facts = "\n\n".join(parts)[:MAX_FACTS_CHARS]

    from app.services.training_context import resolve_call_training

    spoken = resolve_call_training(db, org_id, project_id)
    agent: Dict[str, Any] = {
        "company_name": (spoken.get("company_name") or org.name)[:128],
        "project_name": (spoken.get("project_name") or spoken.get("company_name") or org.name)[:128],
        "project_facts": facts,
    }
    # The agent name is spoken in the Telugu greeting; only Telugu-script names are sent.
    if cfg and cfg.name and _TELUGU.search(cfg.name) and not re.search(r"[{}]", cfg.name):
        agent["agent_name"] = cfg.name.strip()[:64]
    voice = ((cfg.voice_id if cfg else "") or "").strip().lower().split(" ")[0]
    if voice in ALLOWED_VOICES:
        agent["voice"] = voice

    lang_raw = ((cfg.language if cfg else "") or "").lower()
    mapped_lang = "te-IN"
    for k, v in LANGUAGE_CODE_MAP.items():
        if k in lang_raw or v.lower() in lang_raw:
            mapped_lang = v
            break
    agent["language_mode"] = mapped_lang

    return {"name": org.name[:255], "agent": agent}


def sync_organization(db: Session, org_id: str, project_id: Optional[str] = None) -> VoiceResult:
    """PUT /crm/v1/tenants/{org_id}. Never raises; returns the result."""
    if not is_configured():
        return VoiceResult(ok=False, status_code=0, data={}, error="voice platform not configured")
    try:
        payload = build_agent_payload(db, org_id, project_id=project_id)
        with httpx.Client(timeout=10.0) as client:
            resp = client.put(
                f"{settings.VOICE_PLATFORM_URL}/crm/v1/tenants/{org_id}", json=payload, headers=_headers()
            )
        result = _result(resp)
    except Exception as e:  # noqa: BLE001
        result = VoiceResult(ok=False, status_code=0, data={}, error=type(e).__name__)
    if not result.ok:
        logger.warning("[voice] organization %s sync failed: %s", org_id, result.error)
    return result


async def dial_lead(
    *,
    org_id: str,
    crm_lead_id: str,
    name: str,
    phone: str,
    project: Optional[str],
    source: Optional[str],
    consent_text: str,
    language_mode: Optional[str] = None,
    concept: Optional[str] = None,
    welcome_message: Optional[str] = None,
    agent_name: Optional[str] = None,
    crm_project_id: Optional[str] = None,
    call_type: Optional[str] = None,
    training_spec: Optional[Dict[str, Any]] = None,
) -> VoiceResult:
    """POST /crm/v1/dial. Never raises; returns the result (2xx = queued or already queued)."""
    body = {
        "organization_ref": org_id,
        "crm_lead_id": crm_lead_id,
        "name": name[:255],
        "phone": phone,
        "project": (project or "")[:255] or None,
        "source": (source or "crm")[:100],
        "consent_text": consent_text[:2000],
    }
    if call_type:
        body["call_type"] = call_type
    if language_mode:
        body["language_mode"] = language_mode
    if concept:
        body["concept"] = concept[:32000]
    if welcome_message:
        body["welcome_message"] = welcome_message[:2000]
    if agent_name:
        body["agent_name"] = agent_name[:255]
    if crm_project_id:
        body["crm_project_id"] = crm_project_id[:128]
    if training_spec:
        body["training_spec"] = training_spec
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(f"{settings.VOICE_PLATFORM_URL}/crm/v1/dial", json=body, headers=_headers())
        return _result(resp)
    except Exception as e:  # noqa: BLE001
        logger.warning("[voice] dial request for lead %s failed: %s", crm_lead_id, type(e).__name__)
        return VoiceResult(ok=False, status_code=0, data={}, error="voice platform unreachable")
