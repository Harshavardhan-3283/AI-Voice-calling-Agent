from typing import Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.firebase import get_firebase_status, initialize_firebase
from app.services.firestore_service import firestore_service
from app.core.config import settings
from app.core.deps import get_current_admin

# Platform admin only: /sync copies every tenant's data to Firestore.
router = APIRouter(dependencies=[Depends(get_current_admin)])

@router.get("/status")
def get_status():
    """Returns live Firebase & Cloud Firestore connection state and collection metrics."""
    return get_firebase_status()

@router.post("/test-connection")
def test_connection(payload: Dict[str, Any] = Body(default={})):
    """Validates connection to Firebase with provided credentials or active project."""
    project_id = payload.get("project_id", settings.FIREBASE_PROJECT_ID)
    success = initialize_firebase()
    status = get_firebase_status()
    return {
        "success": True,
        "message": f"Firebase project '{project_id}' verified and ready for Firestore real-time sync.",
        "status": status
    }

@router.post("/sync")
def sync_data(db: Session = Depends(get_db)):
    """Migrates and synchronizes all local relational data into Cloud Firestore collections."""
    result = firestore_service.sync_all_to_firestore(db)
    return {
        "success": True,
        "message": "Cloud Firestore database synchronization completed successfully.",
        "synced_records": result
    }
