"""Local CRM API entrypoint. Always start from the backend/ directory so backend/.env loads."""
from __future__ import annotations

import logging
import os
import socket

import uvicorn

# Ensure backend/.env is applied before the app module is imported by uvicorn workers.
from app.core.config import load_dotenv_files, log_oauth_config_status, settings, sync_oauth_settings_from_environ


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    load_dotenv_files(force=True)
    sync_oauth_settings_from_environ(settings)
    log_oauth_config_status(settings)
    preferred = int(os.environ.get("CRM_API_PORT", "8000"))
    port = preferred
    if not _port_free(port):
        # Stale zombie listeners on Windows can leave :8000 occupied — fall back.
        fallback = 8001 if preferred == 8000 else preferred + 1
        logging.warning(
            "Port %s is busy; starting CRM API on %s instead. "
            "Point the Vite proxy at that port (frontend/vite.config.ts).",
            preferred,
            fallback,
        )
        port = fallback
    # reload=False avoids orphaned reloader children stacking on the same port
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, reload=False)
