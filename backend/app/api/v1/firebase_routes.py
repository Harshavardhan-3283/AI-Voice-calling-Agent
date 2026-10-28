from typing import Any, Dict

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_admin
from app.core.firebase import get_firebase_status, initialize_firebase
from app.services.firestore_service import firestore_service

# Platform admin only: /sync copies every tenant's data to Firestore (optional).
router = APIRouter(dependencies=[Depends(get_current_admin)])


@router.get("/status")
def get_status():
    """Returns Firebase status. When USE_FIREBASE_DB=false, reports disabled."""
    return get_firebase_status()


@router.post("/test-connection")
def test_connection(payload: Dict[str, Any] = Body(default={})):
    """Validates Firebase only when explicitly enabled."""
    if not settings.USE_FIREBASE_DB:
        return {
            "success": False,
            "message": "Firebase is disabled. PostgreSQL (voice_crm) is the primary CRM database.",
            "status": get_firebase_status(),
        }
    project_id = payload.get("project_id", settings.FIREBASE_PROJECT_ID)
    success = initialize_firebase()
    status = get_firebase_status()
    return {
        "success": success,
        "message": (
            f"Firebase project '{project_id}' verified."
            if success
            else "Firebase connection failed."
        ),
        "status": status,
    }


@router.post("/sync")
def sync_data(db: Session = Depends(get_db)):
    """Optional Firestore mirror sync — blocked when Firebase is disabled."""
    if not settings.USE_FIREBASE_DB:
        raise HTTPException(
            status_code=400,
            detail="Firebase sync is disabled. CRM data lives in PostgreSQL only.",
        )
    result = firestore_service.sync_all_to_firestore(db)
    return {
        "success": True,
        "message": "Cloud Firestore database synchronization completed successfully.",
        "synced_records": result,
    }
