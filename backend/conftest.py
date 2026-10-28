"""Test settings: own SQLite file and a test-only admin password (set before the app is imported)."""
import os
import secrets

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_voice_crm.db")
os.environ.setdefault("ADMIN_BOOTSTRAP_EMAIL", "admin@example.test")
os.environ.setdefault("ADMIN_BOOTSTRAP_PASSWORD", "test-admin-" + secrets.token_hex(8))
os.environ.setdefault("SECRET_KEY", secrets.token_urlsafe(48))
os.environ.setdefault("CALL_QUEUE_WORKER_ENABLED", "false")
