from __future__ import annotations

from typing import Any, Dict
from urllib.parse import urlparse

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base
from app.core.config import settings

_url = settings.DATABASE_URL or ""
is_sqlite = _url.startswith("sqlite")
# Support both postgresql:// and postgresql+psycopg://
if _url.startswith("postgresql://"):
    _url = _url.replace("postgresql://", "postgresql+psycopg://", 1)

connect_args: Dict[str, Any] = {"check_same_thread": False} if is_sqlite else {"connect_timeout": 5}
if (not is_sqlite) and (getattr(settings, "APP_ENV", "development") or "").lower() == "production" and "sslmode=" not in _url.lower():
    connect_args["sslmode"] = "require"

engine_kwargs = {
    "connect_args": connect_args,
    "echo": False,
    "pool_pre_ping": True,
}
if not is_sqlite:
    engine_kwargs.update({
        "pool_size": 10,
        "max_overflow": 20,
        "pool_recycle": 1800,
        "pool_timeout": 30,
    })

engine = create_engine(_url, **engine_kwargs)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def sanitized_database_identity() -> Dict[str, Any]:
    """Host/db/user/dialect only — never includes password or full URL."""
    raw = settings.DATABASE_URL or ""
    if raw.startswith("sqlite"):
        path = raw.split("///")[-1] if "///" in raw else raw
        return {
            "dialect": "sqlite",
            "database": path,
            "host": None,
            "port": None,
            "user": None,
            "schema": None,
        }
    parsed = urlparse(raw.replace("postgresql+psycopg://", "postgresql://", 1))
    identity: Dict[str, Any] = {
        "dialect": "postgresql",
        "host": parsed.hostname,
        "port": parsed.port or 5432,
        "database": (parsed.path or "").lstrip("/") or None,
        "user": parsed.username,
        "schema": None,
    }
    try:
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT current_database(), current_schema(), "
                    "current_setting('search_path', true)"
                )
            ).one()
            identity["database"] = row[0]
            identity["schema"] = row[1]
            identity["search_path"] = row[2]
    except Exception as exc:
        identity["probe_error"] = type(exc).__name__
    return identity


def set_rls_tenant_context(db: Any, *, organization_id: Optional[str] = None, bypass: bool = False) -> None:
    """Bind PostgreSQL session-local RLS context for tenant isolation (no-op on SQLite)."""
    if is_sqlite or db is None:
        return
    try:
        db.execute(
            text(
                "SELECT set_config('app.bypass_rls', :bypass, true), "
                "set_config('app.current_org_id', :org_id, true)"
            ),
            {
                "bypass": "true" if bypass else "false",
                "org_id": organization_id or "",
            },
        )
    except Exception:
        # Avoid breaking startup/mocked test sessions when PostgreSQL isn't active
        pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
