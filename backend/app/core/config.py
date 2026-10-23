import os
from pathlib import Path
from pydantic import BaseModel

# Load .env if present
env_path = Path(__file__).resolve().parent.parent.parent / ".env"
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

class Settings(BaseModel):
    PROJECT_NAME: str = "AI Voice Calling Agent CRM Portal"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    
    # Database configuration - defaults to local SQLite for dev, configurable for PostgreSQL in prod
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./voice_crm.db")
    
    # Redis configuration for pub/sub & websocket scaling (in-memory fallback when not connected)
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    
    # Secret Key for JWT and authenticated signed recording tokens
    SECRET_KEY: str = os.getenv("SECRET_KEY", "super-secret-telephony-ai-key-2026-telugu-voice")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", str(60 * 24 * 7)))  # 7 days
    FRONTEND_CLIENT_URL: str = os.getenv("FRONTEND_CLIENT_URL", "http://localhost:3000")
    FRONTEND_ADMIN_URL: str = os.getenv("FRONTEND_ADMIN_URL", "http://localhost:3001")
    # Comma-separated extra origins; empty uses client+admin defaults only
    CORS_ORIGINS: str = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://localhost:3001,http://127.0.0.1:3000,http://127.0.0.1:3001",
    )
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

