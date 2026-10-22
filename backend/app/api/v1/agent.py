from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import require_client_org_id, get_current_user
from app.models.models import AgentConfig, KnowledgeDocument, AuditLog, User
from app.services import voice_platform_service as voice_platform
from app.schemas.schemas import (
    AgentConfigOut, AgentConfigUpdate, KnowledgeDocumentOut, KnowledgeDocumentCreate
)

router = APIRouter()

@router.get("/config", response_model=AgentConfigOut)
def get_agent_config(
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    config = (
        db.query(AgentConfig)
        .filter(AgentConfig.organization_id == org_id)
        .order_by(AgentConfig.updated_at.desc())
        .first()
    )
    if not config:
        raise HTTPException(status_code=404, detail="Agent configuration not found")
    return config

@router.put("/config", response_model=AgentConfigOut)
def update_agent_config(
    payload: AgentConfigUpdate,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    config = (
        db.query(AgentConfig)
        .filter(AgentConfig.organization_id == org_id)
        .order_by(AgentConfig.updated_at.desc())
        .first()
    )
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
        details={"agent_id": config.id, "updated_fields": list(payload.model_dump(exclude_unset=True).keys())},
    )
    db.add(audit)
    db.commit()

    # Keep the voice agent in step with the Agent page (best effort; failures are logged).
    if voice_platform.is_configured():
        voice_platform.sync_organization(db, org_id)
    return config

@router.get("/knowledge", response_model=List[KnowledgeDocumentOut])
def list_knowledge_documents(
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    docs = (
        db.query(KnowledgeDocument)
        .filter(KnowledgeDocument.organization_id == org_id)
        .order_by(KnowledgeDocument.created_at.desc())
        .all()
    )
    return docs

@router.post("/knowledge", response_model=KnowledgeDocumentOut)
def add_knowledge_document(
    payload: KnowledgeDocumentCreate,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    doc = KnowledgeDocument(
        organization_id=org_id,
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
        voice_platform.sync_organization(db, org_id)
    return doc
