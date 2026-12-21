"""Authentication security: Argon2id/PBKDF2 hashing, short-lived JWTs, refresh rotation, and TOTP MFA."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import string
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from app.core.config import settings

_ARGON2 = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)
_PBKDF2_ITERATIONS = 600_000
_OTP_ALPHABET = string.ascii_letters + string.digits


def generate_one_time_password(length: int = 12) -> str:
    """Generate a readable one-time password for onboarding emails."""
    chars = [
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.digits),
        secrets.choice("!@#$%^&*"),
    ]
    chars.extend(secrets.choice(_OTP_ALPHABET) for _ in range(max(0, length - 4)))
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def hash_password(password: str) -> str:
    """Hash password using Argon2id (L-01 OWASP ASVS Level 2)."""
    return _ARGON2.hash(password)


def verify_password(password: str, password_hash: Optional[str]) -> bool:
    """Verify Argon2id or legacy pbkdf2_sha256 password hashes."""
    if not password_hash or not password:
        return False
    if password_hash.startswith("$argon2"):
        try:
            return bool(_ARGON2.verify(password_hash, password))
        except (VerifyMismatchError, VerificationError, ValueError):
            return False
    try:
        algo, iterations_s, salt, expected = password_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iterations_s)
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        ).hex()
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


def needs_password_rehash(password_hash: Optional[str]) -> bool:
    """Return True for legacy PBKDF2 hashes or outdated Argon2id parameters so login upgrades seamlessly."""
    if not password_hash:
        return False
    if password_hash.startswith("$argon2"):
        try:
            return bool(_ARGON2.check_needs_rehash(password_hash))
        except Exception:
            return False
    return password_hash.startswith("pbkdf2_sha256$")


def hash_opaque_token(raw_token: str) -> str:
    """Domain-separated SHA-256 digest for refresh tokens & password reset tokens."""
    return hashlib.sha256((raw_token or "").encode("utf-8")).hexdigest()


def _fernet_instance() -> Fernet:
    key_material = hashlib.sha256(f"crm-mfa-key:{settings.SECRET_KEY}".encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(key_material))


def encrypt_mfa_secret(secret: str) -> str:
    return _fernet_instance().encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_mfa_secret(encrypted: Optional[str]) -> Optional[str]:
    if not encrypted:
        return None
    try:
        return _fernet_instance().decrypt(encrypted.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return None


def generate_totp_secret() -> str:
    return pyotp.random_base32()


def build_totp_uri(secret: str, email: str, issuer: str = "Rotatee VoiceCRM") -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=issuer)


def verify_totp_code(secret: str, code: str) -> bool:
    cleaned = "".join(ch for ch in (code or "").strip() if ch.isdigit())
    if len(cleaned) != 6:
        return False
    return bool(pyotp.TOTP(secret).verify(cleaned, valid_window=1))


def generate_recovery_codes(count: int = 8) -> Tuple[List[str], List[str]]:
    """Return (plain_codes, hashed_codes) using HMAC-SHA256."""
    plain: List[str] = []
    hashed: List[str] = []
    for _ in range(count):
        raw = f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}"
        plain.append(raw)
        hashed.append(hash_opaque_token(raw.replace("-", "")))
    return plain, hashed


def verify_and_consume_recovery_code(subject_obj: Any, code: str) -> bool:
    hashes = list(getattr(subject_obj, "mfa_recovery_hashes", None) or [])
    if not hashes:
        return False
    candidate = hash_opaque_token((code or "").strip().upper().replace("-", ""))
    for idx, stored in enumerate(hashes):
        if hmac.compare_digest(str(stored), candidate):
            hashes.pop(idx)
            subject_obj.mfa_recovery_hashes = hashes
            return True
    return False


def create_access_token(
    *,
    user_id: str,
    email: str,
    organization_id: str,
    role: str,
    must_change_password: bool,
    token_version: int = 1,
    session_id: Optional[str] = None,
    expires_minutes: Optional[int] = None,
) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload: Dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "organization_id": organization_id,
        "role": role,
        "must_change_password": must_change_password,
        "jti": str(uuid.uuid4()),
        "tv": int(token_version or 1),
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "type": "access",
    }
    if session_id:
        payload["sid"] = session_id
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


def create_admin_access_token(
    *,
    admin_id: str,
    email: str,
    role: str,
    token_version: int = 1,
    session_id: Optional[str] = None,
    expires_minutes: Optional[int] = None,
) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload: Dict[str, Any] = {
        "sub": admin_id,
        "email": email,
        "role": role,
        "jti": str(uuid.uuid4()),
        "tv": int(token_version or 1),
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "type": "admin_access",
    }
    if session_id:
        payload["sid"] = session_id
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


def create_mfa_challenge_token(*, subject_type: str, subject_id: str, email: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=5)
    return jwt.encode(
        {
            "sub": subject_id,
            "subject_type": subject_type,
            "email": email,
            "jti": str(uuid.uuid4()),
            "exp": expire,
            "iat": datetime.now(timezone.utc),
            "type": "mfa_challenge",
        },
        settings.SECRET_KEY,
        algorithm="HS256",
    )


def decode_access_token(token: str) -> Dict[str, Any]:
    return jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])


def create_refresh_session(
    db: Session,
    *,
    subject_type: str,
    subject_id: str,
    organization_id: Optional[str],
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    family_id: Optional[str] = None,
) -> Tuple[str, str]:
    """Create a persistent refresh session row returning (session_id, raw_refresh_token)."""
    from app.models.models import UserSession

    sid = str(uuid.uuid4())
    raw_refresh = secrets.token_urlsafe(48)
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=max(60, int(getattr(settings, "REFRESH_TOKEN_EXPIRE_MINUTES", 10080))))
    sess = UserSession(
        id=sid,
        subject_type=subject_type,
        subject_id=subject_id,
        organization_id=organization_id,
        family_id=family_id or str(uuid.uuid4()),
        refresh_token_hash=hash_opaque_token(raw_refresh),
        expires_at=exp,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.add(sess)
    return sid, raw_refresh


def rotate_refresh_session(
    db: Session,
    raw_refresh_token: str,
    *,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> Optional[Tuple[Any, str, str]]:
    """Validate & rotate a refresh token. Replaying an already-rotated token revokes the entire session family."""
    from app.models.models import UserSession

    if not raw_refresh_token:
        return None
    tok_hash = hash_opaque_token(raw_refresh_token)
    existing = db.query(UserSession).filter(UserSession.refresh_token_hash == tok_hash).first()
    if not existing:
        return None

    now = datetime.now(timezone.utc)
    if existing.revoked_at is not None or existing.replaced_by_id is not None:
        # Refresh token replay detected: revoke all sessions in this family immediately
        db.query(UserSession).filter(
            UserSession.family_id == existing.family_id,
            UserSession.revoked_at.is_(None),
        ).update({"revoked_at": now}, synchronize_session=False)
        db.commit()
        return None

    exp = existing.expires_at
    if exp is not None:
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= now:
            existing.revoked_at = now
            db.commit()
            return None

    new_sid, new_raw_refresh = create_refresh_session(
        db,
        subject_type=existing.subject_type,
        subject_id=existing.subject_id,
        organization_id=existing.organization_id,
        ip_address=ip_address,
        user_agent=user_agent,
        family_id=existing.family_id,
    )
    existing.revoked_at = now
    existing.replaced_by_id = new_sid
    return existing, new_sid, new_raw_refresh


def revoke_subject_sessions(
    db: Session,
    *,
    subject_type: str,
    subject_id: str,
    session_id: Optional[str] = None,
    bump_token_version: bool = True,
) -> None:
    """Revoke single session or all sessions for a User/AdminUser, optionally bumping token_version."""
    from app.api.websocket import notify_ws_revocation
    from app.models.models import AdminUser, User, UserSession

    now = datetime.now(timezone.utc)
    q = db.query(UserSession).filter(
        UserSession.subject_type == subject_type,
        UserSession.subject_id == subject_id,
        UserSession.revoked_at.is_(None),
    )
    if session_id:
        q = q.filter(UserSession.id == session_id)
    q.update({"revoked_at": now}, synchronize_session=False)

    if bump_token_version:
        model = AdminUser if subject_type == "ADMIN" else User
        row = db.query(model).filter(model.id == subject_id).first()
        if row is not None:
            row.token_version = int(getattr(row, "token_version", 1) or 1) + 1

    notify_ws_revocation(subject_id=subject_id, reason="Session revoked")
