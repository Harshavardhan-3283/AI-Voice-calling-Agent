"""Test settings: own SQLite file and a test-only admin password (set before the app is imported)."""
import os
import secrets

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_voice_crm.db")
os.environ.setdefault("ADMIN_BOOTSTRAP_EMAIL", "admin@example.test")
os.environ.setdefault("ADMIN_BOOTSTRAP_PASSWORD", "test-admin-" + secrets.token_hex(8))
os.environ.setdefault("SECRET_KEY", secrets.token_urlsafe(48))
os.environ.setdefault("VOICE_WEBHOOK_SECRET", secrets.token_urlsafe(32))
os.environ.setdefault("CALL_QUEUE_WORKER_ENABLED", "false")
os.environ.setdefault("AUTH_DEV_EXPOSE_OTP", "true")
# Each pytest process gets a new bootstrap password. Sync it onto the test admin.
os.environ.setdefault("ADMIN_BOOTSTRAP_FORCE_SYNC", "1")
