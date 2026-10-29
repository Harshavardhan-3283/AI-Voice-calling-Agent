"""Local CRM API entrypoint. Always start from the backend/ directory so backend/.env loads."""
from __future__ import annotations

import logging

import uvicorn

# Ensure backend/.env is applied before the app module is imported by uvicorn workers.
from app.core.config import load_dotenv_files, log_oauth_config_status, settings, sync_oauth_settings_from_environ

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    load_dotenv_files(force=True)
    sync_oauth_settings_from_environ(settings)
    log_oauth_config_status(settings)
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
