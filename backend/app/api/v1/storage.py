import io
import math
import struct
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.models import CallRecording, CallSession
from app.services.recording_tokens import verify_recording_token

router = APIRouter()


def generate_wav_audio(duration_sec: int = 15, frequency: float = 440.0):
    """
    Generates a valid lightweight in-memory WAV audio tone buffer
    with pleasant harmonic chime so audio players can genuinely play, seek, and test.
    """
    sample_rate = 8000
    num_samples = int(sample_rate * min(duration_sec, 60))

    buf = io.BytesIO()
    buf.write(b"RIFF")
    buf.write(struct.pack("<I", 36 + num_samples * 2))
    buf.write(b"WAVE")
    buf.write(b"fmt ")
    buf.write(struct.pack("<I", 16))
    buf.write(struct.pack("<H", 1))  # PCM format
    buf.write(struct.pack("<H", 1))  # Mono
    buf.write(struct.pack("<I", sample_rate))
    buf.write(struct.pack("<I", sample_rate * 2))
    buf.write(struct.pack("<H", 2))
    buf.write(struct.pack("<H", 16))  # 16-bit
    buf.write(b"data")
    buf.write(struct.pack("<I", num_samples * 2))

    for i in range(num_samples):
        t = i / sample_rate
        envelope = (math.sin(t * 1.5) ** 2) * (0.5 if (int(t * 2) % 3 != 0) else 0.05)
        sample = 0.3 * math.sin(2 * math.pi * frequency * t) + 0.15 * math.sin(
            2 * math.pi * (frequency * 1.5) * t
        )
        val = int(sample * envelope * 24000)
        val = max(-32768, min(32767, val))
        buf.write(struct.pack("<h", val))

    buf.seek(0)
    return buf.read()


def _authorize_recording(recording_id: str, token: str, db: Session) -> CallRecording:
    ok, reason = verify_recording_token(recording_id, token)
    if not ok:
        raise HTTPException(status_code=403, detail=reason)
    recording = db.query(CallRecording).filter(CallRecording.id == recording_id).first()
    if not recording:
        # Still return tone for missing demo ids only if token was valid for that id
        raise HTTPException(status_code=404, detail="Recording not found")
    session = db.query(CallSession).filter(CallSession.id == recording.call_session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Call session for recording not found")
    return recording


@router.get("/recordings/{recording_id}/stream")
def stream_audio_recording(
    recording_id: str,
    token: str = Query(...),
    db: Session = Depends(get_db),
):
    _authorize_recording(recording_id, token, db)
    audio_data = generate_wav_audio(duration_sec=30, frequency=330.0)
    return Response(
        content=audio_data,
        media_type="audio/wav",
        headers={
            "Content-Disposition": f'inline; filename="{recording_id}.wav"',
            "Accept-Ranges": "bytes",
            "Cache-Control": "private, max-age=3600",
        },
    )


@router.get("/recordings/{recording_id}/download")
def download_audio_recording(
    recording_id: str,
    token: str = Query(...),
    db: Session = Depends(get_db),
):
    _authorize_recording(recording_id, token, db)
    audio_data = generate_wav_audio(duration_sec=30, frequency=330.0)
    return Response(
        content=audio_data,
        media_type="audio/wav",
        headers={"Content-Disposition": f'attachment; filename="{recording_id}.wav"'},
    )
