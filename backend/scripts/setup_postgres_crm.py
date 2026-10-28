"""Create voice_crm and apply the single SQL file: database/database.sql

Use --drop to wipe public schema first (fresh apply of CREATE TABLE definitions).
"""
from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, inspect, text


def as_psycopg(url: str) -> str:
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def main() -> int:
    from app.core.config import settings
    from app.core.sql_runner import CRM_DATABASE_SQL, apply_crm_sql_files, database_dir

    drop = "--drop" in sys.argv

    url = settings.DATABASE_URL or ""
    if url.startswith("sqlite"):
        print("Still on SQLite; set DATABASE_URL to postgresql in backend/.env")
        return 1

    cleaned = url.replace("postgresql+psycopg://", "postgresql://", 1)
    cleaned = cleaned.replace("postgresql+psycopg2://", "postgresql://", 1)
    parsed = urlparse(cleaned)
    db_name = (parsed.path or "/voice_crm").lstrip("/") or "voice_crm"

    if cleaned.rstrip("/").endswith("/" + db_name):
        admin_plain = cleaned[: -len(db_name)] + "postgres"
    else:
        admin_plain = cleaned.rstrip("/") + "/../postgres"
    admin_url = as_psycopg(admin_plain)

    print("Ensuring database exists:", db_name)
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :n"),
            {"n": db_name},
        ).fetchone()
        if not exists:
            conn.execute(text('CREATE DATABASE "' + db_name + '"'))
            print("Created database:", db_name)
        else:
            print("Database already exists:", db_name)
    admin_engine.dispose()

    from app.core.database import Base, engine
    import app.models  # noqa: F401
    import app.models.models  # noqa: F401

    if drop:
        print("Dropping public schema (fresh start)…")
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
            conn.execute(text("GRANT ALL ON SCHEMA public TO public"))

    sql_path = database_dir() / CRM_DATABASE_SQL
    print("Applying single SQL file:", sql_path)
    if not sql_path.exists():
        print("ERROR: missing", sql_path)
        return 1
    apply_crm_sql_files(engine)

    print("Syncing any model-only tables (create_all)…")
    Base.metadata.create_all(bind=engine)

    # Schema wipe removes admin_users — recreate from ADMIN_BOOTSTRAP_* in .env
    from app.services.admin_bootstrap import ensure_admin_passwords, primary_admin_email

    ok = ensure_admin_passwords(force_password_sync=True)
    if ok:
        print("Primary admin ready:", primary_admin_email())
    else:
        print(
            "WARNING: set ADMIN_BOOTSTRAP_EMAIL and ADMIN_BOOTSTRAP_PASSWORD in backend/.env"
        )

    tables = sorted(inspect(engine).get_table_names())
    print("OK -", len(tables), "tables in", db_name)
    for t in tables:
        print(" -", t)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
