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

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.models import CallJob, Organization, Lead

logger = logging.getLogger(__name__)

_worker_task: Optional[asyncio.Task] = None
_stop = False

STALE_RUNNING_SECONDS = 15 * 60
POLL_INTERVAL_SECONDS = 2.0
MAX_ATTEMPTS_DEFAULT = 3

# The voice platform notifies the CRM only when a call completes, so unfinished
# voice calls are read back on this interval to see Busy / No answer / Failed.
VOICE_SYNC_INTERVAL_SECONDS = 60
VOICE_SYNC_MAX_AGE_HOURS = 24
VOICE_SYNC_BATCH = 20
_FINAL_CALL_STATUSES = ("COMPLETED", "FAILED", "BUSY", "NO-ANSWER", "NO_ANSWER", "BLOCKED", "CANCELLED")
_last_voice_sync = 0.0


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_aware(value: Optional[datetime]) -> Optional[datetime]:
    """Make a DB datetime comparable with _utcnow().

    Postgres "timestamp without time zone" columns come back naive, in the DB
    session's time zone (Asia/Kolkata locally), which is the machine's local
    time: astimezone() reads a naive value as local time.
    """
    if value is None or value.tzinfo is not None:
        return value
    return value.astimezone()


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
    delay_seconds: int = 0,
) -> Dict[str, Any]:
    """Insert a QUEUED job (claimable after delay_seconds). Duplicate idempotency_key returns existing job."""
    from app.models.models import Organization
    from app.services.plan_quota_service import assert_org_can_place_calls

    org = db.query(Organization).filter(Organization.id == organization_id).first()
    if org:
        assert_org_can_place_calls(db, org)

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
    if (org.status or "ACTIVE").upper() != "ACTIVE":
        return {"success": False, "error": "Client account is deactivated — outbound queue rejected"}

    from app.services.project_service import resolve_write_project_id
    from app.services.training_context import TRAINING_REQUIRED_MESSAGE, is_project_training_complete

    try:
        resolved_pid = resolve_write_project_id(db, organization_id, project_id or (payload or {}).get("project_id"))
    except ValueError:
        resolved_pid = None

    if not is_project_training_complete(db, org, resolved_pid):
        return {"success": False, "error": TRAINING_REQUIRED_MESSAGE}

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
        next_attempt_at=_utcnow() + timedelta(seconds=max(0, int(delay_seconds or 0))),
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
    """Count RUNNING queue jobs plus active voice CallSessions so 202 queued calls hold slots."""
    from app.models.models import CallSession

    running_jobs = (
        db.query(CallJob)
        .filter(CallJob.organization_id == org_id, CallJob.status == "RUNNING")
        .all()
    )
    running_session_ids = {j.call_session_id for j in running_jobs if j.call_session_id}
    cutoff = _utcnow() - timedelta(minutes=15)
    active_q = db.query(CallSession).filter(
        CallSession.organization_id == org_id,
        CallSession.status.in_(["QUEUED", "RINGING", "IN_PROGRESS", "ANSWERED", "CALLING", "UNKNOWN"]),
        CallSession.ended_at.is_(None),
        CallSession.created_at >= cutoff,
    )
    if running_session_ids:
        active_q = active_q.filter(~CallSession.id.in_(running_session_ids))
    return len(running_jobs) + active_q.count()


def schedule_eligible_auto_retries(db: Session, org_id: Optional[str] = None) -> int:
    """
    Schedule auto-retries for Busy / Not Answered / Call Failed / Connection Issue
    calls across all orgs (platform policy: always on, 60-minute delay).
    """
    from app.core.calling_policy import (
        AUTO_RETRY_DELAY_MINUTES,
        AUTO_RETRY_FAILED_ATTEMPTS,
        AUTO_RETRY_MAX_ATTEMPTS,
    )
    if not AUTO_RETRY_FAILED_ATTEMPTS:
        return 0
    from app.models.models import CallSession
    from app.services.lead_orchestrator import lead_orchestrator

    now = _utcnow()
    delay_mins = AUTO_RETRY_DELAY_MINUTES
    max_retries = AUTO_RETRY_MAX_ATTEMPTS

    if org_id:
        org_ids = [org_id]
    else:
        org_ids = [
            row[0]
            for row in db.query(CallSession.organization_id).distinct().all()
            if row[0]
        ]

    scheduled_count = 0
    for o_id in org_ids:
        # Candidate calls for this organization
        candidate_calls = (
            db.query(CallSession)
            .filter(CallSession.organization_id == o_id)
            .filter(CallSession.retry_status.in_(["ELIGIBLE", "NONE", "SCHEDULED"]))
            .all()
        )

        for call in candidate_calls:
            # Check retryability
            if not lead_orchestrator._is_retryable_outcome(call.outcome, call.status):
                continue

            attempt = int(call.retry_attempt or 0)
            if attempt >= max_retries:
                if call.retry_status != "MAX_RETRIES_REACHED":
                    call.retry_status = "MAX_RETRIES_REACHED"
                continue

            orig_id = call.original_call_id or call.id

            # Check if any other call in this chain resolved (e.g. answered, appointment booked)
            chain_sessions = (
                db.query(CallSession)
                .filter(
                    (CallSession.original_call_id == orig_id) | (CallSession.id == orig_id),
                    CallSession.id != call.id,
                )
                .all()
            )
            has_resolved = any(
                not lead_orchestrator._is_retryable_outcome(c.outcome, c.status)
                for c in chain_sessions
            )
            if has_resolved:
                call.retry_status = "COMPLETED"
                continue

            # Check if there is already an active QUEUED or RUNNING CallJob for this orig_id
            active_jobs = (
                db.query(CallJob)
                .filter(
                    CallJob.organization_id == o_id,
                    CallJob.status.in_(["QUEUED", "RUNNING"]),
                )
                .all()
            )
            already_queued = any(
                (j.payload or {}).get("original_call_id") == orig_id
                for j in active_jobs
            )
            if already_queued:
                continue

            # Calculate next retry time
            next_retry_at = _as_aware(call.next_retry_at)
            if next_retry_at and next_retry_at > now:
                scheduled_time = next_retry_at
            else:
                scheduled_time = now + timedelta(minutes=delay_mins)

            call.retry_status = "SCHEDULED"
            call.next_retry_at = scheduled_time

            phone = (call.lead.phone if call.lead else None) or call.called_number or ""
            name = (call.lead.name if call.lead else None) or "Customer"
            if not phone:
                continue

            job_key = f"auto_retry_{orig_id}_{attempt + 1}_{int(scheduled_time.timestamp())}"
            auto_job = CallJob(
                id=f"job_retry_{int(time.time())}_{uuid.uuid4().hex[:6]}",
                organization_id=o_id,
                project_id=call.project_id,
                lead_id=call.lead_id,
                phone=phone,
                name=name,
                status="QUEUED",
                idempotency_key=job_key,
                call_source=call.call_source or "INSTANT_MANUAL",
                attempts=0,
                max_attempts=1,
                next_attempt_at=scheduled_time,
                payload={
                    "is_auto_retry": True,
                    "original_call_id": orig_id,
                    "retry_attempt": attempt + 1,
                    "retry_source": "AUTOMATIC",
                    "email": call.lead.email if call.lead else None,
                    "city": (call.lead.company if call.lead else None) or "Hyderabad",
                    "lead_context": (call.lead.requirement if call.lead else None) or "Auto Retry Call",
                    "target_goal": "Book Consultation",
                    "platform_source": "Auto Retry",
                    "source": "Auto Retry Scheduler",
                },
                created_at=now,
                updated_at=now,
            )
            db.add(auto_job)
            scheduled_count += 1

    if scheduled_count > 0:
        db.commit()
        logger.info("[CallQueue] Automatically scheduled %d eligible retries", scheduled_count)
    return scheduled_count


def cancel_pending_auto_retries(db: Session, org_id: str) -> int:
    """
    Cancels pending QUEUED auto-retry jobs and reverts SCHEDULED calls to ELIGIBLE
    when auto-calling is disabled for an organization.
    """
    from app.models.models import CallSession

    now = _utcnow()
    queued_jobs = (
        db.query(CallJob)
        .filter(CallJob.organization_id == org_id, CallJob.status == "QUEUED")
        .all()
    )
    cancelled_jobs = 0
    for j in queued_jobs:
        if (j.payload or {}).get("is_auto_retry"):
            j.status = "CANCELLED"
            j.last_error = "Auto-calling disabled by client"
            j.updated_at = now
            cancelled_jobs += 1

    sched_calls = (
        db.query(CallSession)
        .filter(CallSession.organization_id == org_id, CallSession.retry_status == "SCHEDULED")
        .all()
    )
    for c in sched_calls:
        c.retry_status = "ELIGIBLE"
        c.next_retry_at = None

    db.commit()
    logger.info("[CallQueue] Cancelled %d pending auto-retry jobs and reset %d calls to ELIGIBLE for org %s", cancelled_jobs, len(sched_calls), org_id)
    return cancelled_jobs


def claim_next_jobs(db: Session, limit: int = 20) -> list[CallJob]:
    """Claim QUEUED jobs respecting per-org concurrency and auto-calling setting."""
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
        if not org or (org.status or "ACTIVE").upper() != "ACTIVE":
            job.status = "CANCELLED"
            job.last_error = "Organization missing or deactivated"
            job.updated_at = now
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


def _is_voice_platform_call(call: Any) -> bool:
    """True for calls placed through the voice platform (/service), not the simulator."""
    if call is None:
        return False
    return bool(call.voice_call_id) or str(call.outcome or "").upper().startswith("VOICE_")


async def _place_voice_retry(db: Session, job: CallJob, payload: Dict[str, Any], original: Any) -> Dict[str, Any]:
    """Re-dial a voice-platform call through the voice platform, like Instant Call does.

    Consent comes from the original call: the voice path refuses to place a call
    without it, so a voice-platform call in the chain proves it was given.
    """
    from app.api.v1.leads import InstantCallPayload, _trigger_voice_service_call

    lead = db.query(Lead).filter(Lead.id == job.lead_id).first() if job.lead_id else None
    # Prefer what the lead already holds: the voice path writes these back onto the lead.
    custom = (lead.custom_fields or {}) if lead else {}
    consent_text = custom.get("consent_text") or "Consent captured on the original call; automatic retry."
    call_payload = InstantCallPayload(
        name=job.name or (lead.name if lead else "Customer"),
        phone=job.phone,
        email=(lead.email if lead else None) or payload.get("email"),
        city=custom.get("city") or payload.get("city"),
        lead_context=custom.get("inquiry") or (lead.requirement if lead else None) or payload.get("lead_context"),
        target_goal=custom.get("target_goal") or payload.get("target_goal"),
        project_id=job.project_id or getattr(original, "project_id", None),
        lead_id=job.lead_id or getattr(original, "lead_id", None),
        call_source=job.call_source or original.call_source or "INSTANT_MANUAL",
        platform_source="Auto Retry",
        event_id=job.idempotency_key,
        preferred_language=original.language or (lead.preferred_language if lead else None),
        consent_given=True,
        consent_text=consent_text,
        consent_captured_by=f"Auto retry of call {original.call_code or original.id}",
    )
    return await _trigger_voice_service_call(
        call_payload, db, job.organization_id,
        retry_of=original, retry_attempt=int(payload.get("retry_attempt", 1)),
    )


async def _finish_instant_call_job(db: Session, job: CallJob, placing: Any) -> None:
    """Await an Instant Call placement for a job and record the outcome on the job and lead."""
    try:
        result = await placing
    except HTTPException as he:
        db.rollback()
        detail_str = str(he.detail or "")
        is_concurrency = he.status_code == 422 and "concurrency" in detail_str.lower()
        is_transient = he.status_code in (429, 502, 503, 504) or is_concurrency
        max_attempts = int(job.max_attempts or MAX_ATTEMPTS_DEFAULT)
        attempts = int(job.attempts or 0)

        if is_transient and attempts < max_attempts:
            backoff = 10 if is_concurrency else min(120, (2 ** max(1, attempts)) * 5)
            now = _utcnow()
            job.status = "QUEUED"
            job.started_at = None
            job.next_attempt_at = now + timedelta(seconds=backoff)
            job.last_error = detail_str[:2000]
            job.updated_at = now
            if job.lead_id:
                lead = db.query(Lead).filter(Lead.id == job.lead_id).first()
                if lead:
                    lead.call_status = "QUEUED"
                    lead.call_skip_reason = detail_str[:64]
            db.commit()
            logger.info(
                "[CallQueue] Transient refusal (%s) for job %s; re-queued in %ss (attempt %s/%s)",
                he.status_code,
                job.id,
                backoff,
                attempts,
                max_attempts,
            )
            return

        job.status = "FAILED"
        job.last_error = detail_str[:2000]
        job.completed_at = _utcnow()
        job.updated_at = _utcnow()
        if job.lead_id:
            lead = db.query(Lead).filter(Lead.id == job.lead_id).first()
            if lead:
                lead.call_status = "BLOCKED"
                lead.call_skip_reason = detail_str[:64]
        db.commit()
        logger.info("[CallQueue] Instant call job %s refused: %s", job.id, he.detail)
        return
    job.status = "COMPLETED"
    job.call_session_id = result.get("call_id")
    job.completed_at = _utcnow()
    job.updated_at = _utcnow()
    job.last_error = None
    if job.lead_id:
        lead = db.query(Lead).filter(Lead.id == job.lead_id).first()
        if lead:
            lead.call_status = str(result.get("status") or "QUEUED").upper()
            lead.call_skip_reason = None
            lead.last_called_at = _utcnow()
    db.commit()
    logger.info("[CallQueue] Instant call job %s placed call=%s", job.id, job.call_session_id)


def sync_unfinished_voice_calls() -> int:
    """Read back voice calls the CRM has no final result for (runs in a worker thread).

    Includes completed calls that only got the call.completed event (no final detail yet,
    which the post-call follow-up needs) and calls a missing-organization lookup wrongly
    marked VOICE_CALL_NOT_FOUND.
    """
    from sqlalchemy import or_
    from app.api.v1.calls import _sync_voice_snapshot
    from app.models.models import CallSession
    from app.services import voice_service_client as voice_service

    if not voice_service.is_enabled():
        return 0
    now = _utcnow()
    db = SessionLocal()
    try:
        calls = (
            db.query(CallSession)
            .filter(CallSession.voice_call_id.isnot(None))
            .filter(CallSession.created_at >= now - timedelta(hours=VOICE_SYNC_MAX_AGE_HOURS))
            .filter(or_(
                CallSession.status.notin_(_FINAL_CALL_STATUSES),
                CallSession.outcome == "VOICE_CALL_NOT_FOUND",
                CallSession.voice_snapshot.is_(None),
            ))
            .order_by(CallSession.created_at.desc())
            .limit(VOICE_SYNC_BATCH)
            .all()
        )
        synced = 0
        for call in calls:
            result = voice_service.get_call(call.voice_call_id, org_id=call.organization_id)
            if result.ok:
                _sync_voice_snapshot(db, call, result.data)
                synced += 1
        if synced:
            logger.info("[CallQueue] Synced %d voice call results", synced)
        return synced
    finally:
        db.close()


async def process_job(job_id: str) -> None:
    from app.services.lead_orchestrator import lead_orchestrator

    db = SessionLocal()
    try:
        job = db.query(CallJob).filter(CallJob.id == job_id).first()
        if not job or job.status != "RUNNING":
            return
        payload = job.payload or {}
        orig_call_id = payload.get("original_call_id")

        # Stop worker if subscription minutes are exhausted
        try:
            from app.models.models import Organization
            from app.services.plan_quota_service import assert_org_can_place_calls

            org = db.query(Organization).filter(Organization.id == job.organization_id).first()
            if org:
                assert_org_can_place_calls(db, org)
        except HTTPException as he:
            job.status = "FAILED"
            job.last_error = str(he.detail)
            job.completed_at = _utcnow()
            job.updated_at = _utcnow()
            db.commit()
            return
        except Exception:
            pass

        # Voice platform path (/service) for instant calls, website leads, and queued bulk jobs
        from app.services import voice_service_client as voice_service

        if voice_service.is_enabled() and not payload.get("is_auto_retry"):
            from app.api.v1.leads import InstantCallPayload, place_instant_call

            instant_dict = payload.get("instant_call")
            if not instant_dict:
                instant_dict = {
                    "name": job.name,
                    "phone": job.phone,
                    "project_id": job.project_id or payload.get("project_id"),
                    "lead_id": job.lead_id,
                    "email": payload.get("email"),
                    "city": payload.get("city", "Hyderabad"),
                    "lead_context": payload.get("lead_context", "Bulk import inquiry"),
                    "target_goal": payload.get("target_goal", "Book Site Visit"),
                    "organization_id": job.organization_id,
                    "call_source": job.call_source or "INSTANT_AUTO",
                    "platform_source": payload.get("platform_source", "Queue Worker"),
                    "preferred_language": payload.get("preferred_language") or payload.get("language_mode"),
                    "language": payload.get("preferred_language") or payload.get("language_mode"),
                    "language_mode": payload.get("language_mode"),
                    "consent_given": True,
                    "consent_text": "I confirm this person agreed to receive a call, including from an AI voice agent, and post-call WhatsApp messages if requested.",
                    "consent_captured_by": payload.get("platform_source", "Queue Worker"),
                }
            instant = InstantCallPayload(**instant_dict)
            await _finish_instant_call_job(db, job, place_instant_call(instant, db, job.organization_id))
            return

        # Skip auto-retry if the call chain already resolved (answered / booked / etc.)
        if payload.get("is_auto_retry") and orig_call_id:
            from app.models.models import CallSession
            chain_calls = db.query(CallSession).filter(
                (CallSession.original_call_id == orig_call_id) | (CallSession.id == orig_call_id)
            ).all()
            if any(not lead_orchestrator._is_retryable_outcome(c.outcome, c.status) for c in chain_calls):
                job.status = "COMPLETED"
                job.completed_at = _utcnow()
                job.updated_at = _utcnow()
                db.commit()
                logger.info("[CallQueue] Aborted auto-retry job %s: lead already engaged or appointment booked", job.id)
                return

        p_call = None
        if orig_call_id:
            from app.models.models import CallSession
            p_call = (
                db.query(CallSession)
                .filter((CallSession.id == orig_call_id) | (CallSession.original_call_id == orig_call_id))
                .order_by(CallSession.started_at.desc().nullslast(), CallSession.created_at.desc())
                .first()
            )
            if p_call:
                p_call.retry_status = "CALLING"
                db.commit()

        if payload.get("is_auto_retry") and _is_voice_platform_call(p_call):
            from app.services import voice_service_client as voice_service

            if voice_service.is_enabled():
                await _finish_instant_call_job(db, job, _place_voice_retry(db, job, payload, p_call))
                return

        # Bulk and other queued dials go through the same voice instant-call path,
        # so the selected project's training snapshot and the concurrency gate apply.
        if not payload.get("is_auto_retry"):
            from app.services import voice_service_client as voice_service

            if voice_service.is_enabled() and not payload.get("is_auto_retry"):
                from app.api.v1.leads import InstantCallPayload, _trigger_voice_service_call

                instant = InstantCallPayload(
                    name=job.name or "Customer",
                    phone=job.phone,
                    project_id=job.project_id or payload.get("project_id"),
                    lead_id=job.lead_id,
                    email=payload.get("email"),
                    city=payload.get("city"),
                    lead_context=payload.get("lead_context") or "Queued outbound call",
                    target_goal=payload.get("target_goal") or "Book Consultation",
                    call_source=job.call_source or "INSTANT_MANUAL",
                    call_type="bulk_call" if (job.call_source or "").upper() == "INSTANT_MANUAL" else None,
                    platform_source=payload.get("platform_source") or "Bulk Excel",
                    event_id=job.idempotency_key,
                    preferred_language=payload.get("preferred_language") or payload.get("language_mode"),
                    consent_given=True,
                    consent_text="Consent confirmed in the CRM bulk calling upload",
                    consent_captured_by="CRM bulk calling upload",
                )
                await _finish_instant_call_job(
                    db, job, _trigger_voice_service_call(instant, db, job.organization_id)
                )
                return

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
                if lead and lead.status in ("PENDING_CALL", "QUEUED_WAIT", "NEW", "UPLOADED"):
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
    global _stop, _last_voice_sync
    logger.info("[CallQueue] Worker started")
    db = SessionLocal()
    try:
        recover_stale_jobs(db)
    finally:
        db.close()

    while not _stop:
        if time.monotonic() - _last_voice_sync >= VOICE_SYNC_INTERVAL_SECONDS:
            _last_voice_sync = time.monotonic()
            try:
                # Blocking HTTP reads: keep them off the API's event loop.
                await asyncio.to_thread(sync_unfinished_voice_calls)
            except Exception as err:
                logger.exception("[CallQueue] Voice result sync error: %s", err)

        db = SessionLocal()
        try:
            recover_stale_jobs(db)
            schedule_eligible_auto_retries(db)
            jobs = claim_next_jobs(db, limit=10)
            job_ids = [j.id for j in jobs]
        except Exception as err:
            logger.exception("[CallQueue] Worker tick error: %s", err)
            job_ids = []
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
