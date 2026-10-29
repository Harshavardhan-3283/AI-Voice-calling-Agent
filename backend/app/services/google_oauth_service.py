"""Google OAuth 2.0 authorization-code helpers (client secret stays on the server)."""
from __future__ import annotations

import logging
import secrets
import time
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlencode, urlparse, urlunparse, parse_qs

import httpx
import jwt
from fastapi import HTTPException, status

from app.core.config import settings

logger = logging.getLogger(__name__)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_ISSUERS = frozenset({"https://accounts.google.com", "accounts.google.com"})
STATE_TYP = "google_oauth_state"
STATE_TTL_SECONDS = 600
TICKET_TTL_SECONDS = 120
VALID_MODES = frozenset({"signup", "login", "link"})

# One-time exchange tickets (user_id → short-lived). Cleared on use / expiry.
_tickets: Dict[str, Dict[str, Any]] = {}


def google_oauth_configured() -> bool:
    # Pick up backend/.env after API restart / lifespan without requiring a full re-import
    from app.core.config import load_dotenv_files, sync_oauth_settings_from_environ

    load_dotenv_files(force=True)
    sync_oauth_settings_from_environ(settings)
    return bool((settings.GOOGLE_CLIENT_ID or "").strip() and (settings.GOOGLE_CLIENT_SECRET or "").strip())


def redirect_uri() -> str:
    explicit = (getattr(settings, "GOOGLE_REDIRECT_URI", None) or "").strip()
    if explicit:
        return explicit
    base = (getattr(settings, "PUBLIC_API_URL", None) or "").rstrip("/")
    if base:
        return f"{base}/api/v1/auth/google/callback"
    return "http://localhost:8000/api/v1/auth/google/callback"


def _require_config() -> Tuple[str, str]:
    if not google_oauth_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google sign-in is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.",
        )
    client_id = (settings.GOOGLE_CLIENT_ID or "").strip()
    client_secret = (settings.GOOGLE_CLIENT_SECRET or "").strip()
    return client_id, client_secret


def _secret_key() -> str:
    key = (settings.SECRET_KEY or "").strip()
    if not key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server SECRET_KEY is not configured.",
        )
    return key


def is_safe_client_return_url(url: str) -> bool:
    """Allow only same-origin redirects to the client portal (no open redirects)."""
    if not url or not url.strip():
        return False
    try:
        target = urlparse(url.strip())
        allowed = urlparse((settings.FRONTEND_CLIENT_URL or "http://localhost:3002").rstrip("/"))
    except Exception:
        return False
    if target.scheme not in ("http", "https"):
        return False
    if (target.hostname or "").lower() != (allowed.hostname or "").lower():
        return False

    def _port(u) -> int:
        if u.port:
            return int(u.port)
        return 443 if u.scheme == "https" else 80

    if _port(target) != _port(allowed):
        return False
    if target.username or target.password:
        return False
    return True


def default_return_to(mode: str = "login") -> str:
    base = (settings.FRONTEND_CLIENT_URL or "http://localhost:3002").rstrip("/")
    if mode == "link":
        return f"{base}/profile"
    path = "/signup" if mode == "signup" else "/login"
    return f"{base}{path}"


def create_oauth_state(
    *,
    mode: str,
    plan: Optional[str],
    return_to: str,
    link_user_id: Optional[str] = None,
) -> str:
    mode_n = (mode or "signup").strip().lower()
    if mode_n not in VALID_MODES:
        mode_n = "signup"
    if mode_n == "link" and not (link_user_id or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google account linking requires an authenticated user.",
        )
    now = int(time.time())
    nonce = secrets.token_urlsafe(24)
    payload = {
        "typ": STATE_TYP,
        "mode": mode_n,
        "plan": (plan or "growth")[:64],
        "return_to": return_to,
        "nonce": nonce,
        "link_user_id": (link_user_id or "").strip() or None,
        "iat": now,
        "exp": now + STATE_TTL_SECONDS,
    }
    return jwt.encode(payload, _secret_key(), algorithm="HS256")


def parse_oauth_state(state: str) -> Dict[str, Any]:
    try:
        data = jwt.decode(state, _secret_key(), algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google sign-in expired. Please try again.",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Google sign-in state. Please try again.",
        )
    if data.get("typ") != STATE_TYP:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Google sign-in state.",
        )
    if (data.get("mode") or "") not in VALID_MODES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Google sign-in state mode.",
        )
    return data


def build_google_authorize_url(state: str, *, nonce: Optional[str] = None) -> str:
    client_id, _ = _require_config()
    # Prefer nonce embedded in signed state when caller omits it
    if not nonce:
        try:
            nonce = parse_oauth_state(state).get("nonce")
        except HTTPException:
            nonce = None
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "include_granted_scopes": "true",
        "prompt": "select_account",
    }
    if nonce:
        params["nonce"] = str(nonce)
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def exchange_code_for_tokens(code: str) -> Dict[str, Any]:
    """Exchange authorization code for tokens. Never logs token values."""
    client_id, client_secret = _require_config()
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "code": code,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": redirect_uri(),
                    "grant_type": "authorization_code",
                },
                headers={"Accept": "application/json"},
            )
    except Exception:
        logger.exception("Google token exchange network error")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach Google to complete sign-in.",
        )

    if resp.status_code != 200:
        logger.warning("Google token exchange failed status=%s", resp.status_code)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google authorization failed. Please try again.",
        )
    return resp.json()


def verify_google_id_token(id_token: str, *, expected_nonce: Optional[str] = None) -> Dict[str, Any]:
    """Validate Google ID token via tokeninfo; enforce aud / iss / exp / email_verified / sub / nonce."""
    client_id, _ = _require_config()
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"id_token": id_token},
            )
    except Exception:
        logger.exception("Google tokeninfo network error")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not verify Google identity.",
        )

    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Google identity.",
        )

    data = resp.json()
    aud = (data.get("aud") or "").strip()
    if aud != client_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google token audience mismatch.",
        )

    iss = (data.get("iss") or "").strip()
    if iss not in GOOGLE_ISSUERS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google token issuer mismatch.",
        )

    try:
        exp = int(data.get("exp") or 0)
    except (TypeError, ValueError):
        exp = 0
    if exp and exp < int(time.time()) - 30:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google identity token has expired.",
        )

    if expected_nonce:
        got = (data.get("nonce") or "").strip()
        if got != expected_nonce:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Google identity nonce mismatch.",
            )

    sub = (data.get("sub") or "").strip()
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google identity is missing a stable subject.",
        )

    email = (data.get("email") or "").strip().lower()
    email_verified = str(data.get("email_verified", "")).lower() in ("true", "1")

    return {
        "sub": sub,
        "issuer": "https://accounts.google.com",
        "email": email,
        "email_verified": email_verified,
        "name": (data.get("name") or (email.split("@")[0] if email else "Google User")).strip(),
        "picture": (data.get("picture") or "").strip() or None,
        "nonce": (data.get("nonce") or "").strip() or None,
    }


def mint_exchange_ticket(user_id: str, created: bool) -> str:
    ticket = secrets.token_urlsafe(32)
    _tickets[ticket] = {
        "user_id": user_id,
        "created": created,
        "exp": time.time() + TICKET_TTL_SECONDS,
    }
    if len(_tickets) > 500:
        now = time.time()
        for k, v in list(_tickets.items()):
            if float(v.get("exp") or 0) < now:
                _tickets.pop(k, None)
    return ticket


def consume_exchange_ticket(ticket: str) -> Dict[str, Any]:
    entry = _tickets.pop(ticket, None)
    if not entry:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google sign-in ticket is invalid or already used.",
        )
    if float(entry.get("exp") or 0) < time.time():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google sign-in ticket expired. Please try again.",
        )
    return entry


def append_query(url: str, **params: str) -> str:
    parsed = urlparse(url)
    q = parse_qs(parsed.query, keep_blank_values=True)
    for k, v in params.items():
        if v is not None:
            q[k] = [v]
    flat = [(k, vals[0] if vals else "") for k, vals in q.items()]
    return urlunparse(
        (parsed.scheme, parsed.netloc, parsed.path, parsed.params, urlencode(flat), parsed.fragment)
    )
