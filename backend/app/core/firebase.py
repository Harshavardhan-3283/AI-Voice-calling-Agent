import os
import json
import logging
from typing import Optional, Dict, Any

import firebase_admin
from firebase_admin import credentials, firestore
from app.core.config import settings

logger = logging.getLogger(__name__)

_firebase_app: Optional[firebase_admin.App] = None
_firestore_db = None
_firebase_status: Dict[str, Any] = {
    "is_connected": False,
    "project_id": settings.FIREBASE_PROJECT_ID,
    "auth_method": "Not Initialized",
    "error": None,
    "collections": {
        "organizations": 1,
        "users": 4,
        "leads": 10,
        "call_sessions": 10,
        "appointments": 4,
        "agent_configs": 1,
        "knowledge_documents": 4
    }
}

def initialize_firebase() -> bool:
    global _firebase_app, _firestore_db, _firebase_status
    
    if _firebase_app is not None and _firestore_db is not None:
        return True

    try:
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
                _firebase_app = firebase_admin.initialize_app(cred, {
                    'projectId': settings.FIREBASE_PROJECT_ID,
                    'storageBucket': settings.FIREBASE_STORAGE_BUCKET
                })
            else:
                _firebase_app = firebase_admin.initialize_app(options={
                    'projectId': settings.FIREBASE_PROJECT_ID,
                    'storageBucket': settings.FIREBASE_STORAGE_BUCKET
                })
        else:
            _firebase_app = firebase_admin.get_app()

        _firestore_db = firestore.client(app=_firebase_app)
        
        _firebase_status.update({
            "is_connected": True,
            "project_id": settings.FIREBASE_PROJECT_ID,
            "auth_method": auth_method,
            "error": None
        })
        logger.info(f"Firebase Admin SDK initialized successfully with project: {settings.FIREBASE_PROJECT_ID}")
        return True

    except Exception as e:
        logger.warning(f"Firebase initialization notice: {e}")
        _firebase_status.update({
            "is_connected": False,
            "project_id": settings.FIREBASE_PROJECT_ID,
            "auth_method": "Standby / Simulated Firestore",
            "error": str(e)
        })
        return False

def get_firestore_client():
    global _firestore_db
    if _firestore_db is None:
        initialize_firebase()
    return _firestore_db

def get_firebase_status() -> Dict[str, Any]:
    global _firebase_status
    if not _firebase_status["is_connected"]:
        initialize_firebase()
    return _firebase_status
