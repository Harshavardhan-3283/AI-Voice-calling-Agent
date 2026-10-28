"""Legacy Firestore sync stub.

CRM data is stored only in PostgreSQL. Kept so /api/v1/firebase/sync can return
a disabled status without breaking the route registration.
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


class FirestoreService:
    def sync_all_to_firestore(self, _db_relational: Session) -> Dict[str, Any]:
        logger.info("[firestore] Sync skipped — PostgreSQL is the CRM system of record")
        return {
            "organizations": 0,
            "users": 0,
            "leads": 0,
            "call_sessions": 0,
            "appointments": 0,
            "agent_configs": 0,
            "knowledge_documents": 0,
            "status": "disabled",
            "message": "USE_FIREBASE_DB=false; CRM uses PostgreSQL only",
        }


firestore_service = FirestoreService()
