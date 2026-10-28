"""Firebase / Firestore helpers.

CRM primary database is PostgreSQL. Firestore is optional and disabled unless
USE_FIREBASE_DB=true. When disabled, all helpers are safe no-ops.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Dict, Optional

from app.core.config import settings

logger = logging.getLogger(__name__)

_firebase_app = None
_firestore_db = None
_firebase_status: Dict[str, Any] = {
    "is_connected": False,
    "project_id": settings.FIREBASE_PROJECT_ID,
    "auth_method": "Disabled",
    "error": None,
    "collections": {},
    "enabled": bool(settings.USE_FIREBASE_DB),
}


def initialize_firebase() -> bool:
    """Initialize Firebase Admin SDK. Returns False when disabled or unavailable."""
    global _firebase_app, _firestore_db, _firebase_status

    if not settings.USE_FIREBASE_DB:
        _firebase_status.update({
            "is_connected": False,
            "enabled": False,
            "auth_method": "Disabled (PostgreSQL is primary DB)",
            "error": "USE_FIREBASE_DB=false",
            "collections": {},
        })
        return False

    if _firebase_app is not None and _firestore_db is not None:
        return True

    try:
        import firebase_admin
        from firebase_admin import credentials, firestore

        cred = None
        auth_method = "Project ID (Application Default)"

        if settings.FIREBASE_CREDENTIALS_PATH and os.path.exists(settings.FIREBASE_CREDENTIALS_PATH):
            cred = credentials.Certificate(settings.FIREBASE_CREDENTIALS_PATH)
            auth_method = f"Service Account File ({os.path.basename(settings.FIREBASE_CREDENTIALS_PATH)})"
        elif os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON"):
            sa_data = json.loads(os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON"))
            cred = credentials.Certificate(sa_data)
            auth_method = "Service Account JSON (Environment)"

        if not firebase_admin._apps:
            if cred:
                _firebase_app = firebase_admin.initialize_app(
                    cred,
                    {
                        "projectId": settings.FIREBASE_PROJECT_ID,
                        "storageBucket": settings.FIREBASE_STORAGE_BUCKET,
                    },
                )
            else:
                _firebase_app = firebase_admin.initialize_app(
                    options={
                        "projectId": settings.FIREBASE_PROJECT_ID,
                        "storageBucket": settings.FIREBASE_STORAGE_BUCKET,
                    }
                )
        else:
            _firebase_app = firebase_admin.get_app()

        _firestore_db = firestore.client(app=_firebase_app)
        _firebase_status.update({
            "is_connected": True,
            "enabled": True,
            "project_id": settings.FIREBASE_PROJECT_ID,
            "auth_method": auth_method,
            "error": None,
        })
        logger.info("Firebase Admin SDK initialized for project %s", settings.FIREBASE_PROJECT_ID)
        return True
    except Exception as e:
        logger.warning("Firebase initialization skipped: %s", e)
        _firebase_status.update({
            "is_connected": False,
            "enabled": True,
            "project_id": settings.FIREBASE_PROJECT_ID,
            "auth_method": "Unavailable",
            "error": str(e),
            "collections": {},
        })
        return False


def get_firestore_client():
    """Return Firestore client or None when Firebase is disabled / unavailable."""
    if not settings.USE_FIREBASE_DB:
        return None
    global _firestore_db
    if _firestore_db is None:
        initialize_firebase()
    return _firestore_db


def get_firebase_status() -> Dict[str, Any]:
    if not settings.USE_FIREBASE_DB:
        return {
            "is_connected": False,
            "enabled": False,
            "project_id": settings.FIREBASE_PROJECT_ID,
            "auth_method": "Disabled (PostgreSQL is primary DB)",
            "error": "USE_FIREBASE_DB=false",
            "collections": {},
        }
    if not _firebase_status.get("is_connected"):
        initialize_firebase()
    return dict(_firebase_status)
