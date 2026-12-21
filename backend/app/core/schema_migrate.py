"""Lightweight column adds for evolving models (no Alembic).

Works for both SQLite and PostgreSQL. DDL snippets are dialect-normalized.
"""
from __future__ import annotations

import logging

from sqlalchemy import inspect, text

from app.core.database import engine

logger = logging.getLogger(__name__)


def _dialect_name() -> str:
    try:
        return (engine.dialect.name or "").lower()
    except Exception:
        return "sqlite"


def _normalize_ddl(ddl: str) -> str:
    """Make SQLite-oriented DDL acceptable on PostgreSQL."""
    if _dialect_name() == "postgresql":
        ddl = ddl.replace("DATETIME", "TIMESTAMP")
        ddl = ddl.replace("BOOLEAN DEFAULT 1", "BOOLEAN DEFAULT TRUE")
        ddl = ddl.replace("BOOLEAN DEFAULT 0", "BOOLEAN DEFAULT FALSE")
    return ddl

_USER_AUTH_COLUMNS = {
    "password_hash": "ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)",
    "must_change_password": "ALTER TABLE users ADD COLUMN must_change_password BOOLEAN DEFAULT 1",
    "password_changed_at": "ALTER TABLE users ADD COLUMN password_changed_at DATETIME",
    "token_version": "ALTER TABLE users ADD COLUMN token_version INTEGER DEFAULT 1",
    "mfa_enabled": "ALTER TABLE users ADD COLUMN mfa_enabled BOOLEAN DEFAULT 0",
    "mfa_secret_encrypted": "ALTER TABLE users ADD COLUMN mfa_secret_encrypted TEXT",
    "mfa_recovery_hashes": "ALTER TABLE users ADD COLUMN mfa_recovery_hashes JSON",
    "last_login": "ALTER TABLE users ADD COLUMN last_login DATETIME",
    "phone": "ALTER TABLE users ADD COLUMN phone VARCHAR(32)",
    "status": "ALTER TABLE users ADD COLUMN status VARCHAR(32) DEFAULT 'ACTIVE'",
    "client_role_id": "ALTER TABLE users ADD COLUMN client_role_id VARCHAR(64)",
    "permission_overrides": "ALTER TABLE users ADD COLUMN permission_overrides JSON",
    "google_sub": "ALTER TABLE users ADD COLUMN google_sub VARCHAR(255)",
    "google_issuer": "ALTER TABLE users ADD COLUMN google_issuer VARCHAR(255)",
}

_INTEGRATION_COLUMNS = {
    "config_secrets": "ALTER TABLE integration_configs ADD COLUMN config_secrets JSON",
}

_ADMIN_USER_COLUMNS = {
    "password_hash": "ALTER TABLE admin_users ADD COLUMN password_hash VARCHAR(255)",
    "token_version": "ALTER TABLE admin_users ADD COLUMN token_version INTEGER DEFAULT 1",
    "mfa_enabled": "ALTER TABLE admin_users ADD COLUMN mfa_enabled BOOLEAN DEFAULT 0",
    "mfa_secret_encrypted": "ALTER TABLE admin_users ADD COLUMN mfa_secret_encrypted TEXT",
    "mfa_recovery_hashes": "ALTER TABLE admin_users ADD COLUMN mfa_recovery_hashes JSON",
}

_AUDIT_LOG_COLUMNS = {
    "ip_address": "ALTER TABLE audit_logs ADD COLUMN ip_address VARCHAR(64)",
    "user_agent": "ALTER TABLE audit_logs ADD COLUMN user_agent VARCHAR(512)",
    "resource_id": "ALTER TABLE audit_logs ADD COLUMN resource_id VARCHAR(128)",
    "status": "ALTER TABLE audit_logs ADD COLUMN status VARCHAR(32) DEFAULT 'SUCCESS'",
}

_VOICE_CALL_COLUMNS = {
    "voice_call_id": "ALTER TABLE call_sessions ADD COLUMN voice_call_id VARCHAR(128)",
    "voice_snapshot": "ALTER TABLE call_sessions ADD COLUMN voice_snapshot JSON",
    "voice_snapshot_at": "ALTER TABLE call_sessions ADD COLUMN voice_snapshot_at DATETIME",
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
                    conn.execute(text(_normalize_ddl(ddl)))
                    logger.info("[schema] Added users.%s", col)
            # Stable Google identity: unique (issuer, sub) when linked
            try:
                if _dialect_name() == "postgresql":
                    conn.execute(
                        text(
                            "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_google_identity "
                            "ON users (google_issuer, google_sub) "
                            "WHERE google_sub IS NOT NULL"
                        )
                    )
                else:
                    conn.execute(
                        text(
                            "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_google_identity "
                            "ON users (google_issuer, google_sub)"
                        )
                    )
            except Exception:
                logger.debug("[schema] google identity index skipped", exc_info=True)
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
                    conn.execute(text(_normalize_ddl(ddl)))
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
                    conn.execute(text(_normalize_ddl(ddl)))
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
                    conn.execute(text(_normalize_ddl("ALTER TABLE projects ADD COLUMN training_profile JSON")))
                    logger.info("[schema] Added projects.training_profile")
                if "avatar" not in proj_cols:
                    conn.execute(text(_normalize_ddl("ALTER TABLE projects ADD COLUMN avatar VARCHAR(64)")))
                    logger.info("[schema] Added projects.avatar")
            for table, ddl in _PROJECT_COLUMNS.items():
                if table not in tables:
                    continue
                existing = {c["name"] for c in insp.get_columns(table)}
                if "project_id" not in existing:
                    conn.execute(text(_normalize_ddl(ddl)))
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
                    conn.execute(text(_normalize_ddl(ddl)))
                    logger.info("[schema] Added call_sessions.%s", col)
    except Exception:
        logger.exception("[schema] Failed to ensure retry schema")


_ORGANIZATION_ENQUIRY_COLUMNS = {
    "is_access_approved": "ALTER TABLE organizations ADD COLUMN is_access_approved BOOLEAN DEFAULT 1",
    "subscription_status": "ALTER TABLE organizations ADD COLUMN subscription_status VARCHAR(32) DEFAULT 'ACTIVE'",
    "billing_mode": "ALTER TABLE organizations ADD COLUMN billing_mode VARCHAR(32) DEFAULT 'PAYG'",
    "included_minutes": "ALTER TABLE organizations ADD COLUMN included_minutes INTEGER",
    "subscription_activated_at": "ALTER TABLE organizations ADD COLUMN subscription_activated_at DATETIME",
    "daily_spend_limit": "ALTER TABLE organizations ADD COLUMN daily_spend_limit FLOAT",
    "monthly_spend_limit": "ALTER TABLE organizations ADD COLUMN monthly_spend_limit FLOAT",
}

_SUBSCRIPTION_ENQUIRY_COLUMNS = {
    "account_type": "ALTER TABLE subscription_enquiries ADD COLUMN account_type VARCHAR(32) DEFAULT 'COMPANY'",
    "company_name": "ALTER TABLE subscription_enquiries ADD COLUMN company_name VARCHAR(255)",
    "contact_name": "ALTER TABLE subscription_enquiries ADD COLUMN contact_name VARCHAR(255)",
    "mobile_number": "ALTER TABLE subscription_enquiries ADD COLUMN mobile_number VARCHAR(32) DEFAULT ''",
    "email_address": "ALTER TABLE subscription_enquiries ADD COLUMN email_address VARCHAR(255) DEFAULT ''",
    "company_address": "ALTER TABLE subscription_enquiries ADD COLUMN company_address TEXT",
    "selected_plan": "ALTER TABLE subscription_enquiries ADD COLUMN selected_plan VARCHAR(64) DEFAULT 'Growth'",
    "subscription_amount": "ALTER TABLE subscription_enquiries ADD COLUMN subscription_amount VARCHAR(64) DEFAULT 'â‚¹7,999'",
    "billing_period": "ALTER TABLE subscription_enquiries ADD COLUMN billing_period VARCHAR(32) DEFAULT 'Monthly'",
    "status": "ALTER TABLE subscription_enquiries ADD COLUMN status VARCHAR(32) DEFAULT 'PENDING'",
    "admin_notes": "ALTER TABLE subscription_enquiries ADD COLUMN admin_notes TEXT",
    "reviewed_by": "ALTER TABLE subscription_enquiries ADD COLUMN reviewed_by VARCHAR(128)",
    "reviewed_at": "ALTER TABLE subscription_enquiries ADD COLUMN reviewed_at DATETIME",
    "plan_history": "ALTER TABLE subscription_enquiries ADD COLUMN plan_history JSON",
}


def _backfill_subscription_billing_modes(conn) -> None:
    """Keep PAYG (admin Master Creations) vs SUBSCRIPTION (self-signup) correct.

    Never convert an org to SUBSCRIPTION just because plan_tier is GROWTH/STARTER â€”
    admin-created clients often used those labels while still billed per minute.
    """
    try:
        from app.services.plan_quota_service import PLAN_INCLUDED_MINUTES

        # 1) Master Creations / PAYG plan labels → always PAYG (rate lives on rate_per_minute)
        conn.execute(
            text(
                """
                UPDATE organizations
                SET billing_mode = 'PAYG',
                    included_minutes = NULL,
                    plan_tier = 'PAY_AS_YOU_GO',
                    rate_per_minute = CASE
                        WHEN rate_per_minute IS NULL OR rate_per_minute <= 0 THEN 4.5
                        ELSE rate_per_minute
                    END
                WHERE UPPER(REPLACE(COALESCE(plan_tier, ''), '-', '_')) IN
                      ('PAY_AS_YOU_GO', 'PAYG', 'PAY_AS_YOUGO')
                """
            )
        )

        # 2) Orgs that are NOT from a subscription enquiry and were wrongly stamped
        #    SUBSCRIPTION â†’ restore PAYG (admin / seed clients).
        #    Signup clients stay SUBSCRIPTION via enquiry email / company match below.
        conn.execute(
            text(
                """
                UPDATE organizations
                SET billing_mode = 'PAYG',
                    included_minutes = NULL,
                    plan_tier = 'PAY_AS_YOU_GO',
                    rate_per_minute = CASE
                        WHEN rate_per_minute IS NULL OR rate_per_minute <= 0 THEN 4.5
                        ELSE rate_per_minute END
                WHERE COALESCE(billing_mode, '') = 'SUBSCRIPTION'
                  AND NOT EXISTS (
                    SELECT 1 FROM subscription_enquiries se
                    WHERE lower(COALESCE(se.email_address, '')) =
                          lower(COALESCE(organizations.contact_email, ''))
                       OR lower(COALESCE(se.company_name, '')) =
                          lower(COALESCE(organizations.name, ''))
                  )
                """
            )
        )

        # 3) True signup enquiries â†’ SUBSCRIPTION + included minutes
        for tier, minutes in PLAN_INCLUDED_MINUTES.items():
            conn.execute(
                text(
                    """
                    UPDATE organizations
                    SET billing_mode = 'SUBSCRIPTION',
                        included_minutes = :mins,
                        rate_per_minute = 0
                    WHERE EXISTS (
                        SELECT 1 FROM subscription_enquiries se
                        WHERE (
                            lower(COALESCE(se.email_address, '')) =
                              lower(COALESCE(organizations.contact_email, ''))
                            OR lower(COALESCE(se.company_name, '')) =
                              lower(COALESCE(organizations.name, ''))
                        )
                        AND UPPER(REPLACE(COALESCE(se.selected_plan, ''), '-', '_')) LIKE :tier_like
                    )
                    """
                ),
                {"mins": minutes, "tier_like": f"%{tier}%"},
            )

        # 4) Already-SUBSCRIPTION orgs: fill missing included_minutes from plan_tier
        for tier, minutes in PLAN_INCLUDED_MINUTES.items():
            conn.execute(
                text(
                    """
                    UPDATE organizations
                    SET included_minutes = :mins
                    WHERE COALESCE(billing_mode, '') = 'SUBSCRIPTION'
                      AND (included_minutes IS NULL OR included_minutes <= 0)
                      AND UPPER(REPLACE(COALESCE(plan_tier, ''), '-', '_')) = :tier
                    """
                ),
                {"mins": minutes, "tier": tier},
            )

        logger.info("[schema] Synced organization billing_mode (PAYG vs SUBSCRIPTION)")
    except Exception:
        logger.exception("[schema] Subscription billing backfill failed (non-fatal)")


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
                        conn.execute(text(_normalize_ddl(ddl)))
                        logger.info("[schema] Added organizations.%s", col)
                _backfill_subscription_billing_modes(conn)
                # Existing approved subscription tenants: start a fresh 30-day calling window
                # from migration time so deploy does not instantly expire live clients.
                try:
                    conn.execute(
                        text(
                            """
                            UPDATE organizations
                            SET subscription_activated_at = CURRENT_TIMESTAMP
                            WHERE COALESCE(billing_mode, '') = 'SUBSCRIPTION'
                              AND COALESCE(is_access_approved, TRUE) = TRUE
                              AND subscription_activated_at IS NULL
                            """
                        )
                    )
                except Exception:
                    logger.exception("[schema] subscription_activated_at backfill failed (non-fatal)")
            if "subscription_enquiries" in tables:
                enq_cols = {c["name"] for c in insp.get_columns("subscription_enquiries")}
                for col, ddl in _SUBSCRIPTION_ENQUIRY_COLUMNS.items():
                    if col not in enq_cols:
                        conn.execute(text(_normalize_ddl(ddl)))
                        logger.info("[schema] Added subscription_enquiries.%s", col)
    except Exception:
        logger.exception("[schema] Failed to ensure enquiries schema")


def ensure_voice_call_schema() -> None:
    """Add the CRM snapshot fields for feature-flagged /service calls."""
    try:
        insp = inspect(engine)
        if "call_sessions" not in insp.get_table_names():
            return
        existing = {c["name"] for c in insp.get_columns("call_sessions")}
        with engine.begin() as conn:
            for col, ddl in _VOICE_CALL_COLUMNS.items():
                if col not in existing:
                    conn.execute(text(_normalize_ddl(ddl)))
                    logger.info("[schema] Added call_sessions.%s", col)
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_call_sessions_voice_call_id ON call_sessions (voice_call_id)"))
    except Exception:
        logger.exception("[schema] Failed to ensure voice call columns")


def ensure_business_profile_schema() -> None:
    """Ensure business profile and version tables exist."""
    try:
        from app.models.models import BusinessProfile, BusinessProfileProject, CrmProfileVersion
        from app.core.database import Base
        Base.metadata.create_all(
            bind=engine,
            tables=[
                BusinessProfile.__table__,
                BusinessProfileProject.__table__,
                CrmProfileVersion.__table__,
            ],
        )
    except Exception:
        logger.exception("[schema] Failed to ensure business profile tables")


def ensure_api_keys_and_lead_intake_schema() -> None:
    """Ensure api_keys, dnc_audit_logs tables and new organization/lead columns exist."""
    try:
        from app.models.models import ApiKey, DncAuditLog
        from app.core.database import Base
        Base.metadata.create_all(
            bind=engine,
            tables=[
                ApiKey.__table__,
                DncAuditLog.__table__,
            ],
        )

        insp = inspect(engine)
        tables = insp.get_table_names()

        if "api_keys" in tables:
            key_cols = {c["name"] for c in insp.get_columns("api_keys")}
            with engine.begin() as conn:
                if "project_id" not in key_cols:
                    conn.execute(text(_normalize_ddl("ALTER TABLE api_keys ADD COLUMN project_id VARCHAR(64)")))
                    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_api_keys_project_id ON api_keys (project_id)"))
                    logger.info("[schema] Added api_keys.project_id")
                if "encrypted_raw_key" not in key_cols:
                    conn.execute(text(_normalize_ddl("ALTER TABLE api_keys ADD COLUMN encrypted_raw_key TEXT")))
                    logger.info("[schema] Added api_keys.encrypted_raw_key")

        # Add missing columns to organizations
        if "organizations" in tables:
            org_cols = {c["name"] for c in insp.get_columns("organizations")}
            org_additions = {
                "auto_call_new_leads": "ALTER TABLE organizations ADD COLUMN auto_call_new_leads BOOLEAN DEFAULT 0",
                "auto_call_delay_seconds": "ALTER TABLE organizations ADD COLUMN auto_call_delay_seconds INTEGER DEFAULT 30",
                "auto_call_sources": "ALTER TABLE organizations ADD COLUMN auto_call_sources JSON DEFAULT '[\"website\"]'",
                "platform_permissions": "ALTER TABLE organizations ADD COLUMN platform_permissions JSON",
            }
            with engine.begin() as conn:
                for col, ddl in org_additions.items():
                    if col not in org_cols:
                        conn.execute(text(_normalize_ddl(ddl)))
                        logger.info("[schema] Added organizations.%s", col)

        # Add missing columns to leads
        if "leads" in tables:
            lead_cols = {c["name"] for c in insp.get_columns("leads")}
            lead_additions = {
                "idempotency_key": "ALTER TABLE leads ADD COLUMN idempotency_key VARCHAR(128)",
                "is_dnc": "ALTER TABLE leads ADD COLUMN is_dnc BOOLEAN DEFAULT 0",
                "dnc_reason": "ALTER TABLE leads ADD COLUMN dnc_reason VARCHAR(255)",
                "dnc_at": "ALTER TABLE leads ADD COLUMN dnc_at TIMESTAMP",
                "consent_text": "ALTER TABLE leads ADD COLUMN consent_text TEXT",
                "consent_hash": "ALTER TABLE leads ADD COLUMN consent_hash VARCHAR(64)",
                "consent_timestamp": "ALTER TABLE leads ADD COLUMN consent_timestamp TIMESTAMP",
                "consent_ip_hash": "ALTER TABLE leads ADD COLUMN consent_ip_hash VARCHAR(64)",
                "consent_user_agent": "ALTER TABLE leads ADD COLUMN consent_user_agent VARCHAR(512)",
                "last_called_at": "ALTER TABLE leads ADD COLUMN last_called_at TIMESTAMP",
                "call_status": "ALTER TABLE leads ADD COLUMN call_status VARCHAR(64) DEFAULT 'IDLE'",
                "call_skip_reason": "ALTER TABLE leads ADD COLUMN call_skip_reason VARCHAR(64)",
            }
            with engine.begin() as conn:
                for col, ddl in lead_additions.items():
                    if col not in lead_cols:
                        conn.execute(text(_normalize_ddl(ddl)))
                        logger.info("[schema] Added leads.%s", col)
                conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_leads_idempotency_key ON leads (idempotency_key)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_leads_phone ON leads (phone)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_leads_is_dnc ON leads (is_dnc)"))
    except Exception:
        logger.exception("[schema] Failed to ensure api_keys and lead intake schema")


def ensure_multilingual_schema() -> None:
    """Ensure preferred_language on leads and language on call_sessions."""
    try:
        insp = inspect(engine)
        tables = insp.get_table_names()
        with engine.begin() as conn:
            if "leads" in tables:
                lead_cols = {c["name"] for c in insp.get_columns("leads")}
                if "preferred_language" not in lead_cols:
                    conn.execute(text("ALTER TABLE leads ADD COLUMN preferred_language VARCHAR(32)"))
                    logger.info("[schema] Added leads.preferred_language")
            if "call_sessions" in tables:
                call_cols = {c["name"] for c in insp.get_columns("call_sessions")}
                if "language" not in call_cols:
                    conn.execute(text("ALTER TABLE call_sessions ADD COLUMN language VARCHAR(32)"))
                    logger.info("[schema] Added call_sessions.language")
    except Exception:
        logger.exception("[schema] Failed to ensure multilingual schema")


def ensure_multi_industry_schema() -> None:
    """Add multi-industry dynamic schema columns if missing."""
    try:
        insp = inspect(engine)
        tables = insp.get_table_names()
        with engine.begin() as conn:
            if "projects" in tables:
                p_cols = {c["name"] for c in insp.get_columns("projects")}
                if "industry_vertical" not in p_cols:
                    conn.execute(text("ALTER TABLE projects ADD COLUMN industry_vertical VARCHAR(64) DEFAULT 'REAL_ESTATE'"))
                    logger.info("[schema] Added projects.industry_vertical")
                if "offering_metadata" not in p_cols:
                    conn.execute(text("ALTER TABLE projects ADD COLUMN offering_metadata JSON"))
                    logger.info("[schema] Added projects.offering_metadata")
                if "qualification_schema" not in p_cols:
                    conn.execute(text("ALTER TABLE projects ADD COLUMN qualification_schema JSON"))
                    logger.info("[schema] Added projects.qualification_schema")

            if "organizations" in tables:
                org_cols = {c["name"] for c in insp.get_columns("organizations")}
                if "industry_vertical" not in org_cols:
                    conn.execute(text("ALTER TABLE organizations ADD COLUMN industry_vertical VARCHAR(64) DEFAULT 'REAL_ESTATE'"))
                    logger.info("[schema] Added organizations.industry_vertical")

            if "leads" in tables:
                l_cols = {c["name"] for c in insp.get_columns("leads")}
                if "extracted_data" not in l_cols:
                    conn.execute(text("ALTER TABLE leads ADD COLUMN extracted_data JSON"))
                    logger.info("[schema] Added leads.extracted_data")
                if "industry_vertical" not in l_cols:
                    conn.execute(text("ALTER TABLE leads ADD COLUMN industry_vertical VARCHAR(64)"))
                    logger.info("[schema] Added leads.industry_vertical")

            if "call_sessions" in tables:
                cs_cols = {c["name"] for c in insp.get_columns("call_sessions")}
                if "extracted_data" not in cs_cols:
                    conn.execute(text("ALTER TABLE call_sessions ADD COLUMN extracted_data JSON"))
                    logger.info("[schema] Added call_sessions.extracted_data")

            if "appointments" in tables:
                apt_cols = {c["name"] for c in insp.get_columns("appointments")}
                if "appointment_type" not in apt_cols:
                    conn.execute(text("ALTER TABLE appointments ADD COLUMN appointment_type VARCHAR(64) DEFAULT 'SITE_VISIT'"))
                    logger.info("[schema] Added appointments.appointment_type")
    except Exception:
        logger.exception("[schema] Failed to ensure multi-industry schema")


def ensure_all_schema() -> None:
    """
    Schema changes live in database/*.sql — not hardcoded ALTER strings here.

    PostgreSQL (voice_crm): apply database/database.sql (single file).
    SQLite / legacy: fall back to older ensure_* helpers for local tests only.
    """
    url = str(engine.url)
    if url.startswith("postgresql"):
        try:
            from app.core.sql_runner import apply_crm_sql_files

            apply_crm_sql_files(engine)
        except Exception:
            logger.exception("[schema] Failed applying database/database.sql — falling back to legacy helpers")

    ensure_auth_schema()
    ensure_integrations_schema()
    ensure_admin_users_schema()
    ensure_projects_schema()
    ensure_retry_schema()
    ensure_enquiries_schema()
    ensure_voice_call_schema()
    ensure_business_profile_schema()
    ensure_api_keys_and_lead_intake_schema()
    ensure_multilingual_schema()
    ensure_multi_industry_schema()
    try:
        from app.models.models import DeletedCallUsage, PasswordResetToken, UserSession

        DeletedCallUsage.__table__.create(bind=engine, checkfirst=True)
        UserSession.__table__.create(bind=engine, checkfirst=True)
        PasswordResetToken.__table__.create(bind=engine, checkfirst=True)
    except Exception:
        logger.exception("[schema] Failed to ensure deleted_call_usages / security tables")

    try:
        insp = inspect(engine)
        if "audit_logs" in insp.get_table_names():
            existing_audit = {c["name"] for c in insp.get_columns("audit_logs")}
            with engine.begin() as conn:
                for col, ddl in _AUDIT_LOG_COLUMNS.items():
                    if col not in existing_audit:
                        conn.execute(text(_normalize_ddl(ddl)))
                        logger.info("[schema] Added audit_logs.%s", col)
    except Exception:
        logger.exception("[schema] Failed to ensure audit_logs columns")
