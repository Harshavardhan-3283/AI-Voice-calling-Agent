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
_PRIMARY_ADMIN_PASSWORD = os.getenv("ADMIN_HARSHA_PASSWORD", "Harsha@3283").strip()
_PRIMARY_ADMIN_NAME = os.getenv("ADMIN_BOOTSTRAP_NAME", "Harsha Vardhan")

# Secondary platform admin — override via env; no product logic depends on this email.
_PHANI_ADMIN_ID = "adm_phani"
_PHANI_ADMIN_EMAIL = os.getenv("ADMIN_PHANI_EMAIL", "phaninarni1912@gmail.com").strip().lower()
_PHANI_ADMIN_PASSWORD = os.getenv("ADMIN_BOOTSTRAP_PASSWORD", "Phani@1912").strip()
_PHANI_ADMIN_NAME = os.getenv("ADMIN_PHANI_NAME", "Phani Narni")


def ensure_admin_passwords() -> None:
    from app.core.config import is_leaked_default

    harsha_pwd = os.getenv("ADMIN_HARSHA_PASSWORD", "Harsha@3283").strip() or _PRIMARY_ADMIN_PASSWORD
    phani_pwd = os.getenv("ADMIN_BOOTSTRAP_PASSWORD", "Phani@1912").strip() or _PHANI_ADMIN_PASSWORD

    if is_leaked_default(harsha_pwd) or is_leaked_default(phani_pwd):
        logger.error("[admin] One of the admin bootstrap passwords is a former hardcoded default; refusing to use it")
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
                password_hash=hash_password(harsha_pwd),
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
        # Always align primary admin password to Harsha bootstrap credential
        primary.password_hash = hash_password(harsha_pwd)
        changed = True
        if primary.role != "SUPER_ADMIN":
            primary.role = "SUPER_ADMIN"
            changed = True

        # Ensure Phani admin exists as well
        phani_admin = db.query(AdminUser).filter(AdminUser.email.ilike(_PHANI_ADMIN_EMAIL)).first()
        if not phani_admin:
            phani_admin = AdminUser(
                id=_PHANI_ADMIN_ID,
                name=_PHANI_ADMIN_NAME,
                email=_PHANI_ADMIN_EMAIL,
                password_hash=hash_password(phani_pwd),
                role="SUPER_ADMIN",
                status="ACTIVE",
            )
            db.add(phani_admin)
            changed = True
        else:
            phani_admin.password_hash = hash_password(phani_pwd)
            phani_admin.status = "ACTIVE"
            phani_admin.role = "SUPER_ADMIN"
            changed = True

        # Any other admins with empty password hashes get a usable hash
        for admin in db.query(AdminUser).all():
            if admin.id in (primary.id, _PHANI_ADMIN_ID):
                continue
            if not admin.password_hash:
                admin.password_hash = hash_password(harsha_pwd)
                changed = True

        if changed:
            db.commit()
            logger.info("[admin] Synced bootstrap admin credentials for %s and %s", _PRIMARY_ADMIN_EMAIL, _PHANI_ADMIN_EMAIL)
    except Exception:
        logger.exception("[admin] Failed to ensure admin passwords")
        db.rollback()
    finally:
        db.close()

