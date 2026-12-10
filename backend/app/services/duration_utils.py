"""Shared call duration helpers so every API and page uses the same talk seconds."""
from __future__ import annotations

from typing import Any, Optional


def prefer_talk_seconds(current: int, incoming: int) -> int:
    """The seconds the line was open. A later bill often rounds that up to the next minute."""
    cur = max(0, int(current or 0))
    inc = max(0, int(incoming or 0))
    if inc <= 0:
        return cur
    if cur <= 0:
        return inc

    def ceil60(n: int) -> int:
        return ((n + 59) // 60) * 60

    if inc % 60 == 0 and inc == ceil60(cur) and inc > cur:
        return cur
    if cur % 60 == 0 and cur == ceil60(inc) and cur > inc:
        return inc
    return min(cur, inc)


def call_talk_seconds_from_values(duration_seconds: Any, voice_snapshot: Any) -> int:
    """Canonical talk seconds from stored duration_seconds and voice_snapshot."""
    snap = voice_snapshot if isinstance(voice_snapshot, dict) else {}
    raw = snap.get("duration_seconds") if isinstance(snap, dict) else None
    snap_seconds = int(raw) if isinstance(raw, (int, float)) and raw > 0 else 0
    return prefer_talk_seconds(int(duration_seconds or 0), snap_seconds)


def call_talk_seconds(call: Any) -> int:
    """Canonical talk seconds for a CallSession."""
    if call is None:
        return 0
    return call_talk_seconds_from_values(
        getattr(call, "duration_seconds", 0),
        getattr(call, "voice_snapshot", None),
    )


def format_duration_mmss(seconds: Optional[int]) -> str:
    """Same clock string as the header chip: Xm YYs."""
    secs_total = max(0, int(seconds or 0))
    minutes = secs_total // 60
    secs = secs_total % 60
    return f"{minutes}m {secs:02d}s"
