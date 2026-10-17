"""Outbound AI campaigns — persisted jobs only; no hardcoded campaign statistics."""
from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Dict, Any, List, Optional
from pydantic import BaseModel
from sqlalchemy.orm import Session
from datetime import datetime, timezone
import time
import uuid

from app.core.database import get_db
from app.core.deps import require_client_org_id
from app.core.firebase import get_firestore_client
from app.models.models import Lead, CallJob, Organization
from app.services.call_queue_service import enqueue_outbound_call

router = APIRouter(tags=["Outbound AI Campaigns"])


class CreateCampaignRequest(BaseModel):
    name: str
    agent_name: Optional[str] = "Telugu Sales Agent"
    language: Optional[str] = "Telugu (Standard)"
    lead_ids: Optional[List[str]] = []
    concurrency: Optional[int] = None
    goal: Optional[str] = "Book Appointment"
    queue_calls: bool = True


@router.get("")
def list_campaigns(
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
) -> List[Dict[str, Any]]:
    """Derive campaign-like summaries from queued/completed CallJob batches for this tenant."""
    jobs = (
        db.query(CallJob)
        .filter(CallJob.organization_id == org_id)
        .order_by(CallJob.created_at.desc())
        .limit(500)
        .all()
    )
    by_batch: Dict[str, List[CallJob]] = {}
    for j in jobs:
        key = j.batch_id or j.id
        by_batch.setdefault(key, []).append(j)

    out: List[Dict[str, Any]] = []
    for batch_id, items in by_batch.items():
        completed = sum(1 for i in items if i.status == "COMPLETED")
        running = sum(1 for i in items if i.status == "RUNNING")
        queued = sum(1 for i in items if i.status == "QUEUED")
        failed = sum(1 for i in items if i.status in ("FAILED", "DEAD"))
        status = "RUNNING" if running else ("QUEUED" if queued else ("COMPLETED" if completed else "FAILED"))
        out.append({
            "id": batch_id,
            "name": f"Batch {batch_id[:16]}",
            "target_leads_count": len(items),
            "completed_calls": completed,
            "queued_calls": queued,
            "running_calls": running,
            "failed_calls": failed,
            "status": status,
            "created_at": items[-1].created_at.isoformat() if items[-1].created_at else None,
        })
    return out[:50]


@router.post("/create")
def create_campaign(
    req: CreateCampaignRequest,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
) -> Dict[str, Any]:
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    if (org.status or "").upper() == "DEACTIVATED":
        raise HTTPException(status_code=403, detail="Client deactivated")

    batch_id = f"camp_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    lead_ids = req.lead_ids or []
    leads = []
    if lead_ids:
        leads = (
            db.query(Lead)
            .filter(Lead.organization_id == org_id, Lead.id.in_(lead_ids))
            .all()
        )
    enqueued = 0
    duplicates = 0
    if req.queue_calls and leads:
        for lead in leads:
            res = enqueue_outbound_call(
                db,
                organization_id=org_id,
                name=lead.name or "Lead",
                phone=lead.phone,
                lead_id=lead.id,
                call_source="INSTANT_MANUAL",
                idempotency_key=f"camp_{batch_id}_{lead.id}",
                batch_id=batch_id,
                payload={
                    "source": req.name,
                    "target_goal": req.goal,
                    "platform_source": "Campaign",
                    "book_appointment": True,
                },
            )
            if res.get("duplicate"):
                duplicates += 1
            elif res.get("success"):
                enqueued += 1

    new_camp = {
        "id": batch_id,
        "name": req.name,
        "agent_name": req.agent_name,
        "language": req.language,
        "target_leads_count": len(leads),
        "enqueued": enqueued,
        "duplicates": duplicates,
        "completed_calls": 0,
        "status": "QUEUED" if enqueued else "CREATED",
        "concurrency": req.concurrency or org.concurrency_limit or 5,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    fs = get_firestore_client()
    if fs:
        try:
            fs.collection("campaigns").document(batch_id).set({**new_camp, "organization_id": org_id})
        except Exception:
            pass

    return new_camp


@router.post("/{campaign_id}/start")
def start_campaign(
    campaign_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
) -> Dict[str, Any]:
    """Jobs are already QUEUED — worker picks them up. This endpoint is a no-op ack."""
    count = (
        db.query(CallJob)
        .filter(CallJob.organization_id == org_id, CallJob.batch_id == campaign_id)
        .count()
    )
    if count == 0:
        raise HTTPException(status_code=404, detail="Campaign batch not found")
    return {"success": True, "campaign_id": campaign_id, "jobs": count, "message": "Queue worker will process jobs"}


@router.post("/{campaign_id}/pause")
def pause_campaign(
    campaign_id: str,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
) -> Dict[str, Any]:
    rows = (
        db.query(CallJob)
        .filter(
            CallJob.organization_id == org_id,
            CallJob.batch_id == campaign_id,
            CallJob.status == "QUEUED",
        )
        .all()
    )
    for j in rows:
        j.status = "CANCELLED"
    db.commit()
    return {"success": True, "cancelled": len(rows)}
