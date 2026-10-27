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
    "phone": "ALTER TABLE users ADD COLUMN phone VARCHAR(32)",
    "status": "ALTER TABLE users ADD COLUMN status VARCHAR(32) DEFAULT 'ACTIVE'",
    "client_role_id": "ALTER TABLE users ADD COLUMN client_role_id VARCHAR(64)",
    "permission_overrides": "ALTER TABLE users ADD COLUMN permission_overrides JSON",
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


_PROJECT_COLUMNS = {
    "leads": "ALTER TABLE leads ADD COLUMN project_id VARCHAR(64)",
    "call_sessions": "ALTER TABLE call_sessions ADD COLUMN project_id VARCHAR(64)",
    "appointments": "ALTER TABLE appointments ADD COLUMN project_id VARCHAR(64)",
    "applications": "ALTER TABLE applications ADD COLUMN project_id VARCHAR(64)",
    "agent_configs": "ALTER TABLE agent_configs ADD COLUMN project_id VARCHAR(64)",
    "knowledge_documents": "ALTER TABLE knowledge_documents ADD COLUMN project_id VARCHAR(64)",
    "call_jobs": "ALTER TABLE call_jobs ADD COLUMN project_id VARCHAR(64)",
}


def ensure_projects_schema() -> None:
    """Create projects table + project_id columns, then backfill Default projects."""
    try:
        from app.core.database import Base
        from app.models.models import Project  # noqa: F401

        Base.metadata.create_all(bind=engine)
        insp = inspect(engine)
        tables = insp.get_table_names()
        with engine.begin() as conn:
            if "projects" in tables:
                proj_cols = {c["name"] for c in insp.get_columns("projects")}
                if "training_profile" not in proj_cols:
                    conn.execute(text("ALTER TABLE projects ADD COLUMN training_profile JSON"))
                    logger.info("[schema] Added projects.training_profile")
            for table, ddl in _PROJECT_COLUMNS.items():
                if table not in tables:
                    continue
                existing = {c["name"] for c in insp.get_columns(table)}
                if "project_id" not in existing:
                    conn.execute(text(ddl))
                    logger.info("[schema] Added %s.project_id", table)
        # Backfill: one Default project per org + assign legacy NULL rows
        try:
            from app.core.database import SessionLocal
            from app.services.project_service import backfill_all_orgs

            db = SessionLocal()
            try:
                n = backfill_all_orgs(db)
                if n:
                    logger.info("[schema] Created default projects for %s orgs", n)
            finally:
                db.close()
        except Exception:
            logger.exception("[schema] Project backfill failed (non-fatal)")
    except Exception:
        logger.exception("[schema] Failed to ensure projects schema")


_CALL_SESSION_RETRY_COLUMNS = {
    "original_call_id": "ALTER TABLE call_sessions ADD COLUMN original_call_id VARCHAR(64)",
    "retry_attempt": "ALTER TABLE call_sessions ADD COLUMN retry_attempt INTEGER DEFAULT 0",
    "retry_source": "ALTER TABLE call_sessions ADD COLUMN retry_source VARCHAR(32)",
    "retry_status": "ALTER TABLE call_sessions ADD COLUMN retry_status VARCHAR(32) DEFAULT 'NONE'",
    "next_retry_at": "ALTER TABLE call_sessions ADD COLUMN next_retry_at DATETIME",
    "retry_count": "ALTER TABLE call_sessions ADD COLUMN retry_count INTEGER DEFAULT 0",
}


def ensure_retry_schema() -> None:
    """Create calling_settings table and add CallSession retry columns if missing."""
    try:
        from app.core.database import Base
        import app.models  # noqa: F401
        Base.metadata.create_all(bind=engine)
        insp = inspect(engine)
        if "call_sessions" not in insp.get_table_names():
            return
        existing = {c["name"] for c in insp.get_columns("call_sessions")}
        with engine.begin() as conn:
            for col, ddl in _CALL_SESSION_RETRY_COLUMNS.items():
                if col not in existing:
                    conn.execute(text(ddl))
                    logger.info("[schema] Added call_sessions.%s", col)
    except Exception:
        logger.exception("[schema] Failed to ensure retry schema")


_ORGANIZATION_ENQUIRY_COLUMNS = {
    "is_access_approved": "ALTER TABLE organizations ADD COLUMN is_access_approved BOOLEAN DEFAULT 1",
    "subscription_status": "ALTER TABLE organizations ADD COLUMN subscription_status VARCHAR(32) DEFAULT 'ACTIVE'",
}

_SUBSCRIPTION_ENQUIRY_COLUMNS = {
    "account_type": "ALTER TABLE subscription_enquiries ADD COLUMN account_type VARCHAR(32) DEFAULT 'COMPANY'",
    "company_name": "ALTER TABLE subscription_enquiries ADD COLUMN company_name VARCHAR(255)",
    "contact_name": "ALTER TABLE subscription_enquiries ADD COLUMN contact_name VARCHAR(255)",
    "mobile_number": "ALTER TABLE subscription_enquiries ADD COLUMN mobile_number VARCHAR(32) DEFAULT ''",
    "email_address": "ALTER TABLE subscription_enquiries ADD COLUMN email_address VARCHAR(255) DEFAULT ''",
    "company_address": "ALTER TABLE subscription_enquiries ADD COLUMN company_address TEXT",
    "selected_plan": "ALTER TABLE subscription_enquiries ADD COLUMN selected_plan VARCHAR(64) DEFAULT 'Growth'",
    "subscription_amount": "ALTER TABLE subscription_enquiries ADD COLUMN subscription_amount VARCHAR(64) DEFAULT '₹7,999'",
    "billing_period": "ALTER TABLE subscription_enquiries ADD COLUMN billing_period VARCHAR(32) DEFAULT 'Monthly'",
    "status": "ALTER TABLE subscription_enquiries ADD COLUMN status VARCHAR(32) DEFAULT 'PENDING'",
    "admin_notes": "ALTER TABLE subscription_enquiries ADD COLUMN admin_notes TEXT",
    "reviewed_by": "ALTER TABLE subscription_enquiries ADD COLUMN reviewed_by VARCHAR(128)",
    "reviewed_at": "ALTER TABLE subscription_enquiries ADD COLUMN reviewed_at DATETIME",
}


def ensure_enquiries_schema() -> None:
    """Ensure subscription_enquiries table exists and organization/enquiry columns are present."""
    try:
        from app.core.database import Base
        from app.models.models import SubscriptionEnquiry  # noqa: F401
        Base.metadata.create_all(bind=engine)
        insp = inspect(engine)
        tables = insp.get_table_names()
        with engine.begin() as conn:
            if "organizations" in tables:
                org_cols = {c["name"] for c in insp.get_columns("organizations")}
                for col, ddl in _ORGANIZATION_ENQUIRY_COLUMNS.items():
                    if col not in org_cols:
                        conn.execute(text(ddl))
                        logger.info("[schema] Added organizations.%s", col)
            if "subscription_enquiries" in tables:
                enq_cols = {c["name"] for c in insp.get_columns("subscription_enquiries")}
                for col, ddl in _SUBSCRIPTION_ENQUIRY_COLUMNS.items():
                    if col not in enq_cols:
                        conn.execute(text(ddl))
                        logger.info("[schema] Added subscription_enquiries.%s", col)
    except Exception:
        logger.exception("[schema] Failed to ensure enquiries schema")


def ensure_all_schema() -> None:
    ensure_auth_schema()
    ensure_integrations_schema()
    ensure_admin_users_schema()
    ensure_projects_schema()
    ensure_retry_schema()
    ensure_enquiries_schema()
