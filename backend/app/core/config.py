import hashlib
import logging
import os
import secrets
from pathlib import Path
from typing import Any, List, Optional
from pydantic import BaseModel

_logger = logging.getLogger(__name__)
_DEV_RANDOM_SECRET = secrets.token_urlsafe(48)

# Paths: config.py lives at backend/app/core/config.py → backend/.env and repo-root/.env
_REPO_ROOT_ENV = Path(__file__).resolve().parent.parent.parent.parent / ".env"
_BACKEND_ENV = Path(__file__).resolve().parent.parent.parent / ".env"
_PROCESS_ENV_KEYS: set[str] = set(os.environ.keys())
_file_sourced_keys: set[str] = set()
_env_files_loaded = False


def _apply_env_file(env_path: Path, *, override_prior_file: bool) -> None:
    if not env_path.exists():
        return
    try:
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if not key or key in _PROCESS_ENV_KEYS:
                    continue
                if key in os.environ and not (
                    override_prior_file and key in _file_sourced_keys
                ):
                    continue
                os.environ[key] = val
                _file_sourced_keys.add(key)
    except Exception:
        _logger.exception("[config] Failed reading env file %s", env_path)


def load_dotenv_files(*, force: bool = False) -> None:
    """Load repo-root .env then backend/.env (backend wins for file-sourced keys).

    Real process/environment variables always win. Safe to call again on startup so
    local .env edits are visible after an API restart without relying on import order.
    """
    global _env_files_loaded, _PROCESS_ENV_KEYS
    if _env_files_loaded and not force:
        return
    # Snapshot process keys only on first load so force-reload can refresh file values
    if not _env_files_loaded:
        _PROCESS_ENV_KEYS = set(os.environ.keys())
    else:
        # Drop prior file-sourced values so backend/.env can be re-applied cleanly
        for key in list(_file_sourced_keys):
            if key not in _PROCESS_ENV_KEYS:
                os.environ.pop(key, None)
        _file_sourced_keys.clear()
    # Also accept cwd/.env when the process is started from backend/
    cwd_env = Path.cwd() / ".env"
    for env_path, override in (
        (_REPO_ROOT_ENV, False),
        (_BACKEND_ENV, True),
        (cwd_env, True),
    ):
        _apply_env_file(env_path, override_prior_file=override)
    _env_files_loaded = True


load_dotenv_files()
# sha256 of credentials that were once hardcoded defaults in this repository; never accept them.
LEAKED_DEFAULT_SHA256 = {
    "54e75a447cc610dc9aa4b0cfe2166218118f3b683bc7cee26539a98093a557ec",  # former SECRET_KEY default
}


def is_leaked_default(value: str) -> bool:
    return hashlib.sha256((value or "").encode("utf-8")).hexdigest() in LEAKED_DEFAULT_SHA256


class Settings(BaseModel):
    PROJECT_NAME: str = "AI Voice Calling Agent CRM Portal"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    
    # Primary CRM database — PostgreSQL (local or hosted). SQLite only as explicit override.
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/voice_crm",
    )
    
    # Redis configuration for pub/sub & websocket scaling (in-memory fallback when not connected)
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    
    # Secret Key for JWT and authenticated signed recording tokens
    # No default: production refuses to start without it (check_startup_settings);
    # development gets a random per-process key (logins reset on restart) with a warning.
    SECRET_KEY: str = os.getenv("SECRET_KEY") or (
        _DEV_RANDOM_SECRET
        if (os.getenv("ENVIRONMENT") or os.getenv("APP_ENV") or "development").strip().lower() == "development"
        else ""
    )
    APP_ENV: str = (os.getenv("ENVIRONMENT") or os.getenv("APP_ENV") or "development").strip().lower()
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30") or "30")
    REFRESH_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("REFRESH_TOKEN_EXPIRE_MINUTES", str(60 * 24 * 7)) or str(60 * 24 * 7))
    COOKIE_SECURE: bool = os.getenv("COOKIE_SECURE", "").lower() in ("true", "1", "yes") or (
        (os.getenv("ENVIRONMENT") or os.getenv("APP_ENV") or "development").strip().lower() == "production"
    )
    AUTH_ENUMERATION_STRICT: bool = os.getenv("AUTH_ENUMERATION_STRICT", "true").lower() in ("true", "1", "yes")
    LOGIN_MAX_ATTEMPTS: int = int(os.getenv("LOGIN_MAX_ATTEMPTS", "5") or "5")
    LOGIN_LOCKOUT_SECONDS: int = int(os.getenv("LOGIN_LOCKOUT_SECONDS", "900") or "900")
    LOGIN_IP_RATE_PER_MIN: int = int(os.getenv("LOGIN_IP_RATE_PER_MIN", "20") or "20")
    MFA_ENFORCE_ADMIN: bool = os.getenv("MFA_ENFORCE_ADMIN", "false").lower() in ("true", "1", "yes")
    REDIS_URL: str = (os.getenv("REDIS_URL") or "").strip()
    RETENTION_RECORDING_DAYS: int = int(os.getenv("RETENTION_RECORDING_DAYS", "90") or "90")
    RETENTION_TRANSCRIPT_DAYS: int = int(os.getenv("RETENTION_TRANSCRIPT_DAYS", "180") or "180")
    # Client CRM portal (local default :3002; Voice API uses :3000)
    FRONTEND_CLIENT_URL: str = os.getenv("FRONTEND_CLIENT_URL", "http://localhost:3002")
    FRONTEND_ADMIN_URL: str = os.getenv("FRONTEND_ADMIN_URL", "http://localhost:3001")
    # Google OAuth 2.0 (authorization code). Client secret never leaves the backend.
    GOOGLE_CLIENT_ID: str = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    GOOGLE_CLIENT_SECRET: str = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    # Must match an Authorized redirect URI in Google Cloud Console
    GOOGLE_REDIRECT_URI: str = (os.getenv("GOOGLE_REDIRECT_URI") or "").strip()
    # Public base URL of this API (used to derive redirect URI when GOOGLE_REDIRECT_URI unset)
    PUBLIC_API_URL: str = (os.getenv("PUBLIC_API_URL") or "").rstrip("/")


    # Comma-separated extra origins; empty uses client+admin defaults only
    CORS_ORIGINS: str = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://localhost:3001,http://localhost:3002,http://localhost:5000,"
        "http://127.0.0.1:3000,http://127.0.0.1:3001,http://127.0.0.1:3002,http://127.0.0.1:5000",
    )
    # Telugu voice platform (real calls). When both are set, "Call now" and the agent settings go to
    # the voice platform's CRM API (/crm/v1) instead of the built-in simulator.
    VOICE_PLATFORM_URL: str = (os.getenv("VOICE_PLATFORM_URL") or "").rstrip("/")
    VOICE_PLATFORM_TOKEN: str = os.getenv("VOICE_PLATFORM_TOKEN", "")
    # Service-to-service instant-call integration.  This is deliberately separate
    # from the legacy /crm/v1 integration above, so existing simulator behaviour
    # remains unchanged until a CRM owner explicitly enables it.
    VOICE_PLATFORM_ENABLED: bool = os.getenv("VOICE_PLATFORM_ENABLED", "false").lower() in (
        "true", "1", "yes"
    )
    VOICE_API_URL: str = (os.getenv("VOICE_API_URL") or "").rstrip("/")
    VOICE_SERVICE_KEY: str = os.getenv("VOICE_SERVICE_KEY", "")
    VOICE_WEBHOOK_SECRET: str = (os.getenv("VOICE_WEBHOOK_SECRET") or "").strip()
    VOICE_ORG_ID: str = os.getenv("VOICE_ORG_ID", "")
    VOICE_TIMEOUT_SECONDS: float = float(os.getenv("VOICE_TIMEOUT_SECONDS", "8") or "8")
    # Background outbound call queue worker
    CALL_QUEUE_WORKER_ENABLED: bool = os.getenv("CALL_QUEUE_WORKER_ENABLED", "true").lower() in (
        "true",
        "1",
        "yes",
    )
    SQLITE_BACKUP_DIR: str = os.getenv("SQLITE_BACKUP_DIR", "./backups")

    # Email — onboarding credentials (SMTP preferred e.g. Office 365, Resend API fallback)
    RESEND_API_KEY: str = os.getenv("RESEND_API_KEY", "")
    RESEND_FROM: str = os.getenv("RESEND_FROM", "Agent CRM <onboarding@resend.dev>")
    SMTP_HOST: str = os.getenv("SMTP_HOST", "")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587") or "587")
    SMTP_USER: str = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD") or os.getenv("SMTP_PASS", "")
    SMTP_FROM: str = os.getenv("SMTP_FROM", "")
    SMTP_USE_TLS: bool = os.getenv("SMTP_USE_TLS", "true").lower() in ("true", "1", "yes")
    SUPPORT_EMAIL: str = os.getenv("SUPPORT_EMAIL", "support@karncy.com")
    AUTH_DEV_EXPOSE_OTP: bool = os.getenv("AUTH_DEV_EXPOSE_OTP", "false").lower() in ("true", "1", "yes")
    # When true, skips outbound mail; credentials remain viewable in local email_outbox and UI
    SKIP_ONBOARDING_EMAIL: bool = os.getenv("SKIP_ONBOARDING_EMAIL", "false").lower() in ("true", "1", "yes")
    
    # Organization defaults — empty; never bind portals to a hardcoded mock tenant
    DEFAULT_ORG_ID: str = os.getenv("DEFAULT_ORG_ID", "")
    DEFAULT_ORG_NAME: str = os.getenv("DEFAULT_ORG_NAME", "")
    
    # Storage configuration for recordings
    RECORDING_STORAGE_TYPE: str = os.getenv("RECORDING_STORAGE_TYPE", "simulated_s3")
    RECORDING_BASE_URL: str = "/api/v1/storage/recordings"
    RECORDING_ALLOWED_HOSTS: str = (os.getenv("RECORDING_ALLOWED_HOSTS") or "").strip()

    # Edge HTTP limits
    MAX_REQUEST_BODY_BYTES: int = int(os.getenv("MAX_REQUEST_BODY_BYTES", str(2 * 1024 * 1024)) or str(2 * 1024 * 1024))
    GLOBAL_RATE_LIMIT_PER_MIN: int = int(os.getenv("GLOBAL_RATE_LIMIT_PER_MIN", "300") or "300")
    
    # Firebase unused — PostgreSQL is the CRM system of record
    FIREBASE_PROJECT_ID: str = os.getenv("FIREBASE_PROJECT_ID", "")
    FIREBASE_CREDENTIALS_PATH: str = os.getenv("FIREBASE_CREDENTIALS_PATH", "")
    FIREBASE_STORAGE_BUCKET: str = os.getenv("FIREBASE_STORAGE_BUCKET", "")
    USE_FIREBASE_DB: bool = os.getenv("USE_FIREBASE_DB", "false").lower() in ("true", "1", "yes")

    # Plivo Telephony configuration
    PLIVO_AUTH_ID: str = os.getenv("PLIVO_AUTH_ID", "")
    PLIVO_AUTH_TOKEN: str = os.getenv("PLIVO_AUTH_TOKEN", "")
    PLIVO_PHONE_NUMBER: str = os.getenv("PLIVO_PHONE_NUMBER", "")
    TELEPHONY_WEBHOOK_SECRET: str = os.getenv("TELEPHONY_WEBHOOK_SECRET", "")

    # Sarvam AI Telugu Speech & Language configuration
    SARVAM_API_KEY: str = os.getenv("SARVAM_API_KEY", "")
    SARVAM_TTS_MODEL: str = os.getenv("SARVAM_TTS_MODEL", "bulbul:v2")
    SARVAM_STT_MODEL: str = os.getenv("SARVAM_STT_MODEL", "saaras:v2")
    SARVAM_DEFAULT_VOICE: str = os.getenv("SARVAM_DEFAULT_VOICE", "pavithra")

    # LiveKit Realtime Media configuration
    LIVEKIT_URL: str = os.getenv("LIVEKIT_URL", "")
    LIVEKIT_API_KEY: str = os.getenv("LIVEKIT_API_KEY", "")
    LIVEKIT_API_SECRET: str = os.getenv("LIVEKIT_API_SECRET", "")

    # WhatsApp Cloud API (platform credentials for post-call follow-ups)
    WHATSAPP_PHONE_NUMBER_ID: str = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
    WHATSAPP_BUSINESS_ACCOUNT_ID: str = os.getenv("WHATSAPP_BUSINESS_ACCOUNT_ID", "")
    WHATSAPP_GRAPH_VERSION: str = os.getenv("WHATSAPP_GRAPH_VERSION", "v25.0")
    WHATSAPP_ACCESS_TOKEN: str = os.getenv("WHATSAPP_ACCESS_TOKEN", "")
    WHATSAPP_APP_SECRET: str = os.getenv("WHATSAPP_APP_SECRET", "")
    WHATSAPP_WEBHOOK_VERIFY_TOKEN: str = (os.getenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN") or "").strip()
    WHATSAPP_TEMPLATE_BROCHURE: str = os.getenv("WHATSAPP_TEMPLATE_BROCHURE", "")
    WHATSAPP_TEMPLATE_LOCATION: str = os.getenv("WHATSAPP_TEMPLATE_LOCATION", "")
    WHATSAPP_TEMPLATE_SITE_VISIT: str = os.getenv("WHATSAPP_TEMPLATE_SITE_VISIT", "")
    WHATSAPP_TEMPLATE_LANGUAGE: str = os.getenv("WHATSAPP_TEMPLATE_LANGUAGE", "en")

    # SMS providers (MSG91 / Twilio)
    SMS_PROVIDER: str = os.getenv("SMS_PROVIDER", "MSG91")
    MSG91_AUTH_KEY: str = os.getenv("MSG91_AUTH_KEY", "")
    MSG91_SENDER_ID: str = os.getenv("MSG91_SENDER_ID", "KARNIP")
    MSG91_DLT_TEMPLATE_ID: str = os.getenv("MSG91_DLT_TEMPLATE_ID", "")
    MSG91_WEBHOOK_SECRET: str = (os.getenv("MSG91_WEBHOOK_SECRET") or "").strip()
    TWILIO_ACCOUNT_SID: str = os.getenv("TWILIO_ACCOUNT_SID", "")
    TWILIO_AUTH_TOKEN: str = os.getenv("TWILIO_AUTH_TOKEN", "")
    TWILIO_FROM_NUMBER: str = os.getenv("TWILIO_FROM_NUMBER", "")

settings = Settings()


def sync_oauth_settings_from_environ(s: "Settings" = settings) -> None:
    """Re-read Google OAuth & voice webhook vars from the environment into the live Settings object."""
    s.GOOGLE_CLIENT_ID = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    s.GOOGLE_CLIENT_SECRET = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    s.GOOGLE_REDIRECT_URI = (os.getenv("GOOGLE_REDIRECT_URI") or "").strip()
    s.PUBLIC_API_URL = (os.getenv("PUBLIC_API_URL") or "").rstrip("/")
    s.VOICE_WEBHOOK_SECRET = (os.getenv("VOICE_WEBHOOK_SECRET") or "").strip()
    if os.getenv("VOICE_SERVICE_KEY") is not None:
        s.VOICE_SERVICE_KEY = os.getenv("VOICE_SERVICE_KEY", "")


def log_oauth_config_status(s: "Settings" = settings) -> None:
    """Startup diagnostic: configured yes/no only — never log secret values."""
    _logger.info(
        "[config] Google OAuth: GOOGLE_CLIENT_ID=%s GOOGLE_CLIENT_SECRET=%s "
        "GOOGLE_REDIRECT_URI=%s PUBLIC_API_URL=%s backend_env=%s",
        "configured" if s.GOOGLE_CLIENT_ID else "missing",
        "configured" if s.GOOGLE_CLIENT_SECRET else "missing",
        "configured" if s.GOOGLE_REDIRECT_URI else "missing",
        "configured" if s.PUBLIC_API_URL else "missing",
        "found" if _BACKEND_ENV.exists() else "missing",
    )


def production_problems(s: "Settings" = settings, env: "os._Environ[str] | dict" = os.environ) -> List[str]:
    """Names of settings that make a production start unsafe (values are never returned)."""
    problems: List[str] = []
    secret_from_env = (env.get("SECRET_KEY") or "").strip()
    if not secret_from_env or len(secret_from_env) < 32 or is_leaked_default(secret_from_env):
        problems.append("SECRET_KEY (set a random value of at least 32 characters)")
    if not (env.get("TELEPHONY_WEBHOOK_SECRET") or "").strip():
        problems.append("TELEPHONY_WEBHOOK_SECRET (webhooks must be signed)")
    if s.AUTH_DEV_EXPOSE_OTP:
        problems.append("AUTH_DEV_EXPOSE_OTP (must be false)")
    admin_pwd = (env.get("ADMIN_BOOTSTRAP_PASSWORD") or "").strip()
    if admin_pwd and (len(admin_pwd) < 12 or is_leaked_default(admin_pwd)):
        problems.append("ADMIN_BOOTSTRAP_PASSWORD (at least 12 characters, not a former default)")
    db_url = (getattr(s, "DATABASE_URL", "") or "").lower()
    if "sslmode=disable" in db_url:
        problems.append("DATABASE_URL (sslmode=disable is forbidden in production)")
    redis_url = (getattr(s, "REDIS_URL", "") or "").strip().lower()
    if redis_url and redis_url.startswith("redis://") and "localhost" not in redis_url and "127.0.0.1" not in redis_url:
        problems.append("REDIS_URL (use rediss:// TLS for non-local Redis in production)")
    return problems


def check_startup_settings(s: "Settings" = settings, env: "Optional[Any]" = None) -> None:
    """Refuses to start outside development with unsafe or missing secrets."""
    # Re-load file env then sync OAuth settings so a restarted API always sees backend/.env
    load_dotenv_files(force=True)
    sync_oauth_settings_from_environ(s)
    log_oauth_config_status(s)

    if env is None:
        env = os.environ
    env_name = (
        env.get("ENVIRONMENT")
        or env.get("APP_ENV")
        or getattr(s, "APP_ENV", "development")
    ).strip().lower()

    if env_name != "development":
        secret_from_env = (env.get("SECRET_KEY") or getattr(s, "SECRET_KEY", "") or "").strip()
        if not secret_from_env or len(secret_from_env) < 32 or is_leaked_default(secret_from_env):
            raise RuntimeError(
                f"Refusing to start in {env_name}: SECRET_KEY is missing, shorter than 32 characters, or a former default secret."
            )
        admin_pwd = (env.get("ADMIN_BOOTSTRAP_PASSWORD") or "").strip()
        if admin_pwd and (len(admin_pwd) < 12 or is_leaked_default(admin_pwd)):
            raise RuntimeError(
                f"Refusing to start in {env_name}: ADMIN_BOOTSTRAP_PASSWORD is too short (min 12 chars) or a former default password."
            )
        if getattr(s, "AUTH_DEV_EXPOSE_OTP", False):
            raise RuntimeError(
                f"Refusing to start in {env_name}: AUTH_DEV_EXPOSE_OTP must be false outside development."
            )
        if env_name == "production":
            problems = production_problems(s, env)
            if problems:
                raise RuntimeError("Refusing to start with APP_ENV=production. Fix: " + "; ".join(problems))
            if getattr(s, "DATABASE_URL", "").startswith("sqlite"):
                _logger.warning("[config] APP_ENV=production with SQLite; use PostgreSQL (DATABASE_URL)")
    else:
        if not (env.get("SECRET_KEY") or "").strip():
            _logger.info("[config] Development mode: Generated a random secret at start (logins reset on restart)")
        if not s.GOOGLE_CLIENT_ID or not s.GOOGLE_CLIENT_SECRET:
            _logger.warning(
                "[config] Google Sign-In disabled until GOOGLE_CLIENT_ID and "
                "GOOGLE_CLIENT_SECRET are set in backend/.env (or the process environment)"
            )
