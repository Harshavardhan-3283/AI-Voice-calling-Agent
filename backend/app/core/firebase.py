"""Firebase disabled stub — CRM uses PostgreSQL only."""
from __future__ import annotations

from typing import Any, Dict


def initialize_firebase() -> bool:
    return False


def get_firestore_client():
    return None


def get_firebase_status() -> Dict[str, Any]:
    return {
        "enabled": False,
        "is_connected": False,
        "message": "Firebase disabled; CRM uses PostgreSQL only",
    }
