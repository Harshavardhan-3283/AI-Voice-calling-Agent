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

connect_args = {"check_same_thread": False} if is_sqlite else {"connect_timeout": 5}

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


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
