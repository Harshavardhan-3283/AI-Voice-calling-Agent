"""Centralized, privacy-preserving security and operational audit logging."""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, Optional

from fastapi import Request
from sqlalchemy.orm import Session

from app.models.models import AuditLog

logger = logging.getLogger(__name__)

_SECRET_KEY_RE = re.compile(
    r"(password|passwd|secret|token|api_key|raw_key|authorization|otp|recovery|mfa_secret|auth_key)",
    re.IGNORECASE,
)
_PHONE_KEY_RE = re.compile(r"(phone|mobile|to_phone|caller|callee)", re.IGNORECASE)


def _mask_phone(val: Any) -> Any:
    s = str(val or "").strip()
    if not s:
        return s
    digits = "".join(ch for ch in s if ch.isdigit())
    if len(digits) <= 4:
        return "***"
    return f"***{digits[-4:]}"


def sanitize_audit_data(data: Any) -> Any:
    """Recursively strip secrets/tokens and mask phone numbers per AGENTS.md."""
    if data is None:
        return None
    if isinstance(data, dict):
        cleaned: Dict[str, Any] = {}
        for k, v in data.items():
            ks = str(k)
            if _SECRET_KEY_RE.search(ks):
                cleaned[ks] = "[REDACTED]"
            elif _PHONE_KEY_RE.search(ks) and not isinstance(v, (dict, list)):
                cleaned[ks] = _mask_phone(v)
            else:
                cleaned[ks] = sanitize_audit_data(v)
        return cleaned
    if isinstance(data, list):
        return [sanitize_audit_data(item) for item in data[:50]]
    return data


def extract_client_meta(request: Optional[Request]) -> Dict[str, Optional[str]]:
    if request is None:
        return {"ip_address": None, "user_agent": None}
    fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    ip = fwd or (request.client.host if request.client else None)
    ua = (request.headers.get("user-agent") or "").strip()[:512] or None
    return {"ip_address": ip[:64] if ip else None, "user_agent": ua}


def log_audit_event(
    db: Session,
    *,
    action: str,
    module: str,
    organization_id: Optional[str] = None,
    user_id: Optional[str] = None,
    user_name: Optional[str] = None,
    client_name: Optional[str] = None,
    resource_id: Optional[str] = None,
    status: str = "SUCCESS",
    request: Optional[Request] = None,
    previous_value: Optional[str] = None,
    new_value: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    auto_commit: bool = False,
) -> Optional[AuditLog]:
    """Persist an immutable AuditLog entry cleanly without interrupting callers on minor logging errors."""
    try:
        meta = extract_client_meta(request)
        row = AuditLog(
            organization_id=organization_id,
            user_id=user_id,
            user_name=(user_name or "System")[:128],
            client_name=(client_name[:255] if client_name else None),
            action=action[:128],
            module=module[:64],
            resource_id=(resource_id[:128] if resource_id else None),
            status=(status or "SUCCESS")[:32],
            ip_address=meta["ip_address"],
            user_agent=meta["user_agent"],
            previous_value=previous_value,
            new_value=new_value,
            details=sanitize_audit_data(details or {}),
        )
        db.add(row)
        if auto_commit:
            db.commit()
        return row
    except Exception:
        logger.debug("[audit] Failed to write AuditLog for action=%s", action, exc_info=True)
        return None
