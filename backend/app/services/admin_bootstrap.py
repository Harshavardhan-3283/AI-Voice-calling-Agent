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
# No default password: without ADMIN_BOOTSTRAP_PASSWORD no admin is created and no password is reset.
_PRIMARY_ADMIN_PASSWORD = os.getenv("ADMIN_BOOTSTRAP_PASSWORD", "").strip()
_PRIMARY_ADMIN_NAME = os.getenv("ADMIN_BOOTSTRAP_NAME", "Harsha Vardhan")


def ensure_admin_passwords() -> None:
    from app.core.config import is_leaked_default

    password = os.getenv("ADMIN_BOOTSTRAP_PASSWORD", "").strip() or _PRIMARY_ADMIN_PASSWORD
    if not password:
        logger.warning("[admin] ADMIN_BOOTSTRAP_PASSWORD not set: admin accounts are not created or reset")
        return
    if is_leaked_default(password):
        logger.error("[admin] ADMIN_BOOTSTRAP_PASSWORD is a former hardcoded default; refusing to use it")
        return
    db = SessionLocal()
    try:
        primary = db.query(AdminUser).filter(AdminUser.id == _PRIMARY_ADMIN_ID).first()
        if not primary:
            primary = (
                db.query(AdminUser)
                .filter(AdminUser.email.ilike("harsha@agent.com"))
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
                password_hash=hash_password(password),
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
        primary.password_hash = hash_password(password)
        changed = True
        if primary.role != "SUPER_ADMIN":
            primary.role = "SUPER_ADMIN"
            changed = True

        # Ensure Phani admin exists as well
        phani_admin = db.query(AdminUser).filter(AdminUser.email.ilike("phaninarni1912@gmail.com")).first()
        if not phani_admin:
            phani_admin = AdminUser(
                id="adm_phani",
                name="Phani Narni",
                email="phaninarni1912@gmail.com",
                password_hash=hash_password(password),
                role="SUPER_ADMIN",
                status="ACTIVE",
            )
            db.add(phani_admin)
            changed = True
        else:
            phani_admin.password_hash = hash_password(password)
            phani_admin.status = "ACTIVE"
            phani_admin.role = "SUPER_ADMIN"
            changed = True

        # Any other admins with empty password hashes get a usable hash (same bootstrap pwd)
        for admin in db.query(AdminUser).all():
            if admin.id in (primary.id, "adm_phani"):
                continue
            if not admin.password_hash:
                admin.password_hash = hash_password(password)
                changed = True

        if changed:
            db.commit()
            logger.info("[admin] Synced bootstrap admin credentials for %s and phaninarni1912@gmail.com", _PRIMARY_ADMIN_EMAIL)
    except Exception:
        logger.exception("[admin] Failed to ensure admin passwords")
        db.rollback()
    finally:
        db.close()
