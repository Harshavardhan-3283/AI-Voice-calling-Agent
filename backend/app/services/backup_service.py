"""Safe SQLite backup — copies DB file without wiping data."""
from __future__ import annotations

import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger(__name__)


def backup_sqlite_database() -> dict:
    url = settings.DATABASE_URL or ""
    if not url.startswith("sqlite"):
        return {"success": False, "error": "Backup helper currently supports SQLite only"}

    # sqlite:///./voice_crm.db or sqlite:////abs/path
    path_part = url.split("sqlite:///")[-1]
    db_path = Path(path_part)
    if not db_path.is_absolute():
        db_path = (Path(__file__).resolve().parents[2] / db_path).resolve()

    if not db_path.exists():
        return {"success": False, "error": f"Database file not found: {db_path}"}

    backup_dir = Path(settings.SQLITE_BACKUP_DIR)
    if not backup_dir.is_absolute():
        backup_dir = (Path(__file__).resolve().parents[2] / backup_dir).resolve()
    backup_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = backup_dir / f"voice_crm_{stamp}.db"
    shutil.copy2(db_path, dest)
    logger.info("[Backup] SQLite copied to %s", dest)
    return {
        "success": True,
        "source": str(db_path),
        "backup": str(dest),
        "bytes": dest.stat().st_size,
    }
