import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import ApiKey, Organization, Project


def _publishable_fernet() -> Fernet:
    secret = (settings.SECRET_KEY or "fallback-secret-for-hashing").encode("utf-8")
    digest = hashlib.sha256(b"pub-key-vault:" + secret).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_publishable_key(raw_key: str) -> str:
    return _publishable_fernet().encrypt(raw_key.encode("utf-8")).decode("ascii")


def decrypt_publishable_key(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    try:
        return _publishable_fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        return None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def generate_raw_key(key_type: str = "secret") -> str:
    """Generate a high-entropy API key.
    - Secret keys: plk_live_<32 urlsafe chars>
    - Publishable keys: plk_pub_<32 urlsafe chars>
    """
    prefix = "plk_pub_" if key_type == "publishable" else "plk_live_"
    random_part = secrets.token_urlsafe(32)[:32]
    return f"{prefix}{random_part}"


def hash_key(raw_key: str) -> str:
    """Compute HMAC-SHA256 hex digest using server SECRET_KEY."""
    secret = (settings.SECRET_KEY or "fallback-secret-for-hashing").encode("utf-8")
    return hmac.new(secret, raw_key.encode("utf-8"), hashlib.sha256).hexdigest()


def create_api_key(
    db: Session,
    org_id: str,
    name: str,
    key_type: str = "secret",
    allowed_origins: Optional[List[str]] = None,
    scopes: Optional[List[str]] = None,
    created_by: Optional[str] = None,
    project_id: Optional[str] = None,
) -> Tuple[ApiKey, str]:
    """Create a new API key bound to an active project. Returns (ApiKey model, raw_key string).
    Enforces maximum 10 active keys per organization.
    """
    clean_project_id = (project_id or "").strip() or None
    if not clean_project_id:
        raise ValueError("Please select an active project for this API key.")

    project = (
        db.query(Project)
        .filter(Project.id == clean_project_id, Project.organization_id == org_id)
        .first()
    )
    if not project:
        raise ValueError("Selected project not found for this organization.")
    if (project.status or "ACTIVE").upper() != "ACTIVE":
        raise ValueError("API keys can only be created for active projects.")

    active_count = (
        db.query(ApiKey)
        .filter(ApiKey.organization_id == org_id, ApiKey.active.is_(True))
        .count()
    )
    if active_count >= 10:
        raise ValueError("Maximum limit of 10 active API keys per organization reached.")

    raw_key = generate_raw_key(key_type)
    key_prefix = raw_key[:16]
    key_h = hash_key(raw_key)
    final_name = (name or "").strip() or project.name

    record = ApiKey(
        organization_id=org_id,
        project_id=project.id,
        name=final_name[:128],
        key_type=key_type,
        key_prefix=key_prefix,
        key_hash=key_h,
        encrypted_raw_key=encrypt_publishable_key(raw_key) if key_type == "publishable" else None,
        scopes=scopes or ["leads:write"],
        allowed_origins=[o.strip() for o in (allowed_origins or []) if o.strip()],
        active=True,
        created_by=created_by,
        created_at=_now(),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record, raw_key


def _origin_permitted(origin_clean: str, allowed_origins: Optional[List[str]]) -> bool:
    """Empty allowed_origins or '*' permits all origins; supports exact, host[:port], and '*.domain' patterns."""
    normalized = [a.strip().rstrip("/") for a in (allowed_origins or []) if a and a.strip()]
    if not normalized or "*" in normalized:
        return True
    if origin_clean in normalized:
        return True
    origin_host = origin_clean.split("://", 1)[1] if "://" in origin_clean else origin_clean
    for pattern in normalized:
        if "://" not in pattern and not pattern.startswith("*.") and origin_host == pattern:
            return True
        if "*." in pattern:
            scheme_sep = "://"
            if scheme_sep in pattern and scheme_sep in origin_clean:
                p_scheme, p_host = pattern.split(scheme_sep, 1)
                o_scheme, o_host = origin_clean.split(scheme_sep, 1)
                if p_scheme == o_scheme and p_host.startswith("*."):
                    suffix = p_host[1:]  # '.example.com'
                    if o_host.endswith(suffix) and len(o_host) > len(suffix):
                        return True
    return False


def verify_api_key(
    db: Session,
    raw_key: str,
    origin: Optional[str] = None,
) -> Tuple[Optional[ApiKey], Optional[str]]:
    """Verify raw API key.
    Returns (ApiKey, None) on success or (None, error_reason) on failure.
    Constant-time comparison via hmac.compare_digest.
    """
    if not raw_key or len(raw_key) < 16:
        return None, "Invalid API key format"

    clean_key = raw_key.strip()
    prefix = clean_key[:16]
    target_hash = hash_key(clean_key)

    # Find candidates by prefix
    candidates = (
        db.query(ApiKey)
        .filter(ApiKey.key_prefix == prefix, ApiKey.active.is_(True))
        .all()
    )

    matched_key: Optional[ApiKey] = None
    for cand in candidates:
        if hmac.compare_digest(cand.key_hash, target_hash):
            matched_key = cand
            break

    if not matched_key:
        # Check legacy Organization.api_key for backward compatibility
        legacy_org = db.query(Organization).filter(Organization.api_key == clean_key).first()
        if legacy_org:
            # Synthetic publishable/secret key wrapper for legacy org
            legacy_key = ApiKey(
                id=f"legacy_{legacy_org.id}",
                organization_id=legacy_org.id,
                name="Legacy Primary Key",
                key_type="secret",
                key_prefix=clean_key[:16],
                key_hash="",
                scopes=["leads:write"],
                allowed_origins=["*"],
                active=True,
            )
            return legacy_key, None
        return None, "Invalid API key"

    # Check revoked status
    if not matched_key.active or matched_key.revoked_at is not None:
        return None, "API key has been revoked"

    # Check expiration (rotation grace period)
    if matched_key.expires_at is not None:
        if _now() > matched_key.expires_at.replace(tzinfo=timezone.utc if matched_key.expires_at.tzinfo is None else matched_key.expires_at.tzinfo):
            return None, "API key has expired"

    # Enforce security rules based on key type and Origin header
    if origin:
        origin_clean = origin.strip().rstrip("/")
        if matched_key.key_type == "secret":
            return None, "Secret keys must not be used in browsers"
        if matched_key.key_type == "publishable":
            if not _origin_permitted(origin_clean, matched_key.allowed_origins):
                return None, f"Origin '{origin}' not permitted for this publishable key"
    else:
        # No Origin header
        pass

    # Update last_used_at
    try:
        matched_key.last_used_at = _now()
        db.commit()
    except Exception:
        db.rollback()

    return matched_key, None


def rotate_api_key(
    db: Session,
    key_id: str,
    org_id: str,
    created_by: Optional[str] = None,
) -> Tuple[ApiKey, str]:
    """Rotate an existing key:
    - Sets existing key expires_at = now + 24 hours (grace period).
    - Generates and returns a replacement key with the same config.
    """
    old_key = (
        db.query(ApiKey)
        .filter(ApiKey.id == key_id, ApiKey.organization_id == org_id)
        .first()
    )
    if not old_key:
        raise ValueError("API key not found")
    if not old_key.active or old_key.revoked_at is not None:
        raise ValueError("Cannot rotate an inactive or revoked API key")

    active_count = (
        db.query(ApiKey)
        .filter(
            ApiKey.organization_id == org_id,
            ApiKey.active.is_(True),
            ApiKey.revoked_at.is_(None),
        )
        .count()
    )
    if active_count >= 10:
        raise ValueError("Maximum of 10 active API keys per organization. Revoke an unused key before rotating.")

    if not old_key.project_id:
        raise ValueError("Legacy keys without a bound project cannot be rotated. Generate a new project-scoped API key instead.")

    # Grace period: 24 hours (only applied after capacity check passes)
    old_key.expires_at = _now() + timedelta(hours=24)

    # Create new key
    new_key, raw_key = create_api_key(
        db=db,
        org_id=org_id,
        name=f"{old_key.name} (Rotated)",
        key_type=old_key.key_type,
        allowed_origins=old_key.allowed_origins,
        scopes=old_key.scopes,
        created_by=created_by,
        project_id=old_key.project_id,
    )
    return new_key, raw_key


def revoke_api_key(db: Session, key_id: str, org_id: str) -> ApiKey:
    """Revoke an API key immediately."""
    key = (
        db.query(ApiKey)
        .filter(ApiKey.id == key_id, ApiKey.organization_id == org_id)
        .first()
    )
    if not key:
        raise ValueError("API key not found")
    key.active = False
    key.revoked_at = _now()
    db.commit()
    db.refresh(key)
    return key
