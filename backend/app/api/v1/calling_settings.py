from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_client_org_id
from app.models.models import CallingSettings
from app.schemas.schemas import CallingSettingsOut, CallingSettingsUpdate

router = APIRouter()


def _get_or_create_settings(db: Session, org_id: str) -> CallingSettings:
    settings = db.query(CallingSettings).filter(CallingSettings.organization_id == org_id).first()
    if not settings:
        now = datetime.now(timezone.utc)
        settings = CallingSettings(
            organization_id=org_id,
            auto_call_failed_attempts=False,
            retry_delay_minutes=10,
            max_retry_attempts=3,
            created_at=now,
            updated_at=now,
        )
        db.add(settings)
        db.commit()
        db.refresh(settings)

    return settings


@router.get("", response_model=CallingSettingsOut)
def get_calling_settings(
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    """
    Get the calling & auto-retry settings for the current client organization.
    """
    settings = _get_or_create_settings(db, org_id)
    out = CallingSettingsOut.model_validate(settings)
    out.calling_mode = "AUTOMATIC" if settings.auto_call_failed_attempts else "MANUAL"
    return out


@router.post("", response_model=CallingSettingsOut)
@router.put("", response_model=CallingSettingsOut)
def update_calling_settings(
    payload: CallingSettingsUpdate,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    """
    Update calling & auto-retry settings (toggle auto-call, delay period, max attempts).
    Persists to PostgreSQL.
    """
    settings = _get_or_create_settings(db, org_id)
    now = datetime.now(timezone.utc)

    if payload.auto_call_failed_attempts is not None:
        settings.auto_call_failed_attempts = bool(payload.auto_call_failed_attempts)

    if payload.retry_delay_minutes is not None:
        delay = int(payload.retry_delay_minutes)
        if delay not in (5, 10, 15, 30, 60):
            delay = max(1, min(120, delay))
        settings.retry_delay_minutes = delay

    if payload.max_retry_attempts is not None:
        max_attempts = int(payload.max_retry_attempts)
        settings.max_retry_attempts = max(1, min(10, max_attempts))

    settings.updated_at = now
    db.commit()
    db.refresh(settings)

    # Trigger auto-retry schedule or cancellation based on current auto-call setting
    from app.services.call_queue_service import schedule_eligible_auto_retries, cancel_pending_auto_retries
    if settings.auto_call_failed_attempts:
        schedule_eligible_auto_retries(db, org_id)
    else:
        cancel_pending_auto_retries(db, org_id)

    out = CallingSettingsOut.model_validate(settings)
    out.calling_mode = "AUTOMATIC" if settings.auto_call_failed_attempts else "MANUAL"
    return out
