"""Ensure platform admin accounts have usable password hashes (non-destructive for other admins)."""
from __future__ import annotations

import logging
import os

from app.core.database import SessionLocal
from app.models.models import AdminUser
from app.services.auth_service import hash_password

logger = logging.getLogger(__name__)

# Primary super-admin — override with env in production if needed.
_PRIMARY_ADMIN_ID = "adm_harsha"
_PRIMARY_ADMIN_EMAIL = os.getenv(
    "ADMIN_BOOTSTRAP_EMAIL", "kondasaniharshavardhan@gmail.com"
).strip().lower()
_PRIMARY_ADMIN_PASSWORD = os.getenv("ADMIN_BOOTSTRAP_PASSWORD", "Harsha@3283")
_PRIMARY_ADMIN_NAME = os.getenv("ADMIN_BOOTSTRAP_NAME", "Harsha Vardhan")


def ensure_admin_passwords() -> None:
    db = SessionLocal()
    try:
        primary = db.query(AdminUser).filter(AdminUser.id == _PRIMARY_ADMIN_ID).first()
        if not primary:
            primary = (
                db.query(AdminUser)
                .filter(AdminUser.email.ilike("harsha@karnipuna.com"))
                .first()
            )
        if not primary:
            primary = (
                db.query(AdminUser)
                .filter(AdminUser.email.ilike(_PRIMARY_ADMIN_EMAIL))
                .first()
            )

        if not primary:
            primary = AdminUser(
                id=_PRIMARY_ADMIN_ID,
                name=_PRIMARY_ADMIN_NAME,
                email=_PRIMARY_ADMIN_EMAIL,
                password_hash=hash_password(_PRIMARY_ADMIN_PASSWORD),
                role="SUPER_ADMIN",
                status="ACTIVE",
            )
            db.add(primary)
            db.commit()
            logger.info("[admin] Created bootstrap admin %s", _PRIMARY_ADMIN_EMAIL)
            return

        changed = False
        if (primary.email or "").lower() != _PRIMARY_ADMIN_EMAIL:
            primary.email = _PRIMARY_ADMIN_EMAIL
            changed = True
        if (primary.name or "") != _PRIMARY_ADMIN_NAME:
            primary.name = _PRIMARY_ADMIN_NAME
            changed = True
        if (primary.status or "").upper() != "ACTIVE":
            primary.status = "ACTIVE"
            changed = True
        # Always align primary admin password to bootstrap credential when set
        primary.password_hash = hash_password(_PRIMARY_ADMIN_PASSWORD)
        changed = True
        if primary.role != "SUPER_ADMIN":
            primary.role = "SUPER_ADMIN"
            changed = True

        # Any other admins with empty password hashes get a usable hash (same bootstrap pwd)
        for admin in db.query(AdminUser).all():
            if admin.id == primary.id:
                continue
            if not admin.password_hash:
                admin.password_hash = hash_password(_PRIMARY_ADMIN_PASSWORD)
                changed = True

        if changed:
            db.commit()
            logger.info("[admin] Synced primary admin credentials for %s", _PRIMARY_ADMIN_EMAIL)
    except Exception:
        logger.exception("[admin] Failed to ensure admin passwords")
        db.rollback()
    finally:
        db.close()
