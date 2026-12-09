"""Create, update, or cancel the one CRM appointment for a voice call.

A later time spoken on the same call replaces the saved time. A second row is not added.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

logger = logging.getLogger("voice_agent.appointments")


def _parse_when(booking: Dict[str, Any], fallback: datetime) -> datetime:
    raw = booking.get("scheduled_at") or booking.get("datetime")
    if not raw:
        return fallback
    try:
        parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return fallback
    if parsed.tzinfo is not None:
        return parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _history(previous: str, line: str) -> str:
    previous = (previous or "").strip()
    return f"{previous}\n{line}".strip() if previous else line


def apply_booking(db, lead, call_session, booking: Optional[Dict[str, Any]], *, appointment_cls, now: Optional[datetime] = None) -> Dict[str, str]:
    """Apply one booking payload. Returns the action taken. Failures are logged and returned, not raised."""
    if not booking or lead is None:
        return {"action": "ignored", "ok": "true"}
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    status = str(booking.get("status") or "SCHEDULED").upper()
    call_id = getattr(call_session, "id", None)
    try:
        existing = None
        if call_id:
            existing = (
                db.query(appointment_cls)
                .filter(appointment_cls.call_session_id == call_id)
                .first()
            )
        if status in ("CANCELLED", "CANCELED"):
            if existing is None:
                return {"action": "cancel_missing", "ok": "true"}
            existing.status = "CANCELLED"
            existing.notes = _history(existing.notes, f"[cancelled] {now.isoformat()}")
            return {"action": "cancelled", "ok": "true"}

        when = _parse_when(booking, now)
        title = str(booking.get("title") or "AI Site Visit")
        if existing is None:
            created = appointment_cls(
                organization_id=lead.organization_id,
                lead_id=lead.id,
                project_id=getattr(lead, "project_id", None),
                call_session_id=call_id,
                title=title,
                scheduled_at=when,
                appointment_source="VOICE_AGENT",
                status="SCHEDULED",
                notes=str(booking.get("notes") or "Booked by the voice agent."),
                location_or_link=str(booking.get("location") or "Site visit"),
            )
            if hasattr(call_session, "call_source"):
                created.call_flow_source = call_session.call_source
            db.add(created)
            return {"action": "created", "ok": "true"}

        previous = existing.scheduled_at.isoformat() if existing.scheduled_at else ""
        changed = previous != when.isoformat()
        existing.scheduled_at = when
        existing.title = title
        existing.status = "SCHEDULED"
        if changed:
            existing.notes = _history(
                existing.notes,
                f"[rescheduled] {now.isoformat()} from {previous} to {when.isoformat()}",
            )
        return {"action": "updated" if changed else "unchanged", "ok": "true"}
    except Exception as exc:  # noqa: BLE001 — the call result must still be saved
        logger.warning("[appointments] sync failed: %s", type(exc).__name__)
        return {"action": "failed", "ok": "false"}
