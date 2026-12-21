import ipaddress
import mimetypes
from pathlib import Path
from typing import Optional, Set, Tuple
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.models import CallRecording, CallSession
from app.services.recording_tokens import verify_recording_token

router = APIRouter()

_RECORDINGS_ROOT = (Path(__file__).resolve().parents[3] / "recordings").resolve()


def _allowed_recording_hosts() -> Set[str]:
    hosts: Set[str] = set()
    raw = (getattr(settings, "RECORDING_ALLOWED_HOSTS", "") or "").strip()
    for part in raw.split(","):
        h = part.strip().lower().split(":")[0]
        if h:
            hosts.add(h)
    for url_attr in ("VOICE_API_URL", "VOICE_PLATFORM_URL"):
        val = (getattr(settings, url_attr, "") or "").strip()
        if val:
            parsed = urlparse(val)
            if parsed.hostname:
                hosts.add(parsed.hostname.lower())
    return hosts


def _is_safe_external_recording_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return False
    if parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False

    app_env = (getattr(settings, "APP_ENV", "development") or "development").lower()
    if app_env == "production" and scheme != "https":
        return False

    allowed_hosts = _allowed_recording_hosts()
    if host not in allowed_hosts:
        return False

    # Prevent link-local / metadata IP targets unless explicitly running local dev test server
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_multicast:
            return False
        if app_env == "production" and (ip.is_private or ip.is_loopback or ip.is_reserved):
            return False
    except ValueError:
        pass

    return True


def resolve_recording_target(storage_key: Optional[str]) -> Optional[Tuple[str, str]]:
    """Return ('url', url) or ('file', path) when real audio exists; None otherwise."""
    key = (storage_key or "").strip()
    if not key:
        return None
    if key.startswith("http://") or key.startswith("https://"):
        if not _is_safe_external_recording_url(key):
            return None
        return ("url", key)

    candidate = Path(key)
    if not candidate.is_absolute():
        rel = key.lstrip("/\\")
        if rel.startswith("recordings/") or rel.startswith("recordings\\"):
            rel = rel[len("recordings/"):]
        candidate = (_RECORDINGS_ROOT / rel).resolve()
    else:
        candidate = candidate.resolve()

    try:
        candidate.relative_to(_RECORDINGS_ROOT)
    except ValueError:
        return None

    if candidate.is_file():
        return ("file", str(candidate))
    return None


from fastapi import Request
from app.services.audit_service import log_audit_event


def _authorize_recording(recording_id: str, token: str, db: Session) -> tuple[CallRecording, Optional[str]]:
    ok, reason = verify_recording_token(recording_id, token)
    if not ok:
        raise HTTPException(status_code=403, detail=reason)
    recording = db.query(CallRecording).filter(CallRecording.id == recording_id).first()
    if not recording:
        raise HTTPException(status_code=404, detail="Recording not found")
    session = db.query(CallSession).filter(CallSession.id == recording.call_session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Call session for recording not found")
    return recording, session.organization_id


def _serve_recording(recording: CallRecording, recording_id: str, *, download: bool):
    target = resolve_recording_target(recording.storage_key)
    if not target:
        raise HTTPException(status_code=404, detail="No recording audio file available for this call")
    kind, location = target
    if kind == "url":
        return RedirectResponse(url=location, status_code=307)
    media_type, _ = mimetypes.guess_type(location)
    disposition = "attachment" if download else "inline"
    ext = Path(location).suffix or f".{recording.format or 'wav'}"
    return FileResponse(
        path=location,
        media_type=media_type or "audio/wav",
        headers={
            "Content-Disposition": f'{disposition}; filename="{recording_id}{ext}"',
            "Accept-Ranges": "bytes",
            "Cache-Control": "private, max-age=3600",
        },
    )


@router.get("/recordings/{recording_id}/stream")
def stream_audio_recording(
    recording_id: str,
    request: Request,
    token: str = Query(...),
    db: Session = Depends(get_db),
):
    recording, org_id = _authorize_recording(recording_id, token, db)
    log_audit_event(
        db,
        action="Recording Streamed",
        module="Storage",
        organization_id=org_id,
        resource_id=recording_id,
        request=request,
        details={"recording_id": recording_id, "mode": "stream"},
        auto_commit=True,
    )
    return _serve_recording(recording, recording_id, download=False)


@router.get("/recordings/{recording_id}/download")
def download_audio_recording(
    recording_id: str,
    request: Request,
    token: str = Query(...),
    db: Session = Depends(get_db),
):
    recording, org_id = _authorize_recording(recording_id, token, db)
    log_audit_event(
        db,
        action="Recording Downloaded",
        module="Storage",
        organization_id=org_id,
        resource_id=recording_id,
        request=request,
        details={"recording_id": recording_id, "mode": "download"},
        auto_commit=True,
    )
    return _serve_recording(recording, recording_id, download=True)
