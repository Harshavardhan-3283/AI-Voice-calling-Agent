"""Apply SQL files from database/ — schema DDL lives in SQL, not hardcoded in Python."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterable, List

from sqlalchemy import text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

# Single CRM schema file (CREATE + migrations). No duplicate SQL sources.
CRM_DATABASE_SQL = "database.sql"


def database_dir() -> Path:
    # backend/app/core/sql_runner.py → repo root / database
    return Path(__file__).resolve().parents[3] / "database"


def split_sql_statements(sql: str) -> List[str]:
    """Split a SQL script into statements (skips empty / comment-only chunks)."""
    statements: List[str] = []
    for raw in sql.split(";"):
        lines = [
            ln
            for ln in raw.splitlines()
            if ln.strip() and not ln.strip().startswith("--")
        ]
        body = "\n".join(lines).strip()
        if body:
            statements.append(body)
    return statements


def _is_ignorable(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return (
        "already exists" in msg
        or "duplicate" in msg
        or "does not exist" in msg
    )


def apply_sql_file(engine: Engine, path: Path, *, ignore_exists: bool = True) -> int:
    """Execute one .sql file. Returns number of statements attempted.

    Each statement runs in its own SAVEPOINT so one failure cannot abort
    the rest of the script (PostgreSQL InFailedSqlTransaction).
    """
    if not path.exists():
        logger.warning("[sql] File not found: %s", path)
        return 0
    sql = path.read_text(encoding="utf-8")
    stmts = split_sql_statements(sql)
    applied = 0
    with engine.begin() as conn:
        for i, stmt in enumerate(stmts):
            sp = f"sql_stmt_{i}"
            conn.execute(text(f"SAVEPOINT {sp}"))
            try:
                conn.execute(text(stmt))
                conn.execute(text(f"RELEASE SAVEPOINT {sp}"))
                applied += 1
            except Exception as exc:
                conn.execute(text(f"ROLLBACK TO SAVEPOINT {sp}"))
                if ignore_exists and _is_ignorable(exc):
                    logger.debug("[sql] skip: %s (%s)", stmt[:60].replace("\n", " "), exc)
                    continue
                logger.warning("[sql] WARN %s ... %s", stmt[:80].replace("\n", " "), exc)
    logger.info("[sql] Applied %s (%s statements)", path.name, applied)
    return applied


def apply_crm_sql_files(engine: Engine, files: Iterable[str] | None = None) -> None:
    """Apply the single CRM file: database/database.sql"""
    root = database_dir()
    names = list(files) if files is not None else [CRM_DATABASE_SQL]
    for name in names:
        apply_sql_file(engine, root / name)
