"""Scheduled data-retention sweep for call recordings and conversation transcripts (M-05).

Defaults strictly to dry_run=True so destructive deletion never runs unexpectedly.
Financial/audit tables (organizations, invoices, audit_logs) are never purged.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import CallRecording, ConversationMessage
from app.services.audit_service import log_audit_event


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def run_retention_sweep(
    db: Session,
    *,
    dry_run: bool = True,
    recording_days: Optional[int] = None,
    transcript_days: Optional[int] = None,
    remove_local_files: bool = False,
) -> Dict[str, Any]:
    """Identify (and when dry_run=False, remove/redact) expired recordings and transcripts."""
    rec_days = max(1, int(recording_days or getattr(settings, "RETENTION_RECORDING_DAYS", 90)))
    txt_days = max(1, int(transcript_days or getattr(settings, "RETENTION_TRANSCRIPT_DAYS", 180)))

    now = _utcnow_naive()
    rec_cutoff = now - timedelta(days=rec_days)
    txt_cutoff = now - timedelta(days=txt_days)

    expired_recordings: List[CallRecording] = (
        db.query(CallRecording)
        .filter(CallRecording.created_at.isnot(None), CallRecording.created_at < rec_cutoff)
        .all()
    )
    expired_messages: List[ConversationMessage] = (
        db.query(ConversationMessage)
        .filter(
            ConversationMessage.created_at.isnot(None),
            ConversationMessage.created_at < txt_cutoff,
            ConversationMessage.text != "[REDACTED BY RETENTION POLICY]",
        )
        .all()
    )

    result: Dict[str, Any] = {
        "dry_run": bool(dry_run),
        "recording_retention_days": rec_days,
        "transcript_retention_days": txt_days,
        "recording_cutoff_utc": rec_cutoff.isoformat(),
        "transcript_cutoff_utc": txt_cutoff.isoformat(),
        "recordings_matched": len(expired_recordings),
        "messages_matched": len(expired_messages),
        "recordings_purged": 0,
        "messages_redacted": 0,
    }

    if dry_run:
        return result

    purged_rec = 0
    for rec in expired_recordings:
        key = (rec.storage_key or "").strip()
        if remove_local_files and key and not key.startswith("http"):
            try:
                p = Path(key)
                if p.exists() and p.is_file():
                    os.remove(p)
            except OSError:
                pass
        db.delete(rec)
        purged_rec += 1

    redacted_msg = 0
    for msg in expired_messages:
        msg.text = "[REDACTED BY RETENTION POLICY]"
        redacted_msg += 1

    log_audit_event(
        db,
        action="DATA_RETENTION_SWEEP",
        module="Retention",
        details={
            "recording_retention_days": rec_days,
            "transcript_retention_days": txt_days,
            "recordings_purged": purged_rec,
            "messages_redacted": redacted_msg,
        },
        auto_commit=False,
    )
    db.commit()

    result["recordings_purged"] = purged_rec
    result["messages_redacted"] = redacted_msg
    return result
