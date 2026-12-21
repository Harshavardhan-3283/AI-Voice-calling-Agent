"""Apply idempotent PostgreSQL Row-Level Security policies (database/database_rls.sql).

Supports --dry-run to validate SQL readability without mutating the database.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, text


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply CRM PostgreSQL RLS policies")
    parser.add_argument("--dry-run", action="store_true", help="Validate SQL file without applying")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent.parent
    sql_path = repo_root / "database" / "database_rls.sql"
    if not sql_path.exists():
        print(f"ERROR: Missing RLS SQL script: {sql_path}", file=sys.stderr)
        return 1

    sql_text = sql_path.read_text(encoding="utf-8")
    if args.dry_run:
        print(f"[DRY-RUN] Verified RLS script ({len(sql_text)} bytes): {sql_path}")
        return 0

    db_url = os.getenv("DATABASE_URL", "").strip()
    if not db_url or db_url.startswith("sqlite"):
        print("ERROR: Set PostgreSQL DATABASE_URL before applying RLS.", file=sys.stderr)
        return 1

    if db_url.startswith("postgresql://"):
        db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)

    engine = create_engine(db_url)
    with engine.begin() as conn:
        for stmt in [s.strip() for s in sql_text.split(";\n") if s.strip()]:
            conn.execute(text(stmt))
    print("[OK] PostgreSQL RLS policies & crm_app_user role applied cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
