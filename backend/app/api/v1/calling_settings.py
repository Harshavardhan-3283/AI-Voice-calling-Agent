from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.calling_policy import (
    AUTO_RETRY_DELAY_MINUTES,
    AUTO_RETRY_FAILED_ATTEMPTS,
    AUTO_RETRY_MAX_ATTEMPTS,
)
from app.core.database import get_db
from app.core.deps import require_client_org_id
from app.models.models import CallingSettings
from app.schemas.schemas import CallingSettingsOut, CallingSettingsUpdate

router = APIRouter()


def _apply_platform_policy(settings: CallingSettings) -> bool:
    """Force platform-wide auto-retry policy onto the row. Returns True if changed."""
    changed = False
    if settings.auto_call_failed_attempts != AUTO_RETRY_FAILED_ATTEMPTS:
        settings.auto_call_failed_attempts = AUTO_RETRY_FAILED_ATTEMPTS
        changed = True
    if int(settings.retry_delay_minutes or 0) != AUTO_RETRY_DELAY_MINUTES:
        settings.retry_delay_minutes = AUTO_RETRY_DELAY_MINUTES
        changed = True
    if int(settings.max_retry_attempts or 0) != AUTO_RETRY_MAX_ATTEMPTS:
        settings.max_retry_attempts = AUTO_RETRY_MAX_ATTEMPTS
        changed = True
    return changed


def _get_or_create_settings(db: Session, org_id: str) -> CallingSettings:
    settings = db.query(CallingSettings).filter(CallingSettings.organization_id == org_id).first()
    now = datetime.now(timezone.utc)
    if not settings:
        settings = CallingSettings(
            organization_id=org_id,
            auto_call_failed_attempts=AUTO_RETRY_FAILED_ATTEMPTS,
            retry_delay_minutes=AUTO_RETRY_DELAY_MINUTES,
            max_retry_attempts=AUTO_RETRY_MAX_ATTEMPTS,
            created_at=now,
            updated_at=now,
        )
        db.add(settings)
        db.commit()
        db.refresh(settings)
        return settings

    if _apply_platform_policy(settings):
        settings.updated_at = now
        db.commit()
        db.refresh(settings)

    return settings


@router.get("", response_model=CallingSettingsOut)
def get_calling_settings(
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    """
    Return platform calling policy (always automatic, 60-minute retry).
    """
    settings = _get_or_create_settings(db, org_id)
    out = CallingSettingsOut.model_validate(settings)
    out.calling_mode = "AUTOMATIC"
    return out


@router.post("", response_model=CallingSettingsOut)
@router.put("", response_model=CallingSettingsOut)
def update_calling_settings(
    payload: CallingSettingsUpdate,
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    """
    Calling retry is platform-fixed (always on, 1 hour delay).
    Accepts the update payload for API compatibility but ignores overrides.
    """
    del payload  # client overrides are not applied
    settings = _get_or_create_settings(db, org_id)

    from app.services.call_queue_service import schedule_eligible_auto_retries

    schedule_eligible_auto_retries(db, org_id)

    out = CallingSettingsOut.model_validate(settings)
    out.calling_mode = "AUTOMATIC"
    return out
