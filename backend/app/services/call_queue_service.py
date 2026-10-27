"""
Persistent outbound call queue worker.

- Jobs live in SQLite `call_jobs` (authoritative).
- Per-org concurrency from Organization.concurrency_limit.
- Idempotency via unique idempotency_key.
- Crash recovery: RUNNING jobs older than stale window reset to QUEUED.
- Bounded retries with exponential backoff.
- Does not place live carrier calls when providers are unconfigured
  (lead_orchestrator / plivo still use sandbox/simulated path).
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.models import CallJob, Organization, Lead

logger = logging.getLogger(__name__)

_worker_task: Optional[asyncio.Task] = None
_stop = False

STALE_RUNNING_SECONDS = 15 * 60
POLL_INTERVAL_SECONDS = 2.0
MAX_ATTEMPTS_DEFAULT = 3


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def enqueue_outbound_call(
    db: Session,
    *,
    organization_id: str,
    project_id: Optional[str] = None,
    name: str,
    phone: str,
    lead_id: Optional[str] = None,
    call_source: str = "INSTANT_MANUAL",
    idempotency_key: Optional[str] = None,
    batch_id: Optional[str] = None,
    payload: Optional[Dict[str, Any]] = None,
    max_attempts: int = MAX_ATTEMPTS_DEFAULT,
) -> Dict[str, Any]:
    """Insert a QUEUED job. Duplicate idempotency_key returns existing job."""
    key = idempotency_key or f"job_{organization_id}_{phone}_{uuid.uuid4().hex}"
    existing = db.query(CallJob).filter(CallJob.idempotency_key == key).first()
    if existing:
        return {
            "success": True,
            "duplicate": True,
            "job_id": existing.id,
            "status": existing.status,
            "idempotency_key": existing.idempotency_key,
        }

    org = db.query(Organization).filter(Organization.id == organization_id).first()
    if not org:
        return {"success": False, "error": "Organization not found"}
    if (org.status or "").upper() == "DEACTIVATED":
        return {"success": False, "error": "Client account is deactivated — outbound queue rejected"}

    from app.services.project_service import resolve_write_project_id

    try:
        resolved_pid = resolve_write_project_id(db, organization_id, project_id or (payload or {}).get("project_id"))
    except ValueError:
        resolved_pid = None

    job = CallJob(
        id=f"job_{int(time.time())}_{uuid.uuid4().hex[:8]}",
        organization_id=organization_id,
        project_id=resolved_pid,
        lead_id=lead_id,
        phone=phone,
        name=name,
        status="QUEUED",
        idempotency_key=key,
        call_source=(call_source or "INSTANT_MANUAL").upper(),
        attempts=0,
        max_attempts=max_attempts,
        next_attempt_at=_utcnow(),
        payload=payload or {},
        batch_id=batch_id,
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return {
        "success": True,
        "duplicate": False,
        "job_id": job.id,
        "status": job.status,
        "idempotency_key": job.idempotency_key,
    }


def recover_stale_jobs(db: Session) -> int:
    """Reset RUNNING jobs stuck past stale window (process crash)."""
    cutoff = _utcnow() - timedelta(seconds=STALE_RUNNING_SECONDS)
    rows = (
        db.query(CallJob)
        .filter(CallJob.status == "RUNNING")
        .filter((CallJob.started_at == None) | (CallJob.started_at < cutoff))  # noqa: E711
        .all()
    )
    for job in rows:
        job.status = "QUEUED"
        job.last_error = (job.last_error or "") + " | recovered after stale RUNNING"
        job.updated_at = _utcnow()
        job.next_attempt_at = _utcnow()
    if rows:
        db.commit()
        logger.warning("[CallQueue] Recovered %s stale RUNNING jobs", len(rows))
    return len(rows)


def _org_in_flight(db: Session, org_id: str) -> int:
    return (
        db.query(CallJob)
        .filter(CallJob.organization_id == org_id, CallJob.status == "RUNNING")
        .count()
    )


def claim_next_jobs(db: Session, limit: int = 20) -> list[CallJob]:
    """Claim QUEUED jobs respecting per-org concurrency."""
    now = _utcnow()
    candidates = (
        db.query(CallJob)
        .filter(CallJob.status == "QUEUED", CallJob.next_attempt_at <= now)
        .order_by(CallJob.created_at.asc())
        .limit(200)
        .all()
    )
    claimed: list[CallJob] = []
    org_slots: Dict[str, int] = {}

    for job in candidates:
        if len(claimed) >= limit:
            break
        org = db.query(Organization).filter(Organization.id == job.organization_id).first()
        if not org or (org.status or "").upper() == "DEACTIVATED":
            job.status = "CANCELLED"
            job.last_error = "Organization missing or deactivated"
            job.updated_at = now
            continue
        if (payload := (job.payload or {})).get("is_auto_retry"):
            from app.models.models import CallingSettings
            c_set = db.query(CallingSettings).filter(CallingSettings.organization_id == job.organization_id).first()
            if not c_set or not c_set.auto_call_failed_attempts:
                # Auto-calling disabled: do not initiate queued automatic retries
                continue

        conc = max(1, int(org.concurrency_limit or 5))
        if job.organization_id not in org_slots:
            org_slots[job.organization_id] = conc - _org_in_flight(db, job.organization_id)
        if org_slots[job.organization_id] <= 0:
            continue
        job.status = "RUNNING"
        job.started_at = now
        job.updated_at = now
        job.attempts = int(job.attempts or 0) + 1
        org_slots[job.organization_id] -= 1
        claimed.append(job)

    db.commit()
    return claimed


async def process_job(job_id: str) -> None:
    from app.services.lead_orchestrator import lead_orchestrator

    db = SessionLocal()
    try:
        job = db.query(CallJob).filter(CallJob.id == job_id).first()
        if not job or job.status != "RUNNING":
            return
        payload = job.payload or {}
        orig_call_id = payload.get("original_call_id")
        if orig_call_id:
            from app.models.models import CallSession
            p_call = db.query(CallSession).filter(CallSession.id == orig_call_id).first()
            if p_call:
                p_call.retry_status = "CALLING"
                db.commit()

        try:
            result = await lead_orchestrator.execute_instant_lead_call(
                db_sql=db,
                name=job.name,
                phone=job.phone,
                project_id=job.project_id or payload.get("project_id"),
                email=payload.get("email"),
                city=payload.get("city", "Hyderabad"),
                lead_context=payload.get("lead_context", "Queued outbound call"),
                target_goal=payload.get("target_goal", "Book Consultation"),
                voice_speaker=payload.get("voice_speaker", "pavithra"),
                dialect=payload.get("dialect", "Telugu (Standard)"),
                organization_id=job.organization_id,
                source=payload.get("source", "Call Queue"),
                call_source=job.call_source or "INSTANT_MANUAL",
                direction="OUTBOUND",
                platform_source=payload.get("platform_source", "Queue Worker"),
                form_submission_id=payload.get("form_submission_id"),
                idempotency_key=job.idempotency_key,
                book_appointment=bool(payload.get("book_appointment", True)),
                original_call_id=orig_call_id,
                retry_attempt=int(payload.get("retry_attempt", 0)),
                retry_source=payload.get("retry_source", "AUTOMATIC" if payload.get("is_auto_retry") else None),
            )
            if result.get("success") is False and result.get("error"):
                raise RuntimeError(result.get("error"))

            job.status = "COMPLETED"
            job.call_session_id = result.get("call_id")
            job.completed_at = _utcnow()
            job.updated_at = _utcnow()
            job.last_error = None
            if job.lead_id:
                lead = db.query(Lead).filter(Lead.id == job.lead_id).first()
                if lead and lead.status in ("PENDING_CALL", "QUEUED_WAIT", "NEW"):
                    lead.status = "CONTACTED"
                    lead.updated_at = _utcnow()
            db.commit()
            logger.info("[CallQueue] Job %s completed call=%s", job.id, job.call_session_id)
        except Exception as exc:
            logger.exception("[CallQueue] Job %s failed: %s", job.id, exc)
            job.last_error = str(exc)[:2000]
            job.updated_at = _utcnow()
            if job.attempts >= (job.max_attempts or MAX_ATTEMPTS_DEFAULT):
                job.status = "DEAD"
                job.completed_at = _utcnow()
            else:
                backoff = min(300, 2 ** job.attempts * 5)
                job.status = "QUEUED"
                job.next_attempt_at = _utcnow() + timedelta(seconds=backoff)
                job.started_at = None
            db.commit()
    finally:
        db.close()


async def _worker_loop() -> None:
    global _stop
    logger.info("[CallQueue] Worker started")
    db = SessionLocal()
    try:
        recover_stale_jobs(db)
    finally:
        db.close()

    while not _stop:
        db = SessionLocal()
        try:
            recover_stale_jobs(db)
            jobs = claim_next_jobs(db, limit=10)
            job_ids = [j.id for j in jobs]
        finally:
            db.close()

        if job_ids:
            await asyncio.gather(*(process_job(jid) for jid in job_ids))
        else:
            await asyncio.sleep(POLL_INTERVAL_SECONDS)


def start_call_queue_worker() -> None:
    global _worker_task, _stop
    _stop = False
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.warning("[CallQueue] No running loop — worker not started")
        return
    if _worker_task and not _worker_task.done():
        return
    _worker_task = loop.create_task(_worker_loop(), name="call_queue_worker")
    logger.info("[CallQueue] Background worker scheduled")


def stop_call_queue_worker() -> None:
    global _stop, _worker_task
    _stop = True
    if _worker_task and not _worker_task.done():
        _worker_task.cancel()
    _worker_task = None
