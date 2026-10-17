"""HMAC-signed recording access tokens (not forgeable prefix strings)."""
from __future__ import annotations

import hashlib
import hmac
import time
from typing import Tuple

from app.core.config import settings


def create_recording_token(recording_id: str, expires_at_ts: int) -> str:
    payload = f"{recording_id}:{expires_at_ts}"
    sig = hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"rec_{expires_at_ts}_{sig}"


def verify_recording_token(recording_id: str, token: str) -> Tuple[bool, str]:
    if not token or not token.startswith("rec_"):
        return False, "Invalid recording token format"
    try:
        _, exp_s, sig = token.split("_", 2)
        expires_at = int(exp_s)
    except ValueError:
        return False, "Malformed recording token"
    if expires_at < int(time.time()):
        return False, "Recording token expired"
    expected = create_recording_token(recording_id, expires_at)
    if not hmac.compare_digest(expected, token):
        return False, "Invalid recording token signature"
    return True, "ok"
