import hashlib
import logging
import os
import secrets
from pathlib import Path
from typing import List
from pydantic import BaseModel

# Load .env if present (root and backend folders)
for env_path in [
    Path(__file__).resolve().parent.parent.parent.parent / ".env",
    Path(__file__).resolve().parent.parent.parent / ".env",
]:
    if env_path.exists():
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, val = line.split("=", 1)
                        val = val.strip().strip('"').strip("'")
                        if key.strip() not in os.environ:
                            os.environ[key.strip()] = val
        except Exception:
            pass

_logger = logging.getLogger(__name__)
_DEV_RANDOM_SECRET = secrets.token_urlsafe(48)
# sha256 of credentials that were once hardcoded defaults in this repository; never accept them.
LEAKED_DEFAULT_SHA256 = {
    "54e75a447cc610dc9aa4b0cfe2166218118f3b683bc7cee26539a98093a557ec",  # former SECRET_KEY default
    "d35ccb673c03e80376038a9e2b49b2b35519a4cbc206a17c22db2d76731175f1",  # former ADMIN_BOOTSTRAP_PASSWORD default
}


def is_leaked_default(value: str) -> bool:
    return hashlib.sha256((value or "").encode("utf-8")).hexdigest() in LEAKED_DEFAULT_SHA256


class Settings(BaseModel):
    PROJECT_NAME: str = "AI Voice Calling Agent CRM Portal"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    
    # Database configuration - defaults to local SQLite for dev, configurable for PostgreSQL in prod
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./voice_crm.db")
    
    # Redis configuration for pub/sub & websocket scaling (in-memory fallback when not connected)
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    
    # Secret Key for JWT and authenticated signed recording tokens
    # No default: production refuses to start without it (check_startup_settings);
    # development gets a random per-process key (logins reset on restart) with a warning.
    SECRET_KEY: str = os.getenv("SECRET_KEY") or _DEV_RANDOM_SECRET
    APP_ENV: str = (os.getenv("APP_ENV") or "development").strip().lower()
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", str(60 * 24 * 7)))  # 7 days
    FRONTEND_CLIENT_URL: str = os.getenv("FRONTEND_CLIENT_URL", "http://localhost:3000")
    FRONTEND_ADMIN_URL: str = os.getenv("FRONTEND_ADMIN_URL", "http://localhost:3001")
    # Comma-separated extra origins; empty uses client+admin defaults only
    CORS_ORIGINS: str = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://localhost:3001,http://127.0.0.1:3000,http://127.0.0.1:3001",
    )
    # Telugu voice platform (real calls). When both are set, "Call now" and the agent settings go to
    # the voice platform's CRM API (/crm/v1) instead of the built-in simulator.
    VOICE_PLATFORM_URL: str = (os.getenv("VOICE_PLATFORM_URL") or "").rstrip("/")
    VOICE_PLATFORM_TOKEN: str = os.getenv("VOICE_PLATFORM_TOKEN", "")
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
    AUTH_DEV_EXPOSE_OTP: bool = os.getenv("AUTH_DEV_EXPOSE_OTP", "true").lower() in ("true", "1", "yes")
    # When true, skips outbound mail; credentials remain viewable in local email_outbox and UI
    SKIP_ONBOARDING_EMAIL: bool = os.getenv("SKIP_ONBOARDING_EMAIL", "false").lower() in ("true", "1", "yes")
    
    # Organization defaults — empty; never bind portals to a hardcoded mock tenant
    DEFAULT_ORG_ID: str = os.getenv("DEFAULT_ORG_ID", "")
    DEFAULT_ORG_NAME: str = os.getenv("DEFAULT_ORG_NAME", "")
    
    # Storage configuration for recordings
    RECORDING_STORAGE_TYPE: str = os.getenv("RECORDING_STORAGE_TYPE", "simulated_s3")
    RECORDING_BASE_URL: str = "/api/v1/storage/recordings"
    
    # Firebase / Firestore Database configuration (Primary Database)
    FIREBASE_PROJECT_ID: str = os.getenv("FIREBASE_PROJECT_ID", "voice-agent-16078")
    FIREBASE_CREDENTIALS_PATH: str = os.getenv("FIREBASE_CREDENTIALS_PATH", "serviceAccountKey.json")
    FIREBASE_STORAGE_BUCKET: str = os.getenv("FIREBASE_STORAGE_BUCKET", "voice-agent-16078.appspot.com")
    USE_FIREBASE_DB: bool = os.getenv("USE_FIREBASE_DB", "true").lower() in ("true", "1", "yes")

    # Plivo Telephony configuration
    PLIVO_AUTH_ID: str = os.getenv("PLIVO_AUTH_ID", "")
    PLIVO_AUTH_TOKEN: str = os.getenv("PLIVO_AUTH_TOKEN", "")
    PLIVO_PHONE_NUMBER: str = os.getenv("PLIVO_PHONE_NUMBER", "+918045689000")
    # Optional HMAC secret for /webhooks/telephony (X-Telephony-Signature = hex HMAC-SHA256 of body)
    TELEPHONY_WEBHOOK_SECRET: str = os.getenv("TELEPHONY_WEBHOOK_SECRET", "")

    # Sarvam AI Telugu Speech & Language configuration
    SARVAM_API_KEY: str = os.getenv("SARVAM_API_KEY", "")
    SARVAM_TTS_MODEL: str = os.getenv("SARVAM_TTS_MODEL", "bulbul:v2")
    SARVAM_STT_MODEL: str = os.getenv("SARVAM_STT_MODEL", "saaras:v2")
    SARVAM_DEFAULT_VOICE: str = os.getenv("SARVAM_DEFAULT_VOICE", "pavithra")

    # LiveKit Realtime Media configuration
    LIVEKIT_URL: str = os.getenv("LIVEKIT_URL", "wss://livekit.agent.io")
    LIVEKIT_API_KEY: str = os.getenv("LIVEKIT_API_KEY", "devkey")
    LIVEKIT_API_SECRET: str = os.getenv("LIVEKIT_API_SECRET", "secret")

    # WhatsApp Cloud API (platform defaults; clients may override per-tenant)
    WHATSAPP_PHONE_NUMBER_ID: str = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
    WHATSAPP_ACCESS_TOKEN: str = os.getenv("WHATSAPP_ACCESS_TOKEN", "")
    WHATSAPP_WEBHOOK_VERIFY_TOKEN: str = os.getenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "kn_wa_verify")

    # SMS providers (MSG91 / Twilio)
    SMS_PROVIDER: str = os.getenv("SMS_PROVIDER", "MSG91")
    MSG91_AUTH_KEY: str = os.getenv("MSG91_AUTH_KEY", "")
    MSG91_SENDER_ID: str = os.getenv("MSG91_SENDER_ID", "KARNIP")
    MSG91_DLT_TEMPLATE_ID: str = os.getenv("MSG91_DLT_TEMPLATE_ID", "")
    TWILIO_ACCOUNT_SID: str = os.getenv("TWILIO_ACCOUNT_SID", "")
    TWILIO_AUTH_TOKEN: str = os.getenv("TWILIO_AUTH_TOKEN", "")
    TWILIO_FROM_NUMBER: str = os.getenv("TWILIO_FROM_NUMBER", "")

settings = Settings()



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
    return problems


def check_startup_settings(s: "Settings" = settings) -> None:
    """Refuses to start in production with unsafe settings; warns in development."""
    if s.APP_ENV == "production":
        problems = production_problems(s)
        if problems:
            raise RuntimeError("Refusing to start with APP_ENV=production. Fix: " + "; ".join(problems))
        if s.DATABASE_URL.startswith("sqlite"):
            _logger.warning("[config] APP_ENV=production with SQLite; use PostgreSQL (DATABASE_URL)")
    elif not (os.getenv("SECRET_KEY") or "").strip():
        _logger.warning("[config] SECRET_KEY not set: using a random key for this process (logins reset on restart)")
