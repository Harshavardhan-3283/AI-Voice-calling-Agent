"""Create the primary Master admin from environment variables only.

No emails, names, or passwords are hardcoded. If ADMIN_BOOTSTRAP_EMAIL /
ADMIN_BOOTSTRAP_PASSWORD are unset, nothing is created.
"""
from __future__ import annotations

import logging
import os
import re
import uuid

from app.core.database import SessionLocal
from app.models.models import AdminUser
from app.services.auth_service import hash_password, verify_password

logger = logging.getLogger(__name__)


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def primary_admin_email() -> str:
    return _env("ADMIN_BOOTSTRAP_EMAIL").lower()


def resolve_primary_admin_password() -> str:
    return _env("ADMIN_BOOTSTRAP_PASSWORD")


def primary_admin_name() -> str:
    return _env("ADMIN_BOOTSTRAP_NAME") or "Admin"


def primary_admin_id() -> str:
    configured = _env("ADMIN_BOOTSTRAP_ID")
    if configured:
        return configured
    email = primary_admin_email()
    if not email:
        return ""
    slug = re.sub(r"[^a-z0-9]+", "_", email.split("@", 1)[0].lower()).strip("_")
    return f"adm_{slug}"[:64] or f"adm_{uuid.uuid4().hex[:12]}"


def ensure_admin_passwords(*, force_password_sync: bool | None = None) -> bool:
    """Ensure primary admin row exists from .env. Does not overwrite password
    unless force_password_sync is True or ADMIN_BOOTSTRAP_FORCE_SYNC=1.
    """
    from app.core.config import is_leaked_default

    email = primary_admin_email()
    password = resolve_primary_admin_password()
    if not email or not password:
        logger.warning(
            "[admin] ADMIN_BOOTSTRAP_EMAIL and ADMIN_BOOTSTRAP_PASSWORD must both be set in .env"
        )
        return False

    if is_leaked_default(password):
        logger.error("[admin] Bootstrap password rejected (known leaked default)")
        return False

    if force_password_sync is None:
        force_password_sync = _env("ADMIN_BOOTSTRAP_FORCE_SYNC").lower() in (
            "1",
            "true",
            "yes",
        )

    admin_id = primary_admin_id()
    name = primary_admin_name()

    db = SessionLocal()
    try:
        primary = (
            db.query(AdminUser).filter(AdminUser.email.ilike(email)).first()
            or db.query(AdminUser).filter(AdminUser.id == admin_id).first()
        )

        if not primary:
            primary = AdminUser(
                id=admin_id,
                name=name,
                email=email,
                password_hash=hash_password(password),
                role="SUPER_ADMIN",
                status="ACTIVE",
            )
            db.add(primary)
            db.commit()
            logger.info("[admin] Created primary admin %s", email)
            return True

        changed = False
        if (primary.email or "").lower() != email:
            primary.email = email
            changed = True
        if name and (primary.name or "") != name:
            primary.name = name
            changed = True
        if (primary.status or "").upper() != "ACTIVE":
            primary.status = "ACTIVE"
            changed = True
        if primary.role != "SUPER_ADMIN":
            primary.role = "SUPER_ADMIN"
            changed = True

        if force_password_sync or not primary.password_hash:
            primary.password_hash = hash_password(password)
            changed = True
        elif not verify_password(password, primary.password_hash) and force_password_sync:
            primary.password_hash = hash_password(password)
            changed = True

        if changed:
            db.commit()
            logger.info("[admin] Updated primary admin %s", email)
        return True
    except Exception:
        logger.exception("[admin] Failed to ensure admin account")
        db.rollback()
        return False
    finally:
        db.close()
