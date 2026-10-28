"""Deprecated Firebase routes — always report disabled (PostgreSQL only)."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_admin
from app.core.firebase import get_firebase_status
from app.services.firestore_service import firestore_service

router = APIRouter(prefix="/firebase", tags=["Firebase (disabled)"])


@router.get("/status")
def firebase_status(_admin=Depends(get_current_admin)) -> Dict[str, Any]:
    return get_firebase_status()


@router.post("/test-connection")
def firebase_test_connection(_admin=Depends(get_current_admin)) -> Dict[str, Any]:
    return {"ok": False, "status": get_firebase_status()}


@router.post("/sync")
def firebase_sync(
    _admin=Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return firestore_service.sync_all_to_firestore(db)
