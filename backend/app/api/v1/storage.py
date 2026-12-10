import mimetypes
from pathlib import Path
from typing import Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.models import CallRecording, CallSession
from app.services.recording_tokens import verify_recording_token

router = APIRouter()

_RECORDINGS_ROOT = (Path(__file__).resolve().parents[3] / "recordings").resolve()


def resolve_recording_target(storage_key: Optional[str]) -> Optional[Tuple[str, str]]:
    """Return ('url', url) or ('file', path) when real audio exists; None otherwise."""
    key = (storage_key or "").strip()
    if not key:
        return None
    if key.startswith("http://") or key.startswith("https://"):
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


def _authorize_recording(recording_id: str, token: str, db: Session) -> CallRecording:
    ok, reason = verify_recording_token(recording_id, token)
    if not ok:
        raise HTTPException(status_code=403, detail=reason)
    recording = db.query(CallRecording).filter(CallRecording.id == recording_id).first()
    if not recording:
        raise HTTPException(status_code=404, detail="Recording not found")
    session = db.query(CallSession).filter(CallSession.id == recording.call_session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Call session for recording not found")
    return recording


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
    token: str = Query(...),
    db: Session = Depends(get_db),
):
    recording = _authorize_recording(recording_id, token, db)
    return _serve_recording(recording, recording_id, download=False)


@router.get("/recordings/{recording_id}/download")
def download_audio_recording(
    recording_id: str,
    token: str = Query(...),
    db: Session = Depends(get_db),
):
    recording = _authorize_recording(recording_id, token, db)
    return _serve_recording(recording, recording_id, download=True)
