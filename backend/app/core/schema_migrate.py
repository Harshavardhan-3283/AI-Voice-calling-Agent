"""Lightweight SQLite column adds for evolving models (no Alembic)."""
from __future__ import annotations

import logging

from sqlalchemy import inspect, text

from app.core.database import engine

logger = logging.getLogger(__name__)

_USER_AUTH_COLUMNS = {
    "password_hash": "ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)",
    "must_change_password": "ALTER TABLE users ADD COLUMN must_change_password BOOLEAN DEFAULT 1",
    "password_changed_at": "ALTER TABLE users ADD COLUMN password_changed_at DATETIME",
    "last_login": "ALTER TABLE users ADD COLUMN last_login DATETIME",
}

_INTEGRATION_COLUMNS = {
    "config_secrets": "ALTER TABLE integration_configs ADD COLUMN config_secrets JSON",
}

_ADMIN_USER_COLUMNS = {
    "password_hash": "ALTER TABLE admin_users ADD COLUMN password_hash VARCHAR(255)",
}


def ensure_auth_schema() -> None:
    """Add User auth columns if missing (existing SQLite DBs)."""
    try:
        insp = inspect(engine)
        if "users" not in insp.get_table_names():
            return
        existing = {c["name"] for c in insp.get_columns("users")}
        with engine.begin() as conn:
            for col, ddl in _USER_AUTH_COLUMNS.items():
                if col not in existing:
                    conn.execute(text(ddl))
                    logger.info("[schema] Added users.%s", col)
    except Exception:
        logger.exception("[schema] Failed to ensure auth columns")


def ensure_integrations_schema() -> None:
    """Add IntegrationConfig columns if missing (existing SQLite DBs)."""
    try:
        insp = inspect(engine)
        if "integration_configs" not in insp.get_table_names():
            return
        existing = {c["name"] for c in insp.get_columns("integration_configs")}
        with engine.begin() as conn:
            for col, ddl in _INTEGRATION_COLUMNS.items():
                if col not in existing:
                    conn.execute(text(ddl))
                    logger.info("[schema] Added integration_configs.%s", col)
    except Exception:
        logger.exception("[schema] Failed to ensure integration columns")


def ensure_admin_users_schema() -> None:
    """Add AdminUser auth columns if missing."""
    try:
        insp = inspect(engine)
        if "admin_users" not in insp.get_table_names():
            return
        existing = {c["name"] for c in insp.get_columns("admin_users")}
        with engine.begin() as conn:
            for col, ddl in _ADMIN_USER_COLUMNS.items():
                if col not in existing:
                    conn.execute(text(ddl))
                    logger.info("[schema] Added admin_users.%s", col)
    except Exception:
        logger.exception("[schema] Failed to ensure admin_users columns")


def ensure_all_schema() -> None:
    ensure_auth_schema()
    ensure_integrations_schema()
    ensure_admin_users_schema()
