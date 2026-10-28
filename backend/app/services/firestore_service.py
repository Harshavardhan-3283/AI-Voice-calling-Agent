"""Legacy Firestore sync stub.

CRM data is stored only in PostgreSQL (voice_crm). These methods remain as
no-ops so older call sites do not break, but they never write to Firebase.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


class FirestoreService:
    def __init__(self) -> None:
        self.db_firestore = None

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

    def sync_enquiry(self, enq: Any) -> Optional[bool]:
        logger.debug("[firestore] Enquiry sync skipped for %s", getattr(enq, "id", None))
        return None

    def sync_enquiry_to_firestore(self, enq: Any) -> Optional[bool]:
        """Alias for older call sites — PostgreSQL is SoT; no Firebase write."""
        return self.sync_enquiry(enq)


firestore_service = FirestoreService()
